"""Datensparsame Diagnose ohne Zugangsdaten oder Inhalte der API-Antworten."""

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import NeoomConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: NeoomConfigEntry) -> dict[str, Any]:
    """Nur bekannte Metadaten ausgeben. Auch IDs und freie Feldnamen können privat sein."""
    cloud = entry.runtime_data.cloud
    local = entry.runtime_data.local
    config = local.beaam_config or {}
    data = local.data or {}
    return {
        "entry": {"version": entry.version},
        "cloud": {"last_update_success": cloud.last_update_success},
        "local": {
            "last_update_success": local.last_update_success,
            "thing_count": len(config.get("things") or {}),
            "unreachable_count": len(local._unreachable_things),
            "state_index_size": len(data.get("states") or {}),
            "settings_device_count": len(data.get("settings") or {}),
        },
    }
