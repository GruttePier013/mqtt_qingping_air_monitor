import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_MQTT, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_fire_mqtt_message, async_fire_time_changed,
)

from custom_components.qingping_cgdn1.const import DOMAIN

MAC = "7CC29400BEEF"
UP = f"qingping/{MAC}/up"
DOWN = f"qingping/{MAC}/down"


def rt(ts, temp=20.41, co2=1200, unit="C", status=0):
    return json.dumps({"type": "12", "mac": MAC, "version": "4.8.5", "timezone": 10, "timestamp": ts,
        "sensorData": [{"timestamp": {"value": ts}, "battery": {"value": 100, "status": 2},
            "temperature": {"value": temp, "status": 0, "unit": unit, "co2_calib_state": 0},
            "humidity": {"value": 53.58, "status": 0, "unit": "%"},
            "co2": {"value": co2, "status": status}, "pm25": {"value": 4, "status": 0},
            "pm10": {"value": 4, "status": 0}}]})

SETTINGS = {"auto_slideing_time": 120, "co2_asc": 1, "co2_offset": 0, "co2_zoom": 0,
    "collect_interval": 60, "display_off_time": 120, "humidity_offset": 0, "is_12_hour_mode": 0,
    "need_ack": 1, "night_mode_end_time": 0, "night_mode_start_time": 0, "pm10_offset": 0,
    "pm25_offset": 0, "pm_sampling_interval": 1, "power_off_time": 30, "report_interval": 60,
    "screensaver_type": 1, "temperature_offset": 0, "temperature_unit": "C",
    "temperature_zoom": 0, "timezone": 10}


@pytest.fixture
async def setup(hass, mqtt_mock):
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, title="beeF",
                            data={"mac": MAC, "name": "beeF", "update_interval": 15})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def published(mqtt_mock, typ=None):
    out = []
    for call in mqtt_mock.async_publish.call_args_list:
        topic, payload = call.args[0], json.loads(call.args[1])
        if topic == DOWN and (typ is None or payload.get("type") == typ):
            out.append(payload)
    return out


async def test_setup_publishes_realtime_and_query(hass, mqtt_mock, setup):
    rts = published(mqtt_mock, "12")
    assert rts and rts[0]["up_itvl"] == "15" and rts[0]["duration"] == "3600"
    assert published(mqtt_mock, "28")


async def test_realtime_values_and_names(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beef_carbon_dioxide").state == "1200"
    t = hass.states.get("sensor.beef_temperature")
    assert t.state == "20.41"
    assert t.attributes["friendly_name"] == "beeF Temperature"
    assert hass.states.get("sensor.beef_humidity").state == "53.58"
    assert hass.states.get("sensor.beef_battery_state").state == "full"
    assert hass.states.get("sensor.beef_status").state == "realtime"
    assert hass.states.get("sensor.beef_sensor_status").state == "OK"
    assert hass.states.get("sensor.beef_extra_data").state == "0"
    assert hass.states.get("sensor.beef_firmware").state == "4.8.5"


async def test_type10_answered(hass, mqtt_mock, setup):
    async_fire_mqtt_message(hass, UP, json.dumps({"id": 1, "type": "10"}))
    await hass.async_block_till_done()
    ans = published(mqtt_mock, "11")
    assert ans and ans[-1]["dev_list"] == ["FFFFFFFFFFFF"]


async def test_type13_wifi(hass, mqtt_mock, setup):
    async_fire_mqtt_message(hass, UP, json.dumps({"id": 250, "type": "13",
        "wifi_info": "Example,Net,-58,1,02:00:00:00:00:01", "sw_version": "4.8.5",
        "module_version": "4.8.5", "wifi_mac": MAC, "hk_salt": "SECRET", "iot_platform": 0,
        "timestamp": 1, "timezone": 10, "hw_version": "0001"}))
    await hass.async_block_till_done()
    s = hass.states.get("sensor.beef_wifi_signal")
    assert s.state == "-58"
    assert s.attributes["wifi_field_3"] == "1"
    for key in ("ssid", "bssid", "hk_salt", "wifi_info"):
        assert key not in s.attributes
    assert "02:00:00:00:00:01" not in json.dumps(dict(s.attributes))


async def _feed(hass, seq, start=None, step=15):
    now = start or int(dt_util.utcnow().timestamp())
    for i, v in enumerate(seq):
        async_fire_mqtt_message(hass, UP, rt(now + i * step, temp=v))
        await hass.async_block_till_done()
    return now + len(seq) * step


def _temp(hass):
    return float(hass.states.get("sensor.beef_temperature").state)


def _corr(hass):
    return float(hass.states.get("number.beef_temperature_step_correction").state)


FLAT = 12  # samples of 15 s: more than TEMP_STEP_CONFIRM_TIME (120 s) at the new level


def _issue(hass):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"temp_step_{MAC}")


