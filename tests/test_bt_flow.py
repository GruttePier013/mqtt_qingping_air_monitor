"""Config flow: Bluetooth discovery + provisioning (BLE and MQTT mocked)."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_MQTT, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.mqtt import MqttServiceInfo
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_mqtt_message,
)

from custom_components.qingping_cgdn1.ble_provision import ProvisioningError
from custom_components.qingping_cgdn1.const import DOMAIN

FLOW = "custom_components.qingping_cgdn1.config_flow.QingpingConfigFlow"
BLE = SimpleNamespace(address="7C:C2:94:00:BE:F1", name="Qingping Air Monitor Lite")
WIFI_MAC = "7CC29400BEEF"
INPUT = {
    "name": "Woonkamer", "wifi_ssid": "Example", "wifi_password": "wifipass",
    "mqtt_host": "192.0.2.10", "mqtt_port": 1883,
    "mqtt_username": "qingping", "mqtt_password": "mqttpass",
}
MQTT_INPUT = {k: v for k, v in INPUT.items() if not k.startswith("wifi_")}


async def _start_menu(hass):
    with patch(f"{FLOW}._async_bt_defaults", AsyncMock(return_value={"mqtt_host": "192.0.2.10"})):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=BLE)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_menu"
    assert result["menu_options"] == ["bt_mqtt", "bt_setup"]
    flow, = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flow["context"]["title_placeholders"] == {"name": "QingPing (MQTT) BEEF"}
    return result


async def _choose(hass, result, step):
    with patch(f"{FLOW}._async_bt_defaults", AsyncMock(return_value={"mqtt_host": "192.0.2.10"})):
        return await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": step})


async def _start(hass):
    result = await _choose(hass, await _start_menu(hass), "bt_setup")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_setup"
    assert result["description_placeholders"]["mac"] == WIFI_MAC
    return result


async def _start_mqtt(hass):
    result = await _choose(hass, await _start_menu(hass), "bt_mqtt")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_mqtt"
    assert [str(k) for k in result["data_schema"].schema] == [
        "name", "mqtt_host", "mqtt_port", "mqtt_username", "mqtt_password"]   # no Wi-Fi asked
    return result


async def _run_progress(hass, result):
    """Advance through show_progress steps until a non-progress result.

    HA advances by itself when a progress task finishes; mocked tasks finish
    at once, so the first result may already be final.
    """
    flow_id = result["flow_id"]
    for _ in range(6):
        if result["type"] not in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
            return result
        await hass.async_block_till_done()
        result = await hass.config_entries.flow.async_configure(flow_id)
    return result


async def test_bt_provision_success(hass, mqtt_mock):
    result = await _start(hass)
    write = AsyncMock()
    with patch(f"{FLOW}._async_ble_write", write), \
         patch(f"{FLOW}._async_wait_for_mqtt", AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
        result = await _run_progress(hass, result)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Woonkamer"
    assert result["data"] == {"mac": WIFI_MAC, "name": "Woonkamer"}   # no secrets stored
    write.assert_awaited_once()


async def test_bt_provision_ble_error_returns_to_form(hass, mqtt_mock):
    result = await _start(hass)
    write = AsyncMock(side_effect=ProvisioningError("not in range"))
    with patch(f"{FLOW}._async_ble_write", write):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_setup"
    assert result["errors"] == {"base": "ble_failed"}
    assert result["description_placeholders"]["error"] == "not in range"
    write.assert_awaited_once()   # the form input is not re-submitted in a loop


async def test_bt_provision_timeout_then_add_anyway(hass, mqtt_mock):
    result = await _start(hass)
    with patch(f"{FLOW}._async_ble_write", AsyncMock()), \
         patch(f"{FLOW}._async_wait_for_mqtt", AsyncMock(return_value=False)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_timeout"
    result = await _choose(hass, result, "bt_finish")
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_bt_invalid_input(hass, mqtt_mock):
    result = await _start(hass)
    bad = {**INPUT, "mqtt_password": "with space"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], bad)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_provisioning"}


async def test_bt_already_configured(hass, mqtt_mock):
    MockConfigEntry(domain=DOMAIN, unique_id=WIFI_MAC, data={"mac": WIFI_MAC, "name": "x"}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=BLE)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


class _BleClient:
    """Connected client; the config flow picks the write routine."""

    disconnect = AsyncMock()


def _ble(mqtt_only, full):
    """Patch everything around the two write routines."""
    base = "custom_components.qingping_cgdn1.config_flow"
    modules = {   # not installed in the test environment
        "homeassistant.components.bluetooth": SimpleNamespace(
            async_ble_device_from_address=lambda *_a, **_k: object()),
        "bleak_retry_connector": SimpleNamespace(
            BleakClientWithServiceCache=object, establish_connection=AsyncMock(return_value=_BleClient())),
    }
    return (
        patch.dict("sys.modules", modules),
        patch(f"{base}.provision_mqtt", mqtt_only),
        patch(f"{base}.provision", full),
    )


async def test_bt_mqtt_only(hass, mqtt_mock):
    """Only broker details are asked and written; the Wi-Fi route is not used."""
    result = await _start_mqtt(hass)
    mqtt_only, full = AsyncMock(), AsyncMock()
    p1, p2, p3 = _ble(mqtt_only, full)
    with p1, p2, p3:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], MQTT_INPUT)
        for _ in range(50):   # not async_block_till_done: that waits for the MQTT timeout
            await asyncio.sleep(0)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["type"] is FlowResultType.SHOW_PROGRESS and result["step_id"] == "bt_wait"
        # a retained message is no proof that the monitor is on this broker now
        async_fire_mqtt_message(hass, f"qingping/{WIFI_MAC}/up", '{"type": "13"}', retain=True)
        for _ in range(50):
            await asyncio.sleep(0)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["step_id"] == "bt_wait"
        async_fire_mqtt_message(hass, f"qingping/{WIFI_MAC}/up", '{"type": "13"}')
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"mac": WIFI_MAC, "name": "Woonkamer"}
    full.assert_not_awaited()
    config = mqtt_only.await_args.args[1]
    assert config.wifi_ssid is None
    assert config.mqtt_payload() == b"192.0.2.10 1883 qingping mqttpass"


async def test_bt_mqtt_refused_then_write_again(hass, mqtt_mock):
    """Refused outside pairing mode: write again without retyping."""
    result = await _start_mqtt(hass)
    write = AsyncMock(side_effect=[ProvisioningError("refused"), None])
    with patch(f"{FLOW}._async_ble_write", write), \
         patch(f"{FLOW}._async_wait_for_mqtt", AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], MQTT_INPUT)
        result = await _run_progress(hass, result)
        assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_mqtt_failed"
        assert result["description_placeholders"]["error"] == "refused"
        result = await _choose(hass, result, "bt_write")
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert write.await_count == 2


@pytest.mark.parametrize("step", ["bt_mqtt", "bt_setup"])
async def test_bt_mqtt_refused_then_other_form(hass, mqtt_mock, step):
    """Both forms are clean (no old error) and keep what was entered, except the password."""
    result = await _start_mqtt(hass)
    with patch(f"{FLOW}._async_ble_write", AsyncMock(side_effect=ProvisioningError("refused"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**MQTT_INPUT, "mqtt_host": "192.0.2.99"})
        result = await _run_progress(hass, result)
    result = await _choose(hass, result, step)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == step
    assert not result["errors"]
    keys = {str(k): k for k in result["data_schema"].schema}
    assert keys["name"].default() == "Woonkamer"
    assert keys["mqtt_host"].default() == "192.0.2.99"
    assert ("wifi_ssid" in keys) is (step == "bt_setup")


async def test_bt_timeout_then_write_again(hass, mqtt_mock):
    result = await _start_mqtt(hass)
    write = AsyncMock()
    with patch(f"{FLOW}._async_ble_write", write), \
         patch(f"{FLOW}._async_wait_for_mqtt", AsyncMock(side_effect=[False, True])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], MQTT_INPUT)
        result = await _run_progress(hass, result)
        assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_timeout"
        result = await _choose(hass, result, "bt_write")
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert write.await_count == 2


async def _mqtt_discovery(hass, retain=False):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_MQTT},
        data=MqttServiceInfo(topic=f"qingping/{WIFI_MAC}/up", payload="{}", qos=0, retain=retain,
                             subscribed_topic="qingping/+/up", timestamp=0))


async def test_mqtt_discovery_replaces_untouched_bt_discovery(hass, mqtt_mock):
    """Already publishing on this broker: only a name is asked."""
    await _start_menu(hass)
    result = await _mqtt_discovery(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "confirm"
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["title_placeholders"] for f in flows] == [{"name": "QingPing (MQTT) BEEF"}]


async def test_mqtt_discovery_leaves_bt_setup_in_use_alone(hass, mqtt_mock):
    result = await _start_mqtt(hass)
    other = await _mqtt_discovery(hass)
    assert other["type"] is FlowResultType.ABORT and other["reason"] == "already_in_progress"
    assert [f["flow_id"] for f in hass.config_entries.flow.async_progress_by_handler(DOMAIN)] == [
        result["flow_id"]]


async def test_retained_message_does_not_replace_bt_discovery(hass, mqtt_mock):
    await _start_menu(hass)
    result = await _mqtt_discovery(hass, retain=True)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_in_progress"


async def test_manual_add_not_blocked_by_bt_discovery(hass, mqtt_mock):
    await _start_menu(hass)
    with patch(f"{FLOW}._async_scan", AsyncMock()):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Woonkamer", "mac": WIFI_MAC})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
