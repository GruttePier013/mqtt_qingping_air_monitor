"""MQTT client for one Qingping CGDN1 (Air Monitor Lite MQTT protocol).

Message types (protocol + observed on firmware 4.8.5):
  up   10  "which BLE sub-devices?"  -> must be answered with 11, else no data
  up   12  realtime sensor data
  up   13  device info (wifi_info, versions)          [undocumented]
  up   17  historical data (need_ack -> answer 18)
  up   28  settings report / write acknowledgement
  down 11  answer to 10 (+ time sync)
  down 12  arm realtime reporting (up_itvl, duration)
  down 17  write settings
  down 18  ack historical data
  down 28  query settings
"""
from __future__ import annotations

import json
import logging
import statistics
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from . import repairs
from .const import (
    CONF_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    HISTORY_MAX_AGE,
    KNOWN_PAYLOAD_KEYS,
    KNOWN_SENSOR_KEYS,
    KNOWN_SUB_KEYS,
    MQTT_TOPIC_PREFIX,
    OFFLINE_TIMEOUT,
    REALTIME_DURATION,
    REALTIME_REARM,
    REALTIME_STALE_MIN,
    REPORT_TYPES,
    STATUS_OFFLINE,
    STATUS_ONLINE,
    STATUS_REALTIME,
    TEMP_LOWPASS_TIME_CONSTANT,
    TEMP_OUTLIER_RADIUS,
    TEMP_OUTLIER_WINDOW,
    TEMP_REF_INTERVAL,
    TEMP_REF_STABLE,
    TEMP_REF_WINDOW,
    TEMP_STEP_CONFIRM,
    TEMP_STEP_CONFIRM_TIME,
    TEMP_STEP_FLAT_TOL,
    TEMP_STEP_GROW_RATIO,
    TEMP_STEP_MAX,
    TEMP_STEP_MAX_GAP,
    TEMP_STEP_MAX_HOLD,
    TEMP_STEP_MAX_MISSES,
    TEMP_STEP_PROVISIONAL,
    TEMP_STEP_RECOVER_RATIO,
    TEMP_STEP_RECOVER_TIME,
    TEMP_STEP_RELAX_RATIO,
    TEMP_STEP_RELEASE_TIME,
    TEMP_STEP_REVERT_TOL,
    TEMP_STEP_THRESHOLD,
    TEMP_STEP_TREND_TOL,
    TEMP_STEP_ZERO_TOL,
    WATCHDOG_INTERVAL,
)
from .device import HISTORY_INTERVAL, QingpingDeviceSettings

_LOGGER = logging.getLogger(__name__)

# Never kept, not even in memory for diagnostics:
#  hk_salt   = HomeKit pairing secret
#  wifi_info = "ssid,rssi,n,bssid": network name + router MAC can be geolocated
REDACT_KEYS = {"hk_salt", "wifi_info"}


def _value(obj: Any) -> Any:
    return obj.get("value") if isinstance(obj, dict) else obj


def _entry_ts(entry: dict) -> int:
    try:
        return int(_value(entry.get("timestamp")) or 0)
    except (TypeError, ValueError):
        return 0


