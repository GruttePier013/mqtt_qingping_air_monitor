"""Repair issues + fix flows for Qingping CGDN1."""
from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DOMAIN


def issue_id(kind: str, mac: str) -> str:
    return f"{kind}_{mac}"


def device_link(device_id: str | None) -> str:
    """Relative link to the device page (Markdown in repair texts); integration page if unknown."""
    return f"/config/devices/device/{device_id}" if device_id else "/config/integrations/integration/" + DOMAIN


@callback
def raise_temp_step(
    hass: HomeAssistant,
    entry_id: str,
    mac: str,
    name: str,
    device_id: str | None,
    *,
    before: float,
    after: float,
    correction: float,
    when: float | None = None,
) -> None:
    """(Re)create the fixable 'temperature step' issue with the latest values."""
    at = dt_util.as_local(dt_util.utc_from_timestamp(when)) if when else dt_util.now()
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id("temp_step", mac),
        is_fixable=True,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="temp_step",
        translation_placeholders={
            "name": name,
            "device_url": device_link(device_id),
            "before": f"{before:.2f}",
            "after": f"{after:.2f}",
            "delta": f"{after - before:+.2f}",
            "correction": f"{correction:+.2f}",
            "time": at.strftime("%d-%m %H:%M"),
        },
        data={"entry_id": entry_id, "mac": mac},
    )


@callback
def raise_offline(hass: HomeAssistant, mac: str, name: str, minutes: int, device_id: str | None = None) -> None:
    ir.async_create_issue(
        hass, DOMAIN, issue_id("offline", mac),
        is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key="offline",
        translation_placeholders={
            "name": name, "minutes": str(minutes), "mac": mac, "device_url": device_link(device_id),
        },
    )


@callback
def raise_sensor_fault(hass: HomeAssistant, mac: str, name: str, sensors: str, device_id: str | None = None) -> None:
    ir.async_create_issue(
        hass, DOMAIN, issue_id("sensor_fault", mac),
        is_fixable=False, severity=ir.IssueSeverity.WARNING,
        translation_key="sensor_fault",
        translation_placeholders={"name": name, "sensors": sensors, "device_url": device_link(device_id)},
    )


@callback
def clear(hass: HomeAssistant, kind: str, mac: str) -> None:
    ir.async_delete_issue(hass, DOMAIN, issue_id(kind, mac))


@callback
def clear_all(hass: HomeAssistant, mac: str) -> None:
    for kind in ("temp_step", "offline", "sensor_fault"):
        clear(hass, kind, mac)


class TempStepRepairFlow(RepairsFlow):
    """Decide about a corrected temperature step: keep it, or the new level is right."""

    def __init__(self, data: dict[str, Any] | None) -> None:
        self._data = data or {}

    def _client(self) -> Any:
        entry = self.hass.config_entries.async_get_entry(self._data.get("entry_id", ""))
        return getattr(entry, "runtime_data", None) if entry else None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        return self.async_show_menu(step_id="init", menu_options=["keep", "reset"])

    async def async_step_keep(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """The old level is correct: keep the correction, it no longer expires."""
        client = self._client()
        if client is not None:
            client.keep_temp_step()
        return self.async_create_entry(data={})

    async def async_step_reset(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """The new level is correct: correction to 0."""
        client = self._client()
        if client is not None:
            client.set_temp_step(0.0)
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    return TempStepRepairFlow(data)
