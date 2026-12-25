"""Tests für das Senden von Einstellungen und Befehlen an das BEAAM Gateway."""

import asyncio
import logging
import time
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientConnectionError
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.neoom.const import (
    DOMAIN,
    SETTING_REFRESH_DELAY,
    SETTINGS_REFRESH_INTERVAL,
)
from custom_components.neoom.coordinator import NeoomLocalCoordinator

from .conftest import (
    BEAAM_IP,
    ENTRY_DATA,
    GENERIC_ID,
    INVERTER_ID,
    SITE_ID,
    make_beaam_config,
    mock_apis,
)

THING_URL = f"http://{BEAAM_IP}/api/v1/things/{INVERTER_ID}"


async def _setup(hass: HomeAssistant, aioclient_mock) -> tuple[MockConfigEntry, NeoomLocalCoordinator]:
    mock_apis(aioclient_mock, make_beaam_config())
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=SITE_ID, data=ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return entry, entry.runtime_data.local


def _fire_after_delay(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SETTING_REFRESH_DELAY + 0.1))


async def test_send_setting_refreshes_in_background(hass: HomeAssistant, aioclient_mock) -> None:
    """Die Einstellung kehrt nach dem PUT zurück; der Refresh folgt zeitversetzt und nur einmal."""
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.put(f"{THING_URL}/settings", json={})

    with patch.object(local, "async_request_refresh", AsyncMock()) as refresh:
        await local.async_send_setting(INVERTER_ID, "MAX_POWER", 5000)
        await local.async_send_setting(INVERTER_ID, "MAX_POWER", 6000)

        assert local.data["settings"][INVERTER_ID]["MAX_POWER"] == "6000"
        refresh.assert_not_awaited()

        _fire_after_delay(hass)
        await hass.async_block_till_done()
        refresh.assert_awaited_once()


async def test_send_setting_error_skips_refresh(hass: HomeAssistant, aioclient_mock) -> None:
    """Lehnt das Gateway die Einstellung ab, wird der Fehler gemeldet und kein Refresh geplant."""
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.put(f"{THING_URL}/settings", status=400)

    with patch.object(local, "async_request_refresh", AsyncMock()) as refresh:
        with pytest.raises(HomeAssistantError, match="MAX_POWER abgelehnt \\(HTTP 400"):
            await local.async_send_setting(INVERTER_ID, "MAX_POWER", 5000)

        _fire_after_delay(hass)
        await hass.async_block_till_done()
        refresh.assert_not_awaited()


async def test_rejected_command_raises_readable_error(hass: HomeAssistant, aioclient_mock) -> None:
    """Lehnt das Gateway einen Befehl ab, kommt eine lesbare Meldung statt eines rohen HTTP-Fehlers."""
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{THING_URL}/commands", status=500)

    with pytest.raises(HomeAssistantError, match="Befehl MODE abgelehnt \\(HTTP 500"):
        await local.async_send_command(INVERTER_ID, "MODE", "FORCE_1_PHASE")


async def test_unload_cancels_pending_setting_refresh(hass: HomeAssistant, aioclient_mock) -> None:
    """Ein noch geplanter Refresh läuft nach dem Entladen nicht mehr."""
    entry, local = await _setup(hass, aioclient_mock)
    aioclient_mock.put(f"{THING_URL}/settings", json={})

    with patch.object(local, "async_request_refresh", AsyncMock()) as refresh:
        await local.async_send_setting(INVERTER_ID, "MAX_POWER", 5000)
        assert await hass.config_entries.async_unload(entry.entry_id)

        _fire_after_delay(hass)
        await hass.async_block_till_done()
        refresh.assert_not_awaited()


@pytest.mark.parametrize(
    ("endpoint", "send"),
    [
        ("commands", lambda local: local.async_send_command(INVERTER_ID, "MODE", "AUTO")),
        ("states", lambda local: local.async_ingest_state(INVERTER_ID, "POWER", 100)),
    ],
)
async def test_refresh_runs_outside_send_timeout(hass: HomeAssistant, aioclient_mock, endpoint, send) -> None:
    """Der Refresh nach Befehl/Ingest läuft erst nach dem 10-s-Timeout des Sendens."""
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{THING_URL}/{endpoint}", json={})
    order: list[str] = []

    with (
        patch("custom_components.neoom.coordinator.asyncio.timeout") as timeout,
        patch.object(local, "async_request_refresh", AsyncMock(side_effect=lambda: order.append("refresh"))),
    ):
        timeout.return_value.__aenter__ = AsyncMock()
        timeout.return_value.__aexit__ = AsyncMock(side_effect=lambda *_: order.append("timeout_end") or False)
        await send(local)

    assert order == ["timeout_end", "refresh"]