class QingpingClient:
    """Owns the MQTT conversation and the parsed state of one device."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, mac: str) -> None:
        self.hass = hass
        self.entry = entry
        self.mac = mac
        self.up_topic = f"{MQTT_TOPIC_PREFIX}/{mac}/up"
        self.down_topic = f"{MQTT_TOPIC_PREFIX}/{mac}/down"
        self.settings = QingpingDeviceSettings(hass, entry, mac)

        # parsed state read by the entities
        self.data: dict[str, Any] = {}
        self.extra: dict[str, Any] = {}
        self.sensor_flags: dict[str, Any] = {}
        self.wifi: dict[str, Any] = {}
        self.last_seen: datetime | None = None
        self.last_report_type: str | None = None
        self.device_timestamp: int | None = None
        self.last_payloads: dict[str, dict] = {}

        # liveness
        self._started = time.time()
        self._last_rx = 0.0
        self._last_realtime = 0.0
        self._last_applied_ts = 0
        self._online = False
        self._status = STATUS_OFFLINE
        self._offline_issue = False

        # temperature filter state
        self.temp_step: float = 0.0
        self._prev_raw: float | None = None
        self._prev_raw_t = 0.0
        self._pending: dict[str, Any] | None = None  # unconfirmed step candidate
        self._window: deque[float] = deque(maxlen=TEMP_OUTLIER_WINDOW)
        self._lowpass: float | None = None
        self._active: dict[str, Any] | None = None  # confirmed, provisional correction
        self._ref: deque[tuple[float, float]] = deque()  # (device ts, corrected level)

        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    # ------------------------------------------------------------ properties
    @property
    def name(self) -> str:
        """Name given at setup (also the base of the entity IDs)."""
        return str(self.entry.data.get("name") or self.entry.title or self.mac)

    def _device(self) -> dr.DeviceEntry | None:
        registry = dr.async_get(self.hass)
        return next(
            (
                d
                for d in dr.async_entries_for_config_entry(registry, self.entry.entry_id)
                if (DOMAIN, self.mac) in d.identifiers
            ),
            None,
        )

    @property
    def display_name(self) -> str:
        """Device name as shown in Home Assistant (renamed by the user or not), for repair texts."""
        device = self._device()
        if device is not None and device.name_by_user:
            return str(device.name_by_user)
        if self.entry.title and self.entry.title != self.name:
            return str(self.entry.title)  # integration entry renamed
        if device is not None and device.name:
            return str(device.name)
        return self.name

    @property
    def device_id(self) -> str | None:
        device = self._device()
        return device.id if device is not None else None

    @property
    def update_interval(self) -> int:
        try:
            return int(self.entry.data.get(CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL))
        except (TypeError, ValueError):
            return DEFAULT_UPDATE_INTERVAL

    @property
    def online(self) -> bool:
        return self._online

    @property
    def realtime_stale_after(self) -> int:
        """Seconds without a type-12 report after which realtime counts as lost."""
        return max(REALTIME_STALE_MIN, 4 * self.update_interval)

    def _compute_status(self, now: float | None = None) -> str:
        now = time.time() if now is None else now
        if not self._online:
            return STATUS_OFFLINE
        if self._last_realtime and now - self._last_realtime <= self.realtime_stale_after:
            return STATUS_REALTIME
        return STATUS_ONLINE

    @property
    def status(self) -> str:
        """realtime / online / offline (see const.STATUS_*)."""
        return self._status

    @property
    def report_type_name(self) -> str | None:
        if self.last_report_type is None:
            return None
        return REPORT_TYPES.get(self.last_report_type, f"type_{self.last_report_type}")

    @property
    def expected_every_s(self) -> int:
        """Interval at which the next message is expected in the current mode."""
        if self._status == STATUS_ONLINE:
            try:
                return int(self.settings.raw.get("report_interval") or HISTORY_INTERVAL)
            except (TypeError, ValueError):
                return HISTORY_INTERVAL
        return self.update_interval

    @callback
    def _update_status(self) -> bool:
        """Recompute the status; True when it changed."""
        status = self._compute_status()
        if status == self._status:
            return False
        _LOGGER.debug("%s status %s -> %s", self.mac, self._status, status)
        self._status = status
        return True

    # ------------------------------------------------------------- listeners
    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)

        @callback
        def _remove() -> None:
            if update in self._listeners:
                self._listeners.remove(update)

        return _remove

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # ---------------------------------------------------------------- start
    async def async_start(self) -> None:
        self._unsubs.append(
            await mqtt.async_subscribe(self.hass, self.up_topic, self._on_message, 1)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._watchdog, timedelta(seconds=WATCHDOG_INTERVAL))
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._rearm, timedelta(seconds=REALTIME_REARM))
        )
        self.settings.async_start()
        await self.async_publish_realtime()
        await self.settings.async_request_settings()

    @callback
    def async_stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()
        self.settings.async_stop()

    # ------------------------------------------------------------- outbound
    async def _publish(self, payload: dict[str, Any]) -> None:
        try:
            await mqtt.async_publish(self.hass, self.down_topic, json.dumps(payload))
            _LOGGER.debug("Published to %s: %s", self.down_topic, payload)
        except HomeAssistantError as err:
            _LOGGER.warning("Publish to %s failed: %s", self.down_topic, err)

    async def async_publish_realtime(self) -> None:
        await self._publish(
            {"type": "12", "up_itvl": str(self.update_interval), "duration": str(REALTIME_DURATION)}
        )

    async def _rearm(self, _now=None) -> None:
        await self.async_publish_realtime()

    async def async_set_update_interval(self, seconds: int) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**self.entry.data, CONF_UPDATE_INTERVAL: int(seconds)}
        )
        await self.async_publish_realtime()
        self._notify()

    # ------------------------------------------------------------- watchdog
    async def _watchdog(self, _now=None) -> None:
        now = time.time()
        online = bool(self._last_rx) and now - self._last_rx <= OFFLINE_TIMEOUT
        changed = online != self._online
        self._online = online
        if self._update_status() or changed:
            self._notify()
        if not online:
            # offline/never seen: raise issue once, keep nudging the device
            if not self._offline_issue and (
                self._last_rx or now - self._started > OFFLINE_TIMEOUT
            ):
                self._offline_issue = True
                repairs.raise_offline(
                    self.hass, self.mac, self.display_name, OFFLINE_TIMEOUT // 60, self.device_id
                )
            await self.async_publish_realtime()
            await self.settings.async_request_settings()
            return
        if now - self._last_realtime > max(60, 4 * self.update_interval):
            _LOGGER.debug("%s online but no realtime reports: re-arming", self.mac)
            await self.async_publish_realtime()
        elif not self.settings.available:
            await self.settings.async_request_settings()

    @callback
    def _mark_alive(self) -> None:
        self._last_rx = time.time()
        if not self._online:
            self._online = True
            if self._offline_issue:
                self._offline_issue = False
                repairs.clear(self.hass, "offline", self.mac)
            # came back: make sure realtime + settings are (re)established
            self.hass.async_create_task(self.async_publish_realtime())
        self._update_status()

    @callback
    def _seen(self, msg_type: str, payload: dict) -> None:
        self._update_status()
        self.last_seen = dt_util.utcnow()
        self.last_report_type = msg_type
        ts = payload.get("timestamp")
        try:
            self.device_timestamp = int(ts) if ts is not None else self.device_timestamp
        except (TypeError, ValueError):
            pass

    # -------------------------------------------------------------- inbound
    @callback
    def _on_message(self, msg) -> None:
        try:
            payload = json.loads(msg.payload)
        except (ValueError, TypeError):
            _LOGGER.debug("Invalid JSON on %s: %s", msg.topic, msg.payload)
            return
        if not isinstance(payload, dict):
            return
        msg_type = str(payload.get("type", ""))
        if not msg_type:
            return
        self.last_payloads[msg_type] = {
            k: ("**REDACTED**" if k in REDACT_KEYS else v) for k, v in payload.items()
        }
        now = int(time.time())
        self._mark_alive()

        if msg_type == "10":
            self._seen(msg_type, payload)
            self.hass.async_create_task(self._publish(
                {"code": 0, "desc": "", "dev_list": ["FFFFFFFFFFFF"], "timestamp": now, "type": "11"}
            ))
            self._notify()
            return
        if msg_type == "13":
            self._seen(msg_type, payload)
            self._handle_info(payload)
            self._notify()
            return
        if msg_type == "28":
            self._seen(msg_type, payload)
            self.settings.handle_settings(payload.get("setting"))
            self._notify()
            return
        if msg_type not in ("12", "17"):
            _LOGGER.debug("Ignoring message type %s: %s", msg_type, payload)
            return
        if payload.get("mac") and str(payload["mac"]).upper() != self.mac:
            return

        if msg_type == "17" and payload.get("need_ack") and "id" in payload:
            self.hass.async_create_task(self._publish(
                {"ack_id": payload["id"], "code": 0, "desc": "", "timestamp": now, "type": "18"}
            ))

        entries = [d for d in payload.get("sensorData") or [] if isinstance(d, dict)]
        latest = max(entries, key=_entry_ts) if entries else None
        latest_ts = _entry_ts(latest) if latest else 0

        if msg_type == "17" and (
            latest is None
            or latest_ts <= self._last_applied_ts
            or (latest_ts and now - latest_ts > HISTORY_MAX_AGE)
        ):
            return  # stale backlog: acked, no state changes

        if msg_type == "12":
            self._last_realtime = time.time()
        self._seen(msg_type, payload)
        if payload.get("version"):
            self._set_versions(sw=str(payload["version"]))
        if latest is not None:
            if latest_ts:
                self._last_applied_ts = max(self._last_applied_ts, latest_ts)
            self._apply(latest, payload)
        self._notify()

    # ------------------------------------------------------------- parsing
    @callback
    def _apply(self, entry: dict, payload: dict) -> None:
        for key in ("battery", "co2", "humidity", "pm25", "pm10"):
            if key in entry and _value(entry[key]) is not None:
                self.data[key] = _value(entry[key])
        battery = entry.get("battery")
        if isinstance(battery, dict) and "status" in battery:
            self.data["battery_status"] = battery["status"]

        temp = entry.get("temperature")
        if temp is not None and _value(temp) is not None:
            try:
                celsius = float(_value(temp))
                if isinstance(temp, dict) and str(temp.get("unit", "C")).upper() == "F":
                    celsius = (celsius - 32) * 5 / 9
                self.data["temperature_raw"] = round(celsius, 2)
                self.data["temperature"] = round(
                    self._filter_temperature(celsius, _entry_ts(entry)), 2
                )
            except (TypeError, ValueError):
                pass
            if isinstance(temp, dict) and "co2_calib_state" in temp:
                self.data["co2_calib_state"] = temp["co2_calib_state"]

        flags = {
            k: v.get("status")
            for k, v in entry.items()
            if isinstance(v, dict) and "status" in v and k != "battery"
        }
        if flags:
            self.sensor_flags = flags
            faulty = sorted(k for k, s in flags.items() if s not in (0, "0"))
            if faulty:
                repairs.raise_sensor_fault(
                    self.hass, self.mac, self.display_name, ", ".join(faulty), self.device_id
                )
            else:
                repairs.clear(self.hass, "sensor_fault", self.mac)

        extra = {f"payload.{k}": v for k, v in payload.items() if k not in KNOWN_PAYLOAD_KEYS}
        for k, v in entry.items():
            if k not in KNOWN_SENSOR_KEYS:
                extra[f"sensor.{k}"] = _value(v) if isinstance(v, dict) and set(v) == {"value"} else v
            elif isinstance(v, dict):
                for sub, subv in v.items():
                    if sub not in KNOWN_SUB_KEYS:
                        extra[f"sensor.{k}.{sub}"] = subv
        new = set(extra) - set(self.extra)
        if new:
            _LOGGER.info("Qingping %s sends undocumented fields: %s", self.mac,
                         {k: extra[k] for k in sorted(new)})
        self.extra = extra

    @callback
    def _handle_info(self, payload: dict) -> None:
        # wifi_info = "<ssid>,<rssi>,<n>,<bssid>" (the SSID may contain commas).
        # Only RSSI and the third field are kept; SSID and BSSID are dropped on
        # purpose: together they can geolocate the house via Wi-Fi databases.
        parts = str(payload.get("wifi_info", "")).split(",")
        wifi: dict[str, Any] = {}
        if len(parts) >= 4:
            wifi["wifi_field_3"] = parts[-2].strip()
            try:
                wifi["rssi"] = int(parts[-3])
            except ValueError:
                pass
        for key in ("hw_version", "module_version", "sw_version", "iot_platform"):
            if key in payload:
                wifi[key] = payload[key]
        self.wifi = wifi
        self._set_versions(sw=payload.get("sw_version"), hw=payload.get("hw_version"))

    @callback
    def _set_versions(self, sw: str | None = None, hw: str | None = None) -> None:
        changes: dict[str, str] = {}
        if sw and sw != self.data.get("sw_version"):
            self.data["sw_version"] = sw
            changes["sw_version"] = sw
        if hw and hw != self.data.get("hw_version"):
            self.data["hw_version"] = hw
            changes["hw_version"] = hw
        if changes:
            device = self._device()
            if device is not None:
                dr.async_get(self.hass).async_update_device(device.id, **changes)

    # ---------------------------------------------------- temperature filter
    @callback
    def _filter_temperature(self, value: float, ts: int | float = 0) -> float:
        """Step correction, then outlier (median window) + low-pass.

        A jump of TEMP_STEP_THRESHOLD or more between two samples is only a
        *candidate*; the output is held at the old level while it is verified:

        * back within TEMP_STEP_REVERT_TOL of the old level -> transient, ignored;
        * relaxing back towards the old level (the shape of a firmware
          self-heating/compensation artefact) -> transient: it is held until it
          is back, never corrected (at most TEMP_STEP_MAX_HOLD);
        * flat at the new level for TEMP_STEP_CONFIRM_TIME (and at least
          TEMP_STEP_CONFIRM samples) without drifting back -> real step:
          corrected, and a repair is raised;
        * a jump back to a level that was stable earlier (within
          TEMP_REF_WINDOW) -> the device recovered from a drift: no correction.

        A correction is provisional: it is revoked when the raw reading returns
        to (at least halfway back to) the level from before the step for
        TEMP_STEP_RECOVER_TIME, and it expires after TEMP_STEP_PROVISIONAL
        unless it was kept in the repair dialog.

        Sign: correction = old level - new level, so a drop gives a positive
        correction (added to the reading) and a rise a negative one.
        """
        t = float(ts) if ts else time.time()
        if self._prev_raw is not None and t <= self._prev_raw_t:
            # duplicate or out-of-order sample (e.g. history after realtime)
            return self._lowpass if self._lowpass is not None else value + self.temp_step
        gap_ok = self._prev_raw is not None and t - self._prev_raw_t <= TEMP_STEP_MAX_GAP

        if self._pending is not None and not gap_ok:
            _LOGGER.debug("%s step candidate dropped: gap too large to verify", self.mac)
            self._pending = None

        self._watch_active_step(value, t)

        if self._pending is not None:
            self._check_pending(value, t)
        elif gap_ok and abs(value - self._prev_raw) >= TEMP_STEP_THRESHOLD:
            self._new_candidate(value, t)
        else:
            self._prev_raw, self._prev_raw_t = value, t

        if self._pending is not None:
            value = self._pending["base"] + self.temp_step  # hold the old level
        else:
            value += self.temp_step
            self._record_ref(value, t)

        self._window.append(value)
        if len(self._window) >= 3:
            median = statistics.median(self._window)
            if abs(value - median) > TEMP_OUTLIER_RADIUS:
                _LOGGER.debug("%s temperature spike %.2f ignored (median %.2f)",
                              self.mac, value, median)
                value = median
        if self._lowpass is None:
            self._lowpass = value
        else:
            self._lowpass += (value - self._lowpass) / TEMP_LOWPASS_TIME_CONSTANT
        return self._lowpass

    @callback
    def _new_candidate(self, value: float, t: float) -> None:
        base = self._prev_raw
        assert base is not None
        delta = value - base
        self._prev_raw, self._prev_raw_t = value, t
        if self._was_stable_level(value + self.temp_step):
            # A jump back to where the reading was before a slow drift: the
            # device recovered, the level before the jump was the wrong one.
            _LOGGER.info("%s temperature jumped %+.2f °C back to an earlier stable level "
                         "(%.2f °C): not corrected", self.mac, delta, value + self.temp_step)
            self._window.clear()  # the median would otherwise hold the drifted level
            return
        self._pending = {"base": base, "level": value, "peak": value, "delta": delta,
                         "t": t, "count": 1, "misses": 0, "grow": 0, "relaxed": False,
                         "samples": [(t, value)], "recent": [(t, value)],
                         "ts": dt_util.now().timestamp()}
        _LOGGER.debug("%s temperature step candidate %+.2f °C (%.2f -> %.2f)",
                      self.mac, delta, base, value)

    @callback
    def _check_pending(self, value: float, t: float) -> None:
        p = self._pending
        assert p is not None
        base, peak = p["base"], p["peak"]
        span = peak - base
        self._prev_raw, self._prev_raw_t = value, t

        p["recent"].append((t, value))
        while t - p["recent"][0][0] > TEMP_STEP_RELEASE_TIME:
            p["recent"].pop(0)
        if self._back_at_old_level(p, value):
            _LOGGER.debug("%s step candidate %+.2f °C %s after %.0f s: ignored", self.mac,
                          span, "relaxed back" if p["relaxed"] else "reverted", t - p["t"])
            self._pending = None
            return
        if t - p["t"] > TEMP_STEP_MAX_HOLD:
            _LOGGER.info("%s temperature step candidate %+.2f °C neither settled nor returned "
                         "within %d min: released uncorrected", self.mac, span,
                         TEMP_STEP_MAX_HOLD // 60)
            self._pending = None
            return

        progress = (value - base) / span  # 1 = at the peak, 0 = back at the old level
        if progress < 0:
            p["misses"] += 1  # other side of the old level: spike
        elif progress > TEMP_STEP_GROW_RATIO:
            p["grow"] += 1  # further away than the peak: a spike, or the jump continues
            if p["grow"] >= 2:
                p.update(peak=value, level=value, delta=value - base, count=1, misses=0,
                         grow=0, samples=[(t, value)])
            else:
                p["misses"] += 1
        elif progress < TEMP_STEP_RELAX_RATIO:
            # Relaxing towards the old level: a transient, never a step. Keep
            # holding the old level until it is back (or the hold expires).
            if not p["relaxed"]:
                _LOGGER.debug("%s step candidate %+.2f °C relaxes back: transient, holding",
                              self.mac, span)
            p.update(relaxed=True, misses=0, grow=0)
            return
        else:
            p.update(misses=0, grow=0)
            p["count"] += 1
            p["samples"].append((t, value))
            if not p["relaxed"] and self._settled(p, t):
                self._confirm_step(p)
            return

        if p["misses"] >= TEMP_STEP_MAX_MISSES:
            _LOGGER.debug("%s step candidate %+.2f °C dropped: level not stable", self.mac, span)
            self._pending = None

    @staticmethod
    def _back_at_old_level(p: dict[str, Any], value: float) -> bool:
        """Back at the old level; a relaxing transient must also have stopped relaxing."""
        off = abs(value - p["base"])
        if not p["relaxed"]:
            return off <= TEMP_STEP_REVERT_TOL
        if off <= TEMP_STEP_FLAT_TOL:
            return True
        recent = [v for _, v in p["recent"]]
        return (
            off <= TEMP_STEP_REVERT_TOL
            and p["recent"][-1][0] - p["recent"][0][0] >= TEMP_STEP_RELEASE_TIME * 0.9
            and max(recent) - min(recent) <= TEMP_STEP_FLAT_TOL / 2
        )

    @staticmethod
    def _settled(p: dict[str, Any], t: float) -> bool:
        """New level held flat for TEMP_STEP_CONFIRM_TIME, not drifting back."""
        if p["count"] < TEMP_STEP_CONFIRM or t - p["t"] < TEMP_STEP_CONFIRM_TIME:
            return False
        recent = [v for ts, v in p["samples"] if t - ts <= TEMP_STEP_CONFIRM_TIME]
        if len(recent) < TEMP_STEP_CONFIRM or max(recent) - min(recent) > TEMP_STEP_FLAT_TOL:
            return False
        times = [ts for ts, _ in p["samples"] if t - ts <= TEMP_STEP_CONFIRM_TIME]
        slope = statistics.linear_regression(times, recent).slope if len(set(recent)) > 1 else 0.0
        towards_old = -slope * TEMP_STEP_CONFIRM_TIME * (1 if p["delta"] > 0 else -1)
        if towards_old > TEMP_STEP_TREND_TOL:
            return False  # still drifting back: not a step (yet)
        p["level"] = statistics.median(recent)
        p["delta"] = p["level"] - p["base"]
        return True

    @callback
    def _confirm_step(self, p: dict[str, Any]) -> None:
        self._pending = None
        delta = p["delta"]
        previous = self.temp_step
        new_step = round(previous - delta, 2)
        if abs(new_step) <= TEMP_STEP_ZERO_TOL:
            _LOGGER.info("%s temperature back at its old level (%+.2f °C): correction %.2f -> 0",
                         self.mac, delta, previous)
            self._revoke_step(0.0)
            return
        if abs(new_step) > TEMP_STEP_MAX:
            _LOGGER.warning("%s temperature correction %.2f out of range, reset to 0",
                            self.mac, new_step)
            self._revoke_step(0.0)
            return
        _LOGGER.info("%s temperature step %+.2f °C confirmed after %.0f s, correction %.2f -> %.2f",
                     self.mac, delta, p["samples"][-1][0] - p["t"], previous, new_step)
        self.temp_step = new_step
        self._active = {"base": p["base"], "delta": delta, "previous": previous,
                        "since": p["samples"][-1][0], "back_since": None, "kept": False}
        repairs.raise_temp_step(
            self.hass, self.entry.entry_id, self.mac, self.display_name, self.device_id,
            before=p["base"], after=p["level"], correction=new_step, when=p["ts"],
        )

    @callback
    def _watch_active_step(self, value: float, t: float) -> None:
        """Revoke a correction once the device has recovered, or when it expires."""
        a = self._active
        if a is None:
            return
        if not a["kept"] and t - a["since"] >= TEMP_STEP_PROVISIONAL:
            _LOGGER.warning("%s temperature correction %.2f not kept within %d h: expired",
                            self.mac, self.temp_step, TEMP_STEP_PROVISIONAL // 3600)
            self._revoke_step(a["previous"])
            return
        progress = (value - a["base"]) / a["delta"] if a["delta"] else 1.0
        if (progress < TEMP_STEP_RELAX_RATIO and not a["kept"]
                and t - a["since"] <= TEMP_STEP_MAX_HOLD and self._pending is None):
            # Relaxing back after all: it was a transient. Undo the correction
            # and hold the old level until the reading is back.
            _LOGGER.info("%s temperature relaxes back towards %.2f °C: correction %.2f -> %.2f, "
                         "holding the old level", self.mac, a["base"], self.temp_step,
                         a["previous"])
            base, peak = a["base"], a["base"] + a["delta"]
            self._revoke_step(a["previous"])
            self._pending = {"base": base, "level": peak, "peak": peak, "delta": a["delta"],
                             "t": t, "count": 0, "misses": 0, "grow": 0, "relaxed": True,
                             "samples": [], "recent": [], "ts": dt_util.now().timestamp()}
            return
        if progress > TEMP_STEP_RECOVER_RATIO:
            a["back_since"] = None
            return
        if a["back_since"] is None:
            a["back_since"] = t
        elif t - a["back_since"] >= TEMP_STEP_RECOVER_TIME:
            _LOGGER.info("%s raw temperature back near %.2f °C for %d min: correction %.2f -> %.2f",
                         self.mac, a["base"], TEMP_STEP_RECOVER_TIME // 60, self.temp_step,
                         a["previous"])
            self._revoke_step(a["previous"])

    @callback
    def _revoke_step(self, value: float) -> None:
        self._active = None
        self.temp_step = round(value, 2)
        if abs(self.temp_step) <= TEMP_STEP_ZERO_TOL:
            self.temp_step = 0.0
        self._pending = None
        self._window.clear()  # the median would otherwise reject the corrected level
        repairs.clear(self.hass, "temp_step", self.mac)

    # --------------------------------------------------- reference history
    @callback
    def _record_ref(self, value: float, t: float) -> None:
        if self._ref and t - self._ref[-1][0] < TEMP_REF_INTERVAL:
            return
        self._ref.append((t, round(value, 2)))
        while self._ref and t - self._ref[0][0] > TEMP_REF_WINDOW:
            self._ref.popleft()

    def _was_stable_level(self, level: float) -> bool:
        """True if *level* held (±TEMP_STEP_REVERT_TOL) for TEMP_REF_STABLE in the history.

        The history holds corrected output levels and nothing while a candidate
        is verified, so a confirmed step never shows up in it as a level change;
        only a slow drift does.
        """
        run_start: float | None = None
        last_t: float | None = None
        for t, v in self._ref:
            if abs(v - level) <= TEMP_STEP_REVERT_TOL and (
                last_t is None or t - last_t <= 3 * TEMP_REF_INTERVAL
            ):
                run_start = t if run_start is None else run_start
                if t - run_start >= TEMP_REF_STABLE:
                    return True
            else:
                run_start = None
            last_t = t
        return False

    # ------------------------------------------------ public / persistence
    @callback
    def set_temp_step(self, value: float) -> None:
        """Manual correction (number entity or repair reset): no expiry, no recovery watch."""
        self.temp_step = round(float(value), 2)
        self._active = None
        self._pending = None
        self._lowpass = None  # restart smoothing at the corrected level
        self._window.clear()
        if not self.temp_step:
            repairs.clear(self.hass, "temp_step", self.mac)
        self._notify()

    @callback
    def keep_temp_step(self) -> None:
        """'The old level is correct' in the repair: the correction no longer expires."""
        if self._active is not None:
            self._active["kept"] = True

    def filter_state(self) -> dict[str, Any]:
        """State that survives a restart (stored by the step-correction number)."""
        return {"active": dict(self._active) if self._active else None,
                "ref": [list(p) for p in self._ref]}

    @callback
    def restore_filter_state(self, state: dict[str, Any] | None) -> None:
        if not isinstance(state, dict):
            return
        try:
            self._ref = deque((float(t), float(v)) for t, v in state.get("ref") or [])
            active = state.get("active")
            if isinstance(active, dict) and self.temp_step:
                self._active = {
                    "base": float(active["base"]), "delta": float(active["delta"]),
                    "previous": float(active.get("previous", 0.0)),
                    "since": float(active["since"]), "back_since": None,
                    "kept": bool(active.get("kept", False)),
                }
        except (KeyError, TypeError, ValueError):
            _LOGGER.debug("%s stored temperature filter state ignored", self.mac)

    # ------------------------------------------------------------ diagnostics
    def diagnostics(self) -> dict[str, Any]:
        return {
            "mac": self.mac,
            "online": self._online,
            "status": self._status,
            "last_report_type": self.last_report_type,
            "last_rx_age_s": round(time.time() - self._last_rx, 1) if self._last_rx else None,
            "last_realtime_age_s": round(time.time() - self._last_realtime, 1)
            if self._last_realtime else None,
            "update_interval": self.update_interval,
            "temp_step": self.temp_step,
            "temp_step_pending": self._pending,
            "temp_step_active": self._active,
            "temp_ref_points": len(self._ref),
            "data": self.data,
            "sensor_flags": self.sensor_flags,
            "extra": self.extra,
            "wifi": self.wifi,
            "settings_raw": self.settings.raw,
            "last_payloads": self.last_payloads,
        }