async def _step(hass, before=20.0, after=18.0, start=None):
    """A real step: flat at *after* long enough to be confirmed."""
    return await _feed(hass, [before, before] + [after] * FLAT, start=start)


async def test_temperature_drop_confirmed_positive_correction(hass, mqtt_mock, setup):
    # drop of ~2 °C that stays, with one spike while it is being verified
    await _feed(hass, [20.0, 20.02, 20.04, 18.06, 18.08, 21.0] + [18.1, 18.12] * 6)
    assert 19.9 < _temp(hass) < 20.3, _temp(hass)
    assert _corr(hass) == pytest.approx(1.93, abs=0.03)  # drop -> positive correction
    issue = _issue(hass)
    assert issue is not None and issue.is_fixable
    ph = issue.translation_placeholders
    assert ph["name"] == "beeF"
    assert ph["before"] == "20.04" and ph["after"] == "18.10"
    assert ph["delta"] == "-1.94" and ph["correction"] == "+1.94"
    assert ph["device_url"].startswith("/config/devices/device/")


async def test_temperature_rise_confirmed_negative_correction(hass, mqtt_mock, setup):
    await _feed(hass, [20.0, 20.0] + [21.5, 21.52] * 6)
    assert _corr(hass) == pytest.approx(-1.5, abs=0.02)
    assert 19.8 < _temp(hass) < 20.2


async def test_step_not_confirmed_before_two_minutes(hass, mqtt_mock, setup):
    await _feed(hass, [20.0, 20.0, 18.0, 18.0, 18.0, 18.0, 18.0])  # 75 s at the new level
    assert _corr(hass) == 0 and _issue(hass) is None
    assert 19.8 < _temp(hass) < 20.2  # old level held while verifying


async def test_short_dip_that_returns_is_ignored(hass, mqtt_mock, setup):
    # dip for 2-3 updates, then back: no correction, no repair
    await _feed(hass, [20.0, 20.0, 18.5, 18.5, 18.52, 20.02, 20.0, 20.0, 20.01])
    assert _corr(hass) == 0
    assert _issue(hass) is None
    assert 19.8 < _temp(hass) < 20.2


async def test_device_recovers_correction_and_repair_cleared(hass, mqtt_mock, setup):
    ts = await _step(hass)
    assert _corr(hass) == pytest.approx(2.0)
    assert _issue(hass) is not None
    await _feed(hass, [20.05] * FLAT, start=ts)
    assert _corr(hass) == 0
    assert _issue(hass) is None
    assert 19.8 < _temp(hass) < 20.3


async def test_setting_correction_to_zero_clears_repair(hass, mqtt_mock, setup):
    await _step(hass)
    assert _issue(hass) is not None
    await hass.services.async_call("number", "set_value", {
        "entity_id": "number.beef_temperature_step_correction", "value": 0}, blocking=True)
    assert _issue(hass) is None