async def test_states_and_settings_fetched_in_one_round(hass: HomeAssistant, aioclient_mock) -> None:
    """States und Settings laufen gleichzeitig; die Ergebnisse landen beim richtigen Thing."""
    _, local = await _setup(hass, aioclient_mock)
    local._settings_refresh_due = 0.0
    settings_started = asyncio.Event()
    overlapped: list[bool] = []

    async def _state(thing_id: str, _headers: dict) -> dict:
        # In zwei getrennten Runden würde keine Settings-Abfrage starten, solange States laufen
        try:
            async with asyncio.timeout(1):
                await settings_started.wait()
            overlapped.append(True)
        except TimeoutError:
            overlapped.append(False)
        return {"states": [{"dataPointId": f"dp-{thing_id}", "key": "POWER", "value": 1}]}

    async def _settings(thing_id: str, _headers: dict) -> dict:
        settings_started.set()
        return {"settings": [{"key": "MAX_POWER", "value": f"{thing_id}-max"}]}

    with (
        patch.object(local, "_fetch_thing_state", side_effect=_state),
        patch.object(local, "_fetch_thing_settings", side_effect=_settings),
    ):
        data = await local._async_update_data()

    assert overlapped and all(overlapped)
    for thing_id in local.beaam_config["things"]:
        assert data["states"][f"{thing_id}_POWER"]["value"] == 1
        assert data["settings"][thing_id] == {"MAX_POWER": f"{thing_id}-max"}


def _override(aioclient_mock, url: str, status: int) -> None:
    """Antwortet auf url mit status, alle anderen Abfragen wie gewohnt (erster Treffer gewinnt)."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(url, status=status)
    mock_apis(aioclient_mock, make_beaam_config())


async def test_unreachable_thing_logged_once_and_recovery(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Fällt ein Thing aus, gibt es genau eine Warnung; bei Erholung eine Info."""
    _, local = await _setup(hass, aioclient_mock)
    caplog.set_level(logging.DEBUG, logger="custom_components.neoom")

    _override(aioclient_mock, f"{THING_URL}/states", 500)
    await local._async_update_data()
    await local._async_update_data()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and INVERTER_ID in r.getMessage()]
    assert len(warnings) == 1
    assert "states: HTTP 500" in warnings[0].getMessage()

    caplog.clear()
    aioclient_mock.clear_requests()
    mock_apis(aioclient_mock, make_beaam_config())
    data = await local._async_update_data()
    assert f"{INVERTER_ID}_POWER" in data["states"]
    infos = [r for r in caplog.records if r.levelno == logging.INFO and "wieder erreichbar" in r.getMessage()]
    assert len(infos) == 1
    assert INVERTER_ID in infos[0].getMessage()


