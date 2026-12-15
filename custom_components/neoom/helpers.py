"""Hilfsfunktionen für die neoom AI Integration."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, KNOWN_SETTINGS, SettingSpec

# Ab HA 2026.8 verweist DeviceInfo über die Registry-ID (via_device_id) auf das übergeordnete
# Gerät. Die Kennung über via_device ist veraltet und wird mit HA 2027.8 entfernt.
SUPPORTS_VIA_DEVICE_ID = "via_device_id" in dr.DeviceInfo.__annotations__


def gateway_identifier(site_id: str) -> tuple[str, str]:
    """Liefert die Geräte-Kennung des BEAAM Gateways einer Site.

    Pro Site (= Konfigurationseintrag) gibt es genau ein BEAAM Gateway.
    """
    return (DOMAIN, f"beaam_{site_id}")


def classify_setting(key: str, value: Any) -> tuple[SettingSpec | None, bool]:
    """Ordnet eine Einstellung genau einer Plattform zu.

    Returns:
        (Spezifikation, bekannt). Bekannte Einstellungen kommen aus KNOWN_SETTINGS. Für
        unbekannte rät eine Heuristik anhand von Schlüssel und Wert (Uhrzeit, Schalter, Zahl);
        (None, False), wenn keine Plattform passt.
    """
    if key in KNOWN_SETTINGS:
        return KNOWN_SETTINGS[key], True

    if isinstance(value, bool):
        # Die API liefert Werte als String, Zahl oder Boolean
        return SettingSpec("switch"), False
    if isinstance(value, str):
        if key.endswith("_TIME") and ":" in value:
            return SettingSpec("time"), False
        if value.lower() in ("true", "false"):
            return SettingSpec("switch"), False

    is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(value, str) and ":" not in value:
        try:
            float(value)
            is_number = "." in value or value.lstrip("-").isdigit()
        except ValueError:
            pass
    if "ENERGY" in key:
        # Energiewerte liefert die API in Wh
        return SettingSpec("number", unit="kWh", device_class="energy", max_value=1000, step=0.1, scale=1000), False
    if is_number or "POWER" in key:
        return SettingSpec("number"), False
    return None, False


def virtual_sg_ready_dp_id(thing_id: str) -> str:
    """Liefert die ID des virtuellen SG-Ready-Datenpunkts einer Wärmepumpe."""
    return f"{thing_id}_operating_mode_sg_ready"


def get_friendly_thing_name(beaam_config: dict[str, Any], thing_id: str, default_type: str) -> str:
    """Extrahiert einen benutzerfreundlichen Namen für ein Gerät (Thing) aus der BEAAM Konfiguration.

    Durchsucht zuerst das Thing-Objekt selbst und anschließend die siteInfo.
    Gibt als Fallback den bereinigten Gerätetyp zurück.
    """
    if not beaam_config:
        return default_type.replace("_", " ").title()

    # 1. Prüfen, ob das Thing selbst einen Namen hat
    things = beaam_config.get("things", {})
    thing = things.get(thing_id, {})
    if isinstance(thing, dict) and thing.get("name"):
        return str(thing["name"])

    # 2. siteInfo durchsuchen (z.B. gridConnections, inverters, storages, pvPlants)
    site_info = beaam_config.get("siteInfo", {})
    if isinstance(site_info, dict):
        for items in site_info.values():
            if isinstance(items, dict):
                for item_id, item_data in items.items():
                    # Ist die ID der Eintragung identisch mit unserer thing_id?
                    # Oder steht die thing_id als Wert in einem der Felder (z.B. meterThingId)?
                    if (
                        isinstance(item_data, dict)
                        and (item_id == thing_id or thing_id in item_data.values())
                        and item_data.get("name")
                    ):
                        return str(item_data["name"])

    # 3. Fallback auf den (lesbar gemachten) technischen Typen
    return default_type.replace("_", " ").title()


def external_plant_controls(beaam_config: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Liefert die External Plant Controls (Direkt-/Flexibilitätsvermarktung) aus der Konfiguration.

    Sie sind wie Things aufgebaut (type, dataPoints), haben aber keine Einstellungen. Nur Einträge,
    die ein Objekt sind, werden zurückgegeben.
    """
    epcs = (beaam_config or {}).get("externalPlantControls")
    if not isinstance(epcs, dict):
        return {}
    return {epc_id: epc for epc_id, epc in epcs.items() if isinstance(epc, dict)}


def is_generic_thing(thing_data: dict[str, Any]) -> bool:
    """Prüft, ob ein Gerät (Thing) ein Generic Device ist.

    Nur Generic Devices nehmen Werte per State-Ingest an. Erkannt werden sie am Typ
    ("generic", Groß-/Kleinschreibung wird ignoriert) oder am Feld genericDataIngest,
    mit dem das Gateway Geräte mit Daten-Ingest kennzeichnet.
    """
    if "GENERIC" in str(thing_data.get("type") or "").upper():
        return True
    return thing_data.get("genericDataIngest") is not None


def is_ingest_entity_wanted(
    hass: HomeAssistant, platform: str, unique_id: str, thing_data: dict[str, Any]
) -> bool:
    """Entscheidet, ob für einen Datenpunkt eine Ingest-Entität angelegt wird.

    Angelegt wird sie für Generic Devices sowie für bestehende Ingest-Entitäten,
    die der Benutzer selbst aktiviert hat (damit keine Automationen brechen).
    """
    if is_generic_thing(thing_data):
        return True

    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id)
    if entity_id is None:
        return False
    entry = registry.async_get(entity_id)
    return entry is not None and entry.disabled_by is None


def array_item_type(data_type: str) -> str | None:
    """Liefert den Elementtyp eines Array-Datenpunkts ("NUMBER_ARRAY[]" -> "NUMBER"), sonst None."""
    base = data_type.removesuffix("[]")
    if base.endswith("_ARRAY"):
        return base.removesuffix("_ARRAY")
    return None


def find_state(states: dict[str, Any], thing_id: str, dp_id: str, key: str) -> dict[str, Any] | None:
    """Sucht den aktuellen Zustand eines Datenpunkts (über die ID, sonst über den Schlüssel)."""
    return states.get(dp_id) or states.get(f"{thing_id}_{key}")


def parse_bool(value: Any) -> bool | None:
    """Wandelt einen Wert der API in einen Wahrheitswert um (die API liefert Booleans oder Strings)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str) and value.lower() in ("true", "false", "1", "0"):
        return value.lower() in ("true", "1")
    return None


def coerce_ingest_value(data_type: str | None, value: Any) -> Any:
    """Bringt einen Ingest-Wert in den Typ des Datenpunkts (NUMBER, BOOLEAN oder STRING).

    Werte aus der Oberfläche kommen als Text an. Ohne bekannten Datentyp bleibt der Wert unverändert.

    Raises:
        ValueError: Wenn der Wert nicht zum Datentyp passt.
    """
    if data_type == "NUMBER":
        if isinstance(value, bool):
            raise ValueError(f"'{value}' ist keine Zahl")
        number = float(value)
        return int(number) if number.is_integer() else number
    if data_type == "BOOLEAN":
        parsed = parse_bool(value)
        if parsed is None:
            raise ValueError(f"'{value}' ist kein Wahrheitswert")
        return parsed
    if data_type == "STRING":
        return str(value)
    return value