async def test_out_of_order_sample_does_not_trigger_step(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    await _feed(hass, [20.0, 20.0, 20.0], start=now)
    # an older sample (device clock) with a different value is not compared
    async_fire_mqtt_message(hass, UP, rt(now + 5, temp=17.0))
    await hass.async_block_till_done()
    await _feed(hass, [20.0, 20.0, 20.0, 20.0], start=now + 45)
    assert _corr(hass) == 0


async def test_repair_uses_name_given_by_user(hass, mqtt_mock, setup):
    from homeassistant.helpers import device_registry as dr
    registry = dr.async_get(hass)
    device = next(d for d in registry.devices.values() if (DOMAIN, MAC) in d.identifiers)
    registry.async_update_device(device.id, name_by_user="Woonkamer")
    await _step(hass)
    issue = _issue(hass)
    assert issue.translation_placeholders["name"] == "Woonkamer"
    assert issue.translation_placeholders["device_url"] == f"/config/devices/device/{device.id}"


# --- relaxing transients (night of 2026-12-07, ET kantoor A29F) -------------------
# The raw reading jumped ~+4 °C and relaxed back over ~1.5 h while a reference
# thermometer in the same room stayed at 18.4-18.7 °C. 2.4.1 confirmed the jump
# after a few samples (correction -3.98) and showed ~14.5 °C until it was reset.

def _relaxing(base, jump, tau_min, minutes, rise_samples=1, step=10):
    import math
    out = [base + (0.01 if i % 2 else 0.0) for i in range(30)]
    for i in range(1, rise_samples):
        out.append(base + jump * i / rise_samples)
    for i in range(int(minutes * 60 / step)):
        noise = 0.01 if i % 3 == 0 else 0.0
        out.append(round(base - 0.05 + (jump + 0.05) * math.exp(-i * step / 60 / tau_min) + noise, 2))
    return out


async def _feed_tracking(hass, seq, step=10, start=None):
    now = start or int(dt_util.utcnow().timestamp())
    lo, hi = 1e9, -1e9
    for i, v in enumerate(seq):
        async_fire_mqtt_message(hass, UP, rt(now + i * step, temp=v))
        await hass.async_block_till_done()
        lo, hi = min(lo, _temp(hass)), max(hi, _temp(hass))
    return now + len(seq) * step, lo, hi


@pytest.mark.parametrize(("tau", "rise"), [(25, 1), (60, 1), (25, 2)],
                         ids=["incident", "slow-relax", "two-sample-rise"])
async def test_relaxing_transient_is_held_not_corrected(hass, mqtt_mock, setup, tau, rise):
    minutes = 150 if tau == 25 else 119
    _, lo, hi = await _feed_tracking(hass, _relaxing(18.5, 3.98, tau, minutes, rise))
    assert _corr(hass) == 0
    assert _issue(hass) is None
    assert 18.2 < lo and hi < 18.8, (lo, hi)  # old level held during the whole transient


async def test_relaxing_transient_released_after_max_hold(hass, mqtt_mock, setup):
    # never comes back (stays 2 °C above): released uncorrected after 2 h, no repair
    seq = [18.5] * 30 + [22.5] * 3 + [21.0, 20.5] + [20.5] * (2 * 360 + 30)
    await _feed_tracking(hass, seq)
    assert _corr(hass) == 0 and _issue(hass) is None
    assert _temp(hass) == pytest.approx(20.5, abs=0.1)


async def test_jump_back_to_earlier_stable_level_not_corrected(hass, mqtt_mock, setup):
    # stable 30 min, slow drift down 4 °C (never 1 °C per sample), stable, then a jump back
    seq = [18.5] * 120
    seq += [round(18.5 - 4.0 * i / 240, 2) for i in range(1, 241)]
    seq += [14.5] * 120 + [18.45] * 2 * FLAT
    ts, _, _ = await _feed_tracking(hass, seq, step=15)
    assert _corr(hass) == 0
    assert _issue(hass) is None
    assert _temp(hass) == pytest.approx(18.45, abs=0.1)


async def test_gradual_recovery_revokes_correction(hass, mqtt_mock, setup):
    ts = await _step(hass)
    assert _corr(hass) == pytest.approx(2.0)
    # back to the old level in small steps, then 11 min there
    seq = [round(18.0 + 2.0 * i / 20, 2) for i in range(1, 21)] + [20.0] * 44
    await _feed(hass, seq, start=ts)
    assert _corr(hass) == 0
    assert _issue(hass) is None
    assert _temp(hass) == pytest.approx(20.0, abs=0.2)


async def _run_fix_flow(hass, choice):
    from custom_components.qingping_cgdn1 import repairs
    issue = _issue(hass)
    flow = await repairs.async_create_fix_flow(hass, issue.issue_id, issue.data)
    flow.hass, flow.handler, flow.flow_id = hass, DOMAIN, "test"
    result = await flow.async_step_init()
    assert result["type"] == FlowResultType.MENU
    assert result["menu_options"] == ["keep", "reset"]
    result = await getattr(flow, f"async_step_{choice}")()
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def test_provisional_correction_expires(hass, mqtt_mock, setup):
    ts = await _step(hass, start=int(dt_util.utcnow().timestamp()))
    assert _corr(hass) == pytest.approx(2.0)
    ts = await _feed(hass, [18.0] * 350, start=ts, step=60)  # < 6 h
    assert _corr(hass) == pytest.approx(2.0)
    await _feed(hass, [18.0] * 15, start=ts, step=60)  # past 6 h
    assert _corr(hass) == 0
    assert _issue(hass) is None


async def test_kept_correction_does_not_expire(hass, mqtt_mock, setup):
    ts = await _step(hass)
    await _run_fix_flow(hass, "keep")
    await _feed(hass, [18.0] * 400, start=ts, step=60)
    assert _corr(hass) == pytest.approx(2.0)
    assert 19.8 < _temp(hass) < 20.2


async def test_repair_reset_sets_correction_to_zero(hass, mqtt_mock, setup):
    ts = await _step(hass)
    await _run_fix_flow(hass, "reset")
    assert _corr(hass) == 0
    assert _issue(hass) is None
    await _feed(hass, [18.0] * 3, start=ts)
    assert _temp(hass) == pytest.approx(18.0, abs=0.05)


async def test_filter_state_survives_restart(hass, mqtt_mock):
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache_with_extra_data
    now = int(dt_util.utcnow().timestamp())
    stored = {"native_max_value": 5, "native_min_value": -5, "native_step": 0.01,
              "native_unit_of_measurement": "°C", "native_value": 2.0,
              "filter_state": {"active": {"base": 20.0, "delta": -2.0, "previous": 0.0,
                                          "since": now - 6 * 3600 + 300, "kept": False},
                               "ref": [[now - 600, 20.0], [now - 540, 20.0]]}}
    mock_restore_cache_with_extra_data(hass, [(
        State("number.beef_temperature_step_correction", "2.0"), stored)])
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, title="beeF",
                            data={"mac": MAC, "name": "beeF", "update_interval": 15})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = entry.runtime_data
    assert client.temp_step == 2.0
    assert client._active["base"] == 20.0 and len(client._ref) == 2
    entity = hass.data["entity_components"]["number"].get_entity(
        "number.beef_temperature_step_correction")
    assert entity.extra_restore_state_data.as_dict()["filter_state"]["active"]["delta"] == -2.0
    ts = await _feed(hass, [18.0] * 4, start=now, step=60)
    assert _corr(hass) == 2.0  # not yet 6 h
    await _feed(hass, [18.0] * 4, start=ts, step=60)
    assert _corr(hass) == 0  # expired: the provisional state was restored


