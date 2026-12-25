"""Integration tests for startup and recovery with independent API failures."""

from datetime import timedelta

import aiohttp
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.neoom.const import CLOUD_API_URL, DOMAIN

from .conftest import (
    BEAAM_IP,
    ENTRY_DATA,
    INVERTER_ID,
    SITE_ID,
    make_beaam_config,
    mock_apis,
)

SITE = f"{CLOUD_API_URL}/sites/{SITE_ID}"
FLOW = f"{SITE}/energy-flow/latest"
LOCAL = f"http://{BEAAM_IP}/api/v1/site/configuration"


async def _load(hass, client):
    mock_apis(client, make_beaam_config())
    entry = MockConfigEntry(
        domain=DOMAIN, version=2, unique_id=SITE_ID, data=ENTRY_DATA
    )
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return entry


def _id(hass, uid):
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, uid)
    assert entity_id
    return entity_id


async def _poll(hass, cloud):
    async_fire_time_changed(
        hass, dt_util.utcnow() + cloud.update_interval + timedelta(seconds=2)
    )
    await hass.async_block_till_done(wait_background_tasks=True)


@pytest.mark.parametrize(
    ("url", "failure"),
    [
        (SITE, {"exc": TimeoutError}),
        (SITE, {"exc": aiohttp.ClientConnectionError}),
        (SITE, {"status": 429}),
        (FLOW, {"status": 503}),
    ],
)
async def test_local_start_and_scheduled_cloud_recovery(
    hass, aioclient_mock, url, failure
):
    aioclient_mock.get(url, **failure)
    entry = await _load(hass, aioclient_mock)
    assert entry.state is ConfigEntryState.LOADED
    cloud = entry.runtime_data.cloud
    assert not cloud.last_update_success
    assert not hass.config_entries.flow.async_progress()
    local_id = _id(hass, f"{INVERTER_ID}_dp-inv-power")
    price_id = _id(hass, f"{SITE_ID}_electricity_price")
    assert float(hass.states.get(local_id).state) == 100
    assert hass.states.get(price_id).state == STATE_UNAVAILABLE
    assert (
        hass.states.get(_id(hass, f"{SITE_ID}_gateways_online_state")).state
        == STATE_UNAVAILABLE
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        SITE, json={"electricity_price": 29, "co2_factor": 0.4, "new_field": 3}
    )
    mock_apis(aioclient_mock, make_beaam_config())
    await _poll(hass, cloud)
    assert cloud.last_update_success
    assert hass.states.get(price_id).state == "29"
    assert hass.states.get(_id(hass, f"{SITE_ID}_co2_factor")).state == "0.4"
    generic = _id(hass, f"{SITE_ID}_new_field")
    assert (
        er.async_get(hass).async_get(generic).disabled_by
        is er.RegistryEntryDisabler.INTEGRATION
    )
    await cloud.async_refresh()
    await hass.async_block_till_done()
    assert _id(hass, f"{SITE_ID}_new_field") == generic
    assert _id(hass, f"{INVERTER_ID}_dp-inv-power") == local_id
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_reload_offline_keeps_registry_and_custom_name(hass, aioclient_mock):
    aioclient_mock.get(SITE, json={"electricity_price": 31, "co2_factor": 0.2})
    entry = await _load(hass, aioclient_mock)
    registry = er.async_get(hass)
    uid = f"{SITE_ID}_co2_factor"
    entity_id = _id(hass, uid)
    original = registry.async_update_entity(entity_id, name="My CO2")
    aioclient_mock.clear_requests()
    aioclient_mock.get(FLOW, status=502)
    mock_apis(aioclient_mock, make_beaam_config())
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _id(hass, uid) == entity_id
    assert registry.async_get(entity_id).id == original.id
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    cloud = entry.runtime_data.cloud
    await cloud.async_refresh()
    assert registry.async_get(entity_id).name == "My CO2"
    aioclient_mock.clear_requests()
    aioclient_mock.get(SITE, json={"electricity_price": 32, "co2_factor": 0.5})
    mock_apis(aioclient_mock, make_beaam_config())
    await _poll(hass, cloud)
    assert registry.async_get(entity_id).id == original.id
    assert registry.async_get(entity_id).name == "My CO2"
    assert hass.states.get(entity_id).state == "0.5"


@pytest.mark.parametrize("offline", [False, True])
async def test_local_required(hass, aioclient_mock, offline):
    if offline:
        aioclient_mock.get(SITE, status=503)
    aioclient_mock.get(LOCAL, exc=TimeoutError)
    entry = await _load(hass, aioclient_mock)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.services.has_service(DOMAIN, "ingest_state")
    assert not hass.config_entries.flow.async_progress()


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("url", [SITE, FLOW, LOCAL])
async def test_auth_not_treated_as_outage(hass, aioclient_mock, url, status):
    if url == LOCAL:
        aioclient_mock.get(SITE, status=503)
    aioclient_mock.get(url, status=status)
    entry = await _load(hass, aioclient_mock)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [
        f["context"]["source"] for f in hass.config_entries.flow.async_progress()
    ] == ["reauth"]


async def test_unload_before_recovery(hass, aioclient_mock):
    aioclient_mock.get(SITE, status=503)
    entry = await _load(hass, aioclient_mock)
    cloud = entry.runtime_data.cloud
    assert await hass.config_entries.async_unload(entry.entry_id)
    aioclient_mock.clear_requests()
    await _poll(hass, cloud)
    assert not aioclient_mock.mock_calls


@pytest.mark.parametrize("status", [400, 404])
async def test_non_transient_response_does_not_enable_fallback(
    hass, aioclient_mock, status
):
    aioclient_mock.get(SITE, status=status)
    entry = await _load(hass, aioclient_mock)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not hass.services.has_service(DOMAIN, "ingest_state")


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_failure_during_recovery_starts_reauth(hass, aioclient_mock, status):
    aioclient_mock.get(SITE, status=503)
    entry = await _load(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(SITE, status=status)
    mock_apis(aioclient_mock, make_beaam_config())
    await _poll(hass, entry.runtime_data.cloud)
    assert [
        f["context"]["source"] for f in hass.config_entries.flow.async_progress()
    ] == ["reauth"]
    assert entry.runtime_data.local.last_update_success
    assert not entry.runtime_data.cloud.last_update_success


async def test_invalid_recovery_cannot_remove_optional_sensor(hass, aioclient_mock):
    aioclient_mock.get(SITE, json={"co2_factor": 0.2})
    entry = await _load(hass, aioclient_mock)
    uid = f"{SITE_ID}_co2_factor"
    entity_id = _id(hass, uid)
    aioclient_mock.clear_requests()
    aioclient_mock.get(SITE, exc=TimeoutError)
    mock_apis(aioclient_mock, make_beaam_config())
    assert await hass.config_entries.async_reload(entry.entry_id)
    aioclient_mock.clear_requests()
    aioclient_mock.get(SITE, json=[])
    mock_apis(aioclient_mock, make_beaam_config())
    await _poll(hass, entry.runtime_data.cloud)
    assert not entry.runtime_data.cloud.last_update_success
    assert _id(hass, uid) == entity_id
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
