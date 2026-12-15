"""Tests für External Plant Controls (Direkt-/Flexibilitätsvermarktung, nur lesend)."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neoom.const import DOMAIN

from .conftest import BEAAM_IP, ENTRY_DATA, SITE_ID, make_beaam_config, mock_apis

EPC_ID = "epc-1"
EPC_CONFIG = {
    EPC_ID: {
        "type": "DIRECT_MARKETING",
        "extensionThingId": "ext-1",
        "dataPoints": {
            "dp-epc-trader": {"key": "CONNECTION_TRADER", "dataType": "BOOLEAN", "unitOfMeasure": "None"},
            "dp-epc-failure": {"key": "SYSTEM_FAILURE", "dataType": "BOOLEAN", "unitOfMeasure": "None"},
            "dp-epc-power": {"key": "ACTIVE_POWER", "dataType": "NUMBER", "unitOfMeasure": "W"},
            "dp-epc-mode": {"key": "POWER_CONTROL_MODE", "dataType": "STRING", "unitOfMeasure": "None"},
        },
    }
}
EPC_STATES = {
    EPC_ID: [
        {"dataPointId": "dp-epc-trader", "key": "CONNECTION_TRADER", "value": True, "ts": 1},
        {"dataPointId": "dp-epc-failure", "key": "SYSTEM_FAILURE", "value": False, "ts": 1},
        {"dataPointId": "dp-epc-power", "key": "ACTIVE_POWER", "value": -1500, "ts": 1},
        {"dataPointId": "dp-epc-mode", "key": "POWER_CONTROL_MODE", "value": "LOCAL", "ts": 1},
    ]
}


async def _setup(hass: HomeAssistant, aioclient_mock) -> MockConfigEntry:
    config = make_beaam_config()
    config["externalPlantControls"] = EPC_CONFIG
    mock_apis(aioclient_mock, config, epc_states=EPC_STATES)
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=SITE_ID, title="Haus", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, platform: str, unique_id: str):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return hass.states.get(entity_id)


async def test_epc_datapoints_become_entities(hass: HomeAssistant, aioclient_mock) -> None:
    """Die Datenpunkte einer External Plant Control erscheinen als Sensoren und Binärsensoren."""
    await _setup(hass, aioclient_mock)

    power = _state(hass, "sensor", f"{EPC_ID}_dp-epc-power")
    assert float(power.state) == -1500
    assert power.attributes["device_class"] == SensorDeviceClass.POWER

    assert _state(hass, "sensor", f"{EPC_ID}_dp-epc-mode").state == "LOCAL"

    trader = _state(hass, "binary_sensor", f"{EPC_ID}_dp-epc-trader")
    assert trader.state == STATE_ON
    assert trader.attributes["device_class"] == BinarySensorDeviceClass.CONNECTIVITY

    failure = _state(hass, "binary_sensor", f"{EPC_ID}_dp-epc-failure")
    assert failure.state == STATE_OFF
    assert failure.attributes["device_class"] == BinarySensorDeviceClass.PROBLEM

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, EPC_ID)})
    assert device is not None
    assert device.name == "neoom Direct Marketing"


async def test_epc_states_read_without_liveness_update(hass: HomeAssistant, aioclient_mock) -> None:
    """Home Assistant liest nur mit und meldet sich nicht als aktiver Händler."""
    await _setup(hass, aioclient_mock)

    calls = [
        url for method, url, _data, _headers in aioclient_mock.mock_calls
        if method == "GET" and f"/externalPlantControls/{EPC_ID}/states" in str(url)
    ]
    assert calls
    assert all(url.query.get("livenessUpdate") == "false" for url in calls)
    assert all(str(url).startswith(f"http://{BEAAM_IP}/api/v1/") for url in calls)


async def test_no_epc_no_extra_requests(hass: HomeAssistant, aioclient_mock) -> None:
    """Ohne External Plant Controls (Normalfall) fragt die Integration den Endpunkt nicht ab."""
    mock_apis(aioclient_mock, make_beaam_config())
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=SITE_ID, title="Haus", data=ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()

    assert not any("externalPlantControls" in str(url) for _m, url, _d, _h in aioclient_mock.mock_calls)
