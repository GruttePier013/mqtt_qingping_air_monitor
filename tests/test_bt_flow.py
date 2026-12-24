"""Config flow: Bluetooth discovery + provisioning (BLE and MQTT mocked)."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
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


async def _start_menu(hass):
    with patch(f"{FLOW}._async_bt_defaults", AsyncMock(return_value={"mqtt_host": "192.0.2.10"})):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=BLE)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_menu"
    assert result["menu_options"] == ["bt_existing", "bt_setup"]
    assert result["description_placeholders"]["broker"] == "192.0.2.10:1883"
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


async def _start_existing(hass, name="Woonkamer"):
    result = await _choose(hass, await _start_menu(hass), "bt_existing")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_existing"
    assert list(result["data_schema"].schema) == ["name"]   # no Wi-Fi or MQTT details asked
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"name": name})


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
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_timeout"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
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


async def test_bt_existing_added_without_ble(hass, mqtt_mock):
    """Already on the broker: only a name, no BLE write, added on the first message."""
    with patch(f"{FLOW}._async_ble_write", AsyncMock()) as write:
        result = await _start_existing(hass)
        assert result["type"] is FlowResultType.SHOW_PROGRESS and result["step_id"] == "bt_listen"
        down = [c.args for c in mqtt_mock.async_publish.call_args_list
                if c.args[0] == f"qingping/{WIFI_MAC}/down"]
        assert json.loads(down[0][1])["type"] == "12"

        async_fire_mqtt_message(hass, f"qingping/{WIFI_MAC}/up", '{"type": "13"}')
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entries = hass.config_entries.async_entries(DOMAIN)
    assert [e.data for e in entries] == [{"mac": WIFI_MAC, "name": "Woonkamer"}]
    write.assert_not_awaited()


async def _not_heard(hass):
    with patch("custom_components.qingping_cgdn1.config_flow.LISTEN_SECONDS", 0.05):
        result = await _start_existing(hass)
        # a retained message is no proof that the monitor is on this broker now
        async_fire_mqtt_message(hass, f"qingping/{WIFI_MAC}/up", '{"type": "13"}', retain=True)
        result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.MENU and result["step_id"] == "bt_not_heard"
    return result


async def test_bt_existing_not_heard_add_anyway(hass, mqtt_mock):
    result = await _choose(hass, await _not_heard(hass), "bt_finish")
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Woonkamer"


async def test_bt_existing_not_heard_then_listen_again(hass, mqtt_mock):
    result = await _not_heard(hass)
    result = await _choose(hass, result, "bt_listen")
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    async_fire_mqtt_message(hass, f"qingping/{WIFI_MAC}/up", '{"type": "13"}')
    result = await _run_progress(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_bt_existing_not_heard_then_bluetooth_setup(hass, mqtt_mock):
    result = await _choose(hass, await _not_heard(hass), "bt_setup")
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "bt_setup"
    assert result["data_schema"]({**INPUT, "name": "Woonkamer"})
    name = next(k for k in result["data_schema"].schema if k == "name")
    assert name.default() == "Woonkamer"   # name entered earlier is kept


async def test_manual_add_not_blocked_by_bt_discovery(hass, mqtt_mock):
    await _start_menu(hass)
    with patch(f"{FLOW}._async_scan", AsyncMock()):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Woonkamer", "mac": WIFI_MAC})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
