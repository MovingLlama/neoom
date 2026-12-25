"""Tests für Reauth, Reconfigure und Optionen-Fluss."""

from unittest.mock import patch

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.neoom.const import (
    CLOUD_API_URL,
    CONF_BEAAM_IP,
    CONF_BEAAM_KEY,
    CONF_CLOUD_TOKEN,
    CONF_SCAN_INTERVAL_CLOUD,
    CONF_SCAN_INTERVAL_LOCAL,
    CONF_SITE_ID,
    DOMAIN,
)

from .conftest import BEAAM_IP, ENTRY_DATA, SITE_ID, make_beaam_config, mock_apis


async def _loaded_entry(hass: HomeAssistant, aioclient_mock) -> MockConfigEntry:
    mock_apis(aioclient_mock, make_beaam_config())
    entry = MockConfigEntry(domain=DOMAIN, version=2, unique_id=SITE_ID, data=ENTRY_DATA)
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    return entry


async def test_options_flow_stores_credentials_in_data(hass: HomeAssistant, aioclient_mock) -> None:
    """Zahnrad: Zugangsdaten nach data, nur Intervalle nach options."""
    entry = await _loaded_entry(hass, aioclient_mock)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_SCAN_INTERVAL_LOCAL: 30,
            CONF_SCAN_INTERVAL_CLOUD: 600,
            CONF_BEAAM_IP: BEAAM_IP,
            CONF_BEAAM_KEY: "new-key",
            CONF_CLOUD_TOKEN: ENTRY_DATA[CONF_CLOUD_TOKEN],
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_SCAN_INTERVAL_LOCAL: 30, CONF_SCAN_INTERVAL_CLOUD: 600}
    assert entry.data[CONF_BEAAM_KEY] == "new-key"
    assert entry.runtime_data.local.key == "new-key"


async def test_reauth_after_options_uses_new_credentials(hass: HomeAssistant, aioclient_mock) -> None:
    """Regression: Nach gespeicherten Optionen muss Reauth wirken."""
    entry = await _loaded_entry(hass, aioclient_mock)

    # Erst Optionen speichern (früher landeten Zugangsdaten dabei in options)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            CONF_SCAN_INTERVAL_LOCAL: 15,
            CONF_SCAN_INTERVAL_CLOUD: 300,
            CONF_BEAAM_IP: BEAAM_IP,
            CONF_BEAAM_KEY: ENTRY_DATA[CONF_BEAAM_KEY],
            CONF_CLOUD_TOKEN: ENTRY_DATA[CONF_CLOUD_TOKEN],
        },
    )
    await hass.async_block_till_done()

    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_CLOUD_TOKEN: "fresh-token",
            CONF_BEAAM_IP: BEAAM_IP,
            CONF_BEAAM_KEY: "fresh-key",
        },
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    coordinators = entry.runtime_data
    assert coordinators.local.key == "fresh-key"
    assert coordinators.cloud.token == "fresh-token"


async def test_reconfigure_shows_and_updates_data(hass: HomeAssistant, aioclient_mock) -> None:
    """Reconfigure zeigt die Werte aus data und schreibt dorthin."""
    entry = await _loaded_entry(hass, aioclient_mock)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={
            CONF_CLOUD_TOKEN: ENTRY_DATA[CONF_CLOUD_TOKEN],
            CONF_BEAAM_IP: BEAAM_IP,
            CONF_BEAAM_KEY: "reconf-key",
        },
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reconfigure_successful"
    assert entry.runtime_data.local.key == "reconf-key"


def test_secrets_use_password_fields() -> None:
    """Cloud-Token und BEAAM-Key sind in allen Formularen Passwortfelder (verdeckte Eingabe)."""
    import ast
    from pathlib import Path

    from homeassistant.helpers.selector import TextSelectorType

    from custom_components.neoom import config_flow

    assert config_flow.SECRET_SELECTOR.config["type"] == TextSelectorType.PASSWORD
    tree = ast.parse(Path(config_flow.__file__).read_text(encoding="utf-8"))
    secret_fields = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=False):
            if (
                isinstance(key, ast.Call)
                and key.args
                and isinstance(key.args[0], ast.Name)
                and key.args[0].id in ("CONF_CLOUD_TOKEN", "CONF_BEAAM_KEY")
            ):
                secret_fields += 1
                assert isinstance(value, ast.Name) and value.id == "SECRET_SELECTOR", key.args[0].id
    # Einrichtung, Reauth, Neukonfiguration und Optionen, je Token und Key
    assert secret_fields == 8