async def test_settings_404_is_not_an_error(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Things ohne Einstellungen (404 auf /settings) erzeugen keine Warnung."""
    _, local = await _setup(hass, aioclient_mock)
    _override(aioclient_mock, f"{THING_URL}/settings", 404)
    local._settings_refresh_due = 0.0

    data = await local._async_update_data()

    assert data["settings"][INVERTER_ID] == {}
    assert local._things_without_settings == {INVERTER_ID}
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING and r.name.startswith("custom_components.neoom")]


def _settings_requests(aioclient_mock) -> list[str]:
    return [str(call[1]) for call in aioclient_mock.mock_calls if call[0] == "GET" and str(call[1]).endswith("/settings")]


async def test_settings_polled_less_often_than_states(hass: HomeAssistant, aioclient_mock) -> None:
    """Einstellungen werden nur alle SETTINGS_REFRESH_INTERVAL Sekunden abgefragt; der Stand bleibt erhalten."""
    mock_apis(
        aioclient_mock,
        make_beaam_config(),
        thing_settings={INVERTER_ID: [{"key": "PRIORITY", "value": "1"}]},
    )
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=SITE_ID, data=ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    local = entry.runtime_data.local

    aioclient_mock.mock_calls.clear()
    data = await local._async_update_data()
    assert _settings_requests(aioclient_mock) == []
    assert data["settings"][INVERTER_ID] == {"PRIORITY": "1"}
    assert f"{INVERTER_ID}_POWER" in data["states"]

    # Nach Ablauf des Intervalls werden die Einstellungen wieder abgefragt
    assert local._settings_refresh_due > time.monotonic() + SETTINGS_REFRESH_INTERVAL - 5
    local._settings_refresh_due = 0.0
    await local._async_update_data()
    assert len(_settings_requests(aioclient_mock)) == len(local.beaam_config["things"])


async def test_things_without_settings_are_skipped(hass: HomeAssistant, aioclient_mock) -> None:
    """Things mit 404 auf /settings werden bis zum nächsten Laden der Gerätestruktur nicht mehr gefragt."""
    _, local = await _setup(hass, aioclient_mock)
    _override(aioclient_mock, f"{THING_URL}/settings", 404)
    local._settings_refresh_due = 0.0
    await local._async_update_data()

    aioclient_mock.mock_calls.clear()
    local._settings_refresh_due = 0.0
    data = await local._async_update_data()

    assert f"{THING_URL}/settings" not in _settings_requests(aioclient_mock)
    assert data["settings"][INVERTER_ID] == {}


async def test_setting_error_does_not_flap_between_settings_rounds(
    hass: HomeAssistant, aioclient_mock, caplog: pytest.LogCaptureFixture
) -> None:
    """Ein Settings-Fehler gilt bis zur nächsten Settings-Abfrage (keine Erholungsmeldung dazwischen)."""
    _, local = await _setup(hass, aioclient_mock)
    caplog.set_level(logging.DEBUG, logger="custom_components.neoom")
    _override(aioclient_mock, f"{THING_URL}/settings", 500)
    local._settings_refresh_due = 0.0

    await local._async_update_data()
    await local._async_update_data()

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and INVERTER_ID in r.getMessage()]
    assert len(warnings) == 1
    assert "settings: HTTP 500" in warnings[0].getMessage()
    assert not [r for r in caplog.records if "wieder erreichbar" in r.getMessage()]


async def test_gateway_outage_and_scheduled_recovery(hass: HomeAssistant, aioclient_mock) -> None:
    """Ein kompletter Ausfall setzt HA auf unavailable, der nächste Poll stellt den Wert wieder her."""
    _, local = await _setup(hass, aioclient_mock)
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{INVERTER_ID}_dp-inv-power")
    assert entity_id and float(hass.states.get(entity_id).state) == 100
    previous = local.data
    local._settings_refresh_due = 0
    with patch.object(local.session, "get", side_effect=ClientConnectionError("offline")):
        await local.async_refresh()
    assert not local.last_update_success
    assert isinstance(local.last_exception, UpdateFailed)
    assert local.data is previous
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    aioclient_mock.clear_requests()
    mock_apis(aioclient_mock, make_beaam_config(), thing_states={INVERTER_ID: [{"key": "POWER", "value": 321}]})
    async_fire_time_changed(hass, dt_util.utcnow() + local.update_interval + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert local.last_update_success
    assert float(hass.states.get(entity_id).state) == 321


async def test_partial_outage_updates_reachable_meter(hass: HomeAssistant, aioclient_mock) -> None:
    """Auch ohne Site-Status und Wechselrichter bleibt der Fremdzähler aktuell."""
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{BEAAM_IP}/api/v1/site/state", status=503)
    aioclient_mock.get(f"{THING_URL}/states", status=503)
    mock_apis(aioclient_mock, make_beaam_config(), thing_states={GENERIC_ID: [{"key": "POWER", "value": 456}]})
    await local.async_refresh()
    assert local.last_update_success
    assert INVERTER_ID in local._unreachable_things
    assert f"{INVERTER_ID}_POWER" not in local.data["states"]
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{GENERIC_ID}_dp-gen-power")
    assert entity_id and float(hass.states.get(entity_id).state) == 456


async def test_private_payloads_and_transport_errors(hass: HomeAssistant, aioclient_mock, caplog) -> None:
    """Weder Servertext, Eingabewert noch Ausnahme gelangt in die Integrationslogs."""
    entry, local = await _setup(hass, aioclient_mock)
    caplog.set_level(logging.DEBUG, logger="custom_components.neoom")
    secret = "synthetic-private-payload"
    aioclient_mock.put(f"{THING_URL}/settings", json={"unknown": secret})
    await local.async_send_setting(INVERTER_ID, "MODE", secret)
    with patch.object(local.session, "post", side_effect=ClientConnectionError(secret)):
        for send in (local.async_send_command, local.async_ingest_state):
            with pytest.raises(HomeAssistantError) as error:
                await send(INVERTER_ID, "MODE", secret)
            assert secret not in str(error.value)
    with patch.object(local.session, "get", side_effect=ClientConnectionError(secret)):
        await local.async_refresh()
        await entry.runtime_data.cloud.async_refresh()
    assert secret not in caplog.text


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("path", [f"things/{INVERTER_ID}/states", f"things/{INVERTER_ID}/settings", "externalPlantControls/epc/states"])
async def test_scoped_access_denial_preserves_meter(hass, aioclient_mock, path, status):
    _, local = await _setup(hass, aioclient_mock)
    local.beaam_config["externalPlantControls"] = {"epc": {}}
    local._settings_refresh_due = 0
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"http://{BEAAM_IP}/api/v1/{path}", status=status)
    mock_apis(aioclient_mock, local.beaam_config)
    await local.async_refresh()
    assert local.last_update_success
    assert local.data["states"][f"{GENERIC_ID}_POWER"]["value"] == 100
    assert ("epc" if path.startswith("external") else INVERTER_ID) in local._unreachable_things
    assert not hass.config_entries.flow.async_progress()


@pytest.mark.parametrize("status", [401, 403])
async def test_gateway_denies_all_state_reads(hass, aioclient_mock, status):
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    base = f"http://{BEAAM_IP}/api/v1"
    aioclient_mock.get(f"{base}/site/state", status=503)
    for tid in local.beaam_config["things"]:
        aioclient_mock.get(f"{base}/things/{tid}/states", status=status)
    await local.async_refresh()
    await hass.async_block_till_done()
    assert not local.last_update_success
    assert [f["context"]["source"] for f in hass.config_entries.flow.async_progress()] == ["reauth"]


async def test_large_gateway_limits_all_detail_reads(hass, aioclient_mock):
    _, local = await _setup(hass, aioclient_mock)
    local.beaam_config["things"] = {str(i): {} for i in range(40)}
    local.beaam_config["externalPlantControls"] = {"epc": {}}
    local._settings_refresh_due = 0
    active = peak = 0

    async def fetch(tid, _headers):
        nonlocal active, peak
        active += 1
        peak = max(active, peak)
        try:
            await asyncio.sleep(0)
            return {"states": [{"key": "POWER", "value": tid}], "settings": []}
        finally:
            active -= 1

    with (
        patch.object(local, "_fetch_thing_state", side_effect=fetch),
        patch.object(local, "_fetch_thing_settings", side_effect=fetch),
        patch.object(local, "_fetch_epc_state", side_effect=fetch),
    ):
        await local.async_refresh()
    assert 1 < peak <= 8
    assert active == 0
    assert len(local.data["settings"]) == 40
    assert local.data["states"]["epc_POWER"]["value"] == "epc"
    assert local.data["states"]["39_POWER"]["value"] == "39"


async def test_slow_details_keep_completed_states(hass, aioclient_mock):
    _, local = await _setup(hass, aioclient_mock)
    original = local._fetch_thing_state
    cancelled = asyncio.Event()
    timeout = asyncio.timeout

    async def slow(tid, headers):
        if tid == INVERTER_ID:
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        return await original(tid, headers)

    # Shorten the outer guard too, so a regression cannot hang the test.
    with (
        patch.object(local, "_fetch_thing_state", side_effect=slow),
        patch("asyncio.timeout", side_effect=lambda delay: timeout(0.5 if delay == 20 else delay)),
        patch("custom_components.neoom.coordinator.DETAIL_BUDGET", 0.1),
    ):
        await local.async_refresh()
    assert cancelled.is_set()
    assert local.last_update_success
    assert local.data["states"][f"{GENERIC_ID}_POWER"]["value"] == 100
    assert f"{INVERTER_ID}_POWER" not in local.data["states"]
    await local.async_refresh()
    assert local.data["states"][f"{INVERTER_ID}_POWER"]["value"] == 100


@pytest.mark.parametrize("status", [401, 403])
async def test_site_access_denial(hass, aioclient_mock, status):
    """A forbidden site summary alone does not invalidate readable meters."""
    _, local = await _setup(hass, aioclient_mock)
    _override(aioclient_mock, f"http://{BEAAM_IP}/api/v1/site/state", status)
    await local.async_refresh()
    await hass.async_block_till_done()
    flows = [f["context"]["source"] for f in hass.config_entries.flow.async_progress()]
    if status == 401:
        assert flows == ["reauth"]
        assert not local.last_update_success
    else:
        assert not flows
        assert local.last_update_success
        assert local.data["states"][f"{GENERIC_ID}_POWER"]["value"] == 100


@pytest.mark.parametrize("failure", [{"status": 401}, {"status": 403}, {"exc": TimeoutError}])
async def test_command_never_retried(hass, aioclient_mock, failure):
    _, local = await _setup(hass, aioclient_mock)
    aioclient_mock.post(f"{THING_URL}/commands", **failure)
    with patch.object(local.session, "post", wraps=local.session.post) as post:
        with pytest.raises(HomeAssistantError):
            await local.async_send_command(INVERTER_ID, "MODE", "FORCE_1_PHASE")
        post.assert_called_once()