async def test_fahrenheit_converted(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now, temp=68.0, unit="F"))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beef_temperature").state == "20.0"


async def test_stale_history_acked_not_applied(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now, co2=800))
    await hass.async_block_till_done()
    old = json.loads(rt(now - 3600, co2=1500)); old.update({"type": "17", "id": 77, "need_ack": 1})
    async_fire_mqtt_message(hass, UP, json.dumps(old))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beef_carbon_dioxide").state == "800"
    assert any(p.get("ack_id") == 77 for p in published(mqtt_mock, "18"))


async def test_settings_entities_and_write(hass, mqtt_mock, setup):
    import asyncio
    async def settle():
        for _ in range(20):
            await asyncio.sleep(0.01)
    async_fire_mqtt_message(hass, UP, json.dumps({"type": "28", "id": 1, "setting": SETTINGS}))
    await settle()
    assert hass.states.get("number.beef_screen_off_after").state == "120.0"
    assert hass.states.get("switch.beef_co2_automatic_calibration").state == "on"
    assert hass.states.get("select.beef_screen_mode").state == "current"
    # device answers the read-before-write query of the auto-tune
    async_fire_mqtt_message(hass, UP, json.dumps({"type": "28", "id": 2, "setting": SETTINGS}))
    await settle()
    writes = published(mqtt_mock, "17")
    assert writes and writes[-1]["setting"]["report_interval"] == 3600
    acked = {**SETTINGS, **writes[-1]["setting"]}
    async_fire_mqtt_message(hass, UP, json.dumps({"type": "28", "id": 3, "setting": acked}))
    await settle()
    await hass.async_block_till_done()