async def test_user_flow_loads_and_unloads_entry(hass: HomeAssistant, aioclient_mock) -> None:
    """Durchläuft die Ersteinrichtung über den HA-Dialog einschließlich Standortwahl."""
    mock_apis(aioclient_mock, make_beaam_config())
    aioclient_mock.get(f"{CLOUD_API_URL}/sites", json=[{"id": SITE_ID, "name": "Test"}])
    assert await async_setup_component(hass, DOMAIN, {})
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "user"
    result = await flow.async_configure(
        result["flow_id"], {key: value for key, value in ENTRY_DATA.items() if key != CONF_SITE_ID}
    )
    assert result["step_id"] == "site_selection"
    result = await flow.async_configure(result["flow_id"], {CONF_SITE_ID: SITE_ID})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.unique_id == SITE_ID
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


def _assert_no_secret_defaults(result):
    fields = [k for k in result["data_schema"].schema if k in (CONF_BEAAM_KEY, CONF_CLOUD_TOKEN)]
    assert len(fields) == 2
    for field in fields:
        assert field.default is vol.UNDEFINED
        assert not field.description or "suggested_value" not in field.description


@pytest.mark.parametrize("step", ["options", "reauth", "reconfigure"])
async def test_blank_or_omitted_credentials(hass: HomeAssistant, aioclient_mock, step) -> None:
    entry = await _loaded_entry(hass, aioclient_mock)
    manager = hass.config_entries.flow
    data = {CONF_BEAAM_IP: BEAAM_IP, CONF_BEAAM_KEY: ""}
    if step == "options":
        manager = hass.config_entries.options
        result = await manager.async_init(entry.entry_id)
        data.update({CONF_SCAN_INTERVAL_LOCAL: 30, CONF_SCAN_INTERVAL_CLOUD: 600})
    elif step == "reauth":
        result = await entry.start_reauth_flow(hass)
    else:
        result = await entry.start_reconfigure_flow(hass)
    _assert_no_secret_defaults(result)
    result = await manager.async_configure(result["flow_id"], user_input=data)
    await hass.async_block_till_done()
    assert result["type"] in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT)
    assert entry.runtime_data.local.key == ENTRY_DATA[CONF_BEAAM_KEY]
    assert entry.runtime_data.cloud.token == ENTRY_DATA[CONF_CLOUD_TOKEN]


async def test_failed_setup_does_not_echo_secrets(hass: HomeAssistant, caplog) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    _assert_no_secret_defaults(result)
    data = {k: v for k, v in ENTRY_DATA.items() if k != CONF_SITE_ID}
    with patch("custom_components.neoom.config_flow.async_get_clientsession") as session:
        session.return_value.get.side_effect = ValueError(str(data))
        result = await flow.async_configure(result["flow_id"], user_input=data)
    assert result["errors"]["base"] == "cannot_connect"
    _assert_no_secret_defaults(result)
    for key in (CONF_BEAAM_KEY, CONF_CLOUD_TOKEN):
        assert data[key] not in caplog.text


@pytest.mark.parametrize(("status", "error"), [(503, "cannot_connect"), (401, "invalid_auth"), (403, "invalid_auth")])
async def test_first_setup_requires_cloud(hass: HomeAssistant, aioclient_mock, status, error) -> None:
    """Der Offline-Start eines gespeicherten Eintrags ersetzt keine Site-Auswahl."""
    assert await async_setup_component(hass, DOMAIN, {})
    aioclient_mock.get(f"{CLOUD_API_URL}/sites", status=status)
    mock_apis(aioclient_mock, make_beaam_config())
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": "user"})
    result = await flow.async_configure(
        result["flow_id"], {key: value for key, value in ENTRY_DATA.items() if key != CONF_SITE_ID}
    )
    assert result["errors"]["base"] == error
    assert not hass.config_entries.async_entries(DOMAIN)
    _assert_no_secret_defaults(result)


async def test_options_reject_unverified_cloud_token(hass: HomeAssistant, aioclient_mock) -> None:
    entry = await _loaded_entry(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{CLOUD_API_URL}/sites/{SITE_ID}", status=503)
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    result = await options.async_configure(
        result["flow_id"],
        {
            CONF_BEAAM_IP: BEAAM_IP,
            CONF_CLOUD_TOKEN: "unverified-test-token",
            CONF_SCAN_INTERVAL_LOCAL: 30,
            CONF_SCAN_INTERVAL_CLOUD: 600,
        },
    )
    assert result["errors"]["base"] == "cannot_connect"
    assert entry.data[CONF_CLOUD_TOKEN] == ENTRY_DATA[CONF_CLOUD_TOKEN]
    _assert_no_secret_defaults(result)
