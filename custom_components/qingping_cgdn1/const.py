"""Constants for the Qingping CGDN1 integration."""
from __future__ import annotations

import re

DOMAIN = "qingping_cgdn1"
MANUFACTURER = "Qingping"
MODEL = "CGDN1 Air Monitor Lite"

CONF_MAC = "mac"
CONF_NAME = "name"
CONF_UPDATE_INTERVAL = "update_interval"

MQTT_TOPIC_PREFIX = "qingping"
MQTT_DISCOVERY_TOPIC = f"{MQTT_TOPIC_PREFIX}/+/up"

# Realtime reporting (protocol 3.2): up_itvl > 2 s, duration 60-3600 s.
DEFAULT_UPDATE_INTERVAL = 15
MIN_UPDATE_INTERVAL = 5
MAX_UPDATE_INTERVAL = 120
REALTIME_DURATION = 3600
REALTIME_REARM = REALTIME_DURATION - 300

# Liveness / watchdog
WATCHDOG_INTERVAL = 60          # s
OFFLINE_TIMEOUT = 300           # s without any message -> offline + repair issue
HISTORY_MAX_AGE = 120           # s; older type-17 entries are acked but ignored
REALTIME_STALE_MIN = 60         # s; "realtime" ends after max(this, 4 x update interval) without type 12
STATUS_ATTR_REFRESH = 60        # s; how often the Status attributes (last_report) are rewritten

# Connectivity states of the Status sensor
STATUS_REALTIME = "realtime"    # type-12 realtime reports arrive
STATUS_ONLINE = "online"        # messages arrive, but no realtime reports (history / info only)
STATUS_OFFLINE = "offline"      # nothing for OFFLINE_TIMEOUT
STATUS_OPTIONS = [STATUS_REALTIME, STATUS_ONLINE, STATUS_OFFLINE]

# Message type -> name in the Status attribute "report_type"
REPORT_TYPES = {
    "10": "handshake",
    "12": "realtime",
    "13": "device_info",
    "17": "history",
    "28": "settings",
}

# Temperature filtering (applied to the main temperature entity)
TEMP_STEP_THRESHOLD = 1.0       # °C between consecutive samples = step candidate
TEMP_STEP_MAX_GAP = 120         # s (device clock); larger gaps may hold a real change
TEMP_STEP_MAX = 5.0             # °C; larger accumulated correction -> reset
TEMP_STEP_CONFIRM = 4           # minimum samples at the new level before it is corrected
TEMP_STEP_CONFIRM_TIME = 120    # s the new level must stay flat before it is corrected
TEMP_STEP_FLAT_TOL = 0.2        # °C; max spread of the new level during TEMP_STEP_CONFIRM_TIME
TEMP_STEP_TREND_TOL = 0.05      # °C drift back towards the old level allowed in that window
TEMP_STEP_RELAX_RATIO = 0.75    # back below this fraction of the jump = relaxing transient
TEMP_STEP_RELEASE_TIME = 600    # s a relaxed transient must be flat near the old level
TEMP_STEP_GROW_RATIO = 1.25     # beyond this fraction of the jump (twice) = jump continues
TEMP_STEP_MAX_HOLD = 2 * 3600   # s a relaxing transient may hold the old level
TEMP_STEP_RECOVER_RATIO = 0.5   # raw back below this fraction of the step = recovering
TEMP_STEP_RECOVER_TIME = 600    # s recovering before a correction is revoked
TEMP_STEP_PROVISIONAL = 6 * 3600  # s before a correction not kept in the repair expires
TEMP_REF_INTERVAL = 60          # s between reference history points
TEMP_REF_WINDOW = 6 * 3600      # s of reference history
TEMP_REF_STABLE = 15 * 60       # s a level must hold to count as an earlier stable level
TEMP_STEP_REVERT_TOL = 0.4      # °C; back within this of the old level = transient, ignored
TEMP_STEP_MAX_MISSES = 2        # consecutive samples off both levels -> candidate dropped
TEMP_STEP_ZERO_TOL = 0.3        # °C; a correction this close to 0 counts as "recovered"
TEMP_OUTLIER_WINDOW = 6         # samples
TEMP_OUTLIER_RADIUS = 0.5       # °C from window median = spike
TEMP_LOWPASS_TIME_CONSTANT = 4  # samples

# Write throttling for slow-changing entities
THROTTLE_HOURLY = 3600
THROTTLE_EXTRA = 300

KNOWN_PAYLOAD_KEYS = {
    "type", "mac", "version", "timestamp", "sensorData", "id", "need_ack", "timezone",
}
KNOWN_SENSOR_KEYS = {
    "battery", "temperature", "humidity", "co2", "pm25", "pm10", "timestamp",
}
KNOWN_SUB_KEYS = {"value", "status", "unit", "co2_calib_state"}

_MAC_RE = re.compile(r"^[0-9A-F]{12}$")


def normalize_mac(mac: str) -> str:
    """Return MAC as upper-case hex without separators (as the device sends it)."""
    return "".join(ch for ch in str(mac) if ch.isalnum()).upper()


def is_valid_mac(mac: str) -> bool:
    return bool(_MAC_RE.match(normalize_mac(mac)))


# Units: HA 2026.x replaces the CONCENTRATION_* constants with UnitOfRatio /
# UnitOfDensity. Use the new names where available (no deprecation warning)
# and fall back for older cores. The string values are identical.
try:
    from homeassistant.const import UnitOfDensity, UnitOfRatio

    UNIT_PPM: str = UnitOfRatio.PARTS_PER_MILLION
    UNIT_UG_M3: str = UnitOfDensity.MICROGRAMS_PER_CUBIC_METER
except ImportError:  # pragma: no cover - older Home Assistant
    from homeassistant.const import (
        CONCENTRATION_MICROGRAMS_PER_CUBIC_METER as UNIT_UG_M3,
        CONCENTRATION_PARTS_PER_MILLION as UNIT_PPM,
    )