async def test_offline_issue(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now))
    await hass.async_block_till_done()
    client = setup.runtime_data
    client._last_rx -= 10_000  # pretend the last message is old
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beef_status").state == "offline"
    assert hass.states.get("sensor.beef_carbon_dioxide").state == "unavailable"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"offline_{MAC}") is not None
    async_fire_mqtt_message(hass, UP, rt(now + 10_000))
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"offline_{MAC}") is None


async def test_issue_uses_ha_device_name(hass, mqtt_mock, setup):
    from homeassistant.helpers import device_registry as dr

    registry = dr.async_get(hass)
    device = registry.async_get_device(identifiers={(DOMAIN, MAC)})
    registry.async_update_device(device.id, name_by_user="Zolder")
    client = setup.runtime_data
    assert client.display_name == "Zolder" and client.name == "beeF"
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now))
    await hass.async_block_till_done()
    client._last_rx -= 10_000
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"offline_{MAC}")
    assert issue is not None and issue.translation_placeholders["name"] == "Zolder"


async def test_sensor_fault_issue(hass, mqtt_mock, setup):
    now = int(dt_util.utcnow().timestamp())
    async_fire_mqtt_message(hass, UP, rt(now, status=3))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.beef_sensor_status").state == "Fault: co2"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"sensor_fault_{MAC}") is not None


async def test_update_interval(hass, mqtt_mock, setup):
    await hass.services.async_call("number", "set_value",
        {"entity_id": "number.beef_update_interval", "value": 30}, blocking=True)
    assert published(mqtt_mock, "12")[-1]["up_itvl"] == "30"
    assert setup.data["update_interval"] == 30
    assert hass.states.get("number.beef_update_interval").state == "30"


async def test_mqtt_discovery_flow(hass, mqtt_mock):
    info = MqttServiceInfo(topic="qingping/7CC29400CAFE/up", payload="{}", qos=0,
                           retain=False, subscribed_topic="qingping/+/up", timestamp=0)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_MQTT}, data=info)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "AIR1"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"mac": "7CC29400CAFE", "name": "AIR1"}


async def test_manual_flow_duplicate_aborts(hass, mqtt_mock, setup):
    with patch("custom_components.qingping_cgdn1.config_flow.SCAN_SECONDS", 0):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["step_id"] == "manual"
    bad = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "x", "mac": "zz"})
    assert bad["errors"] == {"mac": "invalid_mac"}
    dup = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "x", "mac": "7c:c2:94:00:be:ef"})
    assert dup["type"] is FlowResultType.ABORT and dup["reason"] == "already_configured"


async def test_entity_id_migration(hass, mqtt_mock):
    reg = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, title="beeF", data={"mac": MAC, "name": "beeF"})
    entry.add_to_hass(hass)
    reg.async_get_or_create("sensor", DOMAIN, f"{MAC}_temperature", suggested_object_id="beef_temperature", config_entry=entry)
    reg.async_get_or_create("number", DOMAIN, f"{MAC}_dev_co2_zoom", suggested_object_id="beef_co2_offset_2", config_entry=entry)
    reg.async_get_or_create("sensor", DOMAIN, f"{MAC}_temperature_unfiltered", suggested_object_id="air2_beef_temperature_unfiltered", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get_entity_id("number", DOMAIN, f"{MAC}_dev_co2_zoom") == "number.beef_co2_offset_percent"
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{MAC}_temperature_unfiltered") == "sensor.beef_temperature_unfiltered"


async def test_diagnostics_redacts(hass, mqtt_mock, setup):
    from custom_components.qingping_cgdn1.diagnostics import async_get_config_entry_diagnostics
    async_fire_mqtt_message(hass, UP, json.dumps({"type": "13", "hk_salt": "SECRET",
                                                     "wifi_info": "MyHomeNet,-50,1,02:00:00:00:00:02"}))
    await hass.async_block_till_done()
    d = json.dumps(await async_get_config_entry_diagnostics(hass, setup))
    for secret in ("SECRET", "MyHomeNet", "02:00:00:00:00:02"):
        assert secret not in d


async def test_unload(hass, mqtt_mock, setup):
    assert await hass.config_entries.async_unload(setup.entry_id)
