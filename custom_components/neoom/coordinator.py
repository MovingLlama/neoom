"""Daten-Aktualisierungs-Koordinatoren (DataUpdateCoordinators) für neoom AI.

Diese Koordinatoren sind dafür verantwortlich, in regelmäßigen Abständen Daten
von den jeweiligen APIs (neoom AI Cloud und lokales BEAAM Gateway) abzurufen
und diese dann den Sensoren und anderen Entitäten in Home Assistant zur Verfügung zu stellen.
Das verhindert, dass jede Entität eigene Netzwerk-Anfragen stellt, was die Systeme überlasten würde.
"""

import asyncio
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import (
    CLOUD_API_URL,
    CONFIG_REFRESH_INTERVAL,
    CONFIG_RETRY_INTERVAL,
    DEFAULT_SCAN_INTERVAL_CLOUD,
    DEFAULT_SCAN_INTERVAL_LOCAL,
    DOMAIN,
    LOGGER,
    SETTING_REFRESH_DELAY,
    SETTINGS_REFRESH_INTERVAL,
)
from .helpers import (
    SUPPORTS_VIA_DEVICE_ID,
    external_plant_controls,
    gateway_identifier,
    virtual_sg_ready_dp_id,
)

# Reserve time for site/state (5 s) and processing within the 20 s poll.
DETAIL_BUDGET = 14
MAX_DETAIL_REQUESTS = 8


class ThingFetchError(Exception):
    """Das Gateway hat die Abfrage eines Things nicht mit HTTP 200 beantwortet."""


class DetailAccessDenied(ThingFetchError):
    """An individual endpoint can deny access even with a working gateway key."""


def _safe_error(err: BaseException) -> str:
    """ThingFetchError enthält nur den von uns erzeugten HTTP-Status."""
    return str(err) if isinstance(err, ThingFetchError) else type(err).__name__


def _describe_send_error(what: str, key: str, err: Exception) -> str:
    """Beschreibt einen Fehler beim Senden an das Gateway so, dass er in der Oberfläche lesbar ist."""
    if isinstance(err, aiohttp.ClientResponseError):
        return f"Das BEAAM Gateway hat {what} {key} abgelehnt (HTTP {err.status})."
    if isinstance(err, TimeoutError):
        return f"Das BEAAM Gateway hat auf {what} {key} nicht rechtzeitig geantwortet."
    return f"{what} {key} konnte nicht an das BEAAM Gateway gesendet werden: {type(err).__name__}"


class CloudUnavailable(UpdateFailed):
    """Vorübergehender Cloud-Ausfall, bei dem der lokale Betrieb möglich bleibt."""


class NeoomCloudCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Koordinator für den Abruf von Daten aus der neoom AI Cloud."""

    def __init__(
        self,
        hass: HomeAssistant,
        token: str,
        site_id: str,
        site_name: str = "",
        scan_interval: int = DEFAULT_SCAN_INTERVAL_CLOUD,
    ) -> None:
        """Initialisiert den Cloud-Koordinator.

        Args:
            hass: Die Home Assistant Instanz.
            token: Das Authentifizierungs-Token (Bearer Token) für die Cloud.
            site_id: Die eindeutige ID des Standorts (Site).
            site_name: Anzeigename der Site (Titel des Konfigurationseintrags).
            scan_interval: Aktualisierungsintervall in Sekunden.
        """
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN}_cloud",
            # Aktualisierungsintervall für Cloud-Daten (seltenere Änderungen wie Tarife)
            update_interval=timedelta(seconds=scan_interval),
        )
        self.token = token
        self.site_id = site_id
        self.site_name = site_name
        # ClientSession wird von Home Assistant zentral verwaltet
        self.session = async_get_clientsession(hass)

    async def _async_update_data(self) -> dict[str, Any]:
        """Ruft die neuesten Daten von der neoom AI Cloud ab.

        Wird vom DataUpdateCoordinator in den konfigurierten Intervallen (DEFAULT_SCAN_INTERVAL_CLOUD) aufgerufen.

        Returns:
            Ein Dictionary mit den gesammelten Daten (z.B. 'site' und 'flow').

        Raises:
            UpdateFailed: Wenn beim Abruf der Daten ein Netzwerkfehler aufgetreten ist.
            ConfigEntryAuthFailed: Wenn das Token ungültig ist (Status 401/403).
        """
        try:
            # Setze ein asynchrones Timeout von 10 Sekunden für alle Cloud-Anfragen,
            # um zu verhindern, dass die Update-Schleife blockiert wird, wenn die Server langsam antworten.
            async with asyncio.timeout(10):
                headers = {"Authorization": f"Bearer {self.token}"}

                # 1. Allgemeine Site-Informationen abrufen (enthält u.a. Tarife, Adressen, etc.)
                url_site = f"{CLOUD_API_URL}/sites/{self.site_id}"
                async with self.session.get(url_site, headers=headers) as resp:
                    if resp.status in (401, 403):
                        # Ein 401-Fehler deutet auf ein ungültiges Token hin.
                        # Wir werfen ConfigEntryAuthFailed, damit HA den Benutzer zur erneuten Anmeldung auffordert.
                        raise ConfigEntryAuthFailed("Zugriff auf die neoom AI Cloud wurde abgewiesen.")

                    # Bei anderen HTTP-Fehlern (4xx, 5xx) wirft raise_for_status eine Exception.
                    resp.raise_for_status()
                    site_data: dict[str, Any] = await resp.json()

                # 2. Den letzten Energiefluss abrufen (aktuelle Übersichtswerte wie Gesamtverbrauch etc.)
                url_flow = f"{CLOUD_API_URL}/sites/{self.site_id}/energy-flow/latest"
                async with self.session.get(url_flow, headers=headers) as resp:
                    if resp.status in (401, 403):
                        raise ConfigEntryAuthFailed("Zugriff auf die neoom AI Cloud wurde abgewiesen.")
                    resp.raise_for_status()
                    flow_data: dict[str, Any] = await resp.json()

            # Eine fehlerhafte Antwort darf die Erkennung optionaler Felder nicht auslösen.
            if not isinstance(site_data, dict) or not isinstance(flow_data, dict):
                raise UpdateFailed("Ungültiges Datenformat der neoom AI Cloud.")

            # Wir bündeln beide API-Antworten in einem einzigen Dictionary,
            # das dann unseren Entitäten über `coordinator.data` zur Verfügung steht.
            return {
                "site": site_data,
                "flow": flow_data
            }

        except aiohttp.ClientResponseError as err:
            if err.status in (408, 429) or 500 <= err.status < 600:
                raise CloudUnavailable(f"Cloud vorübergehend nicht verfügbar (HTTP {err.status}).") from None
            raise UpdateFailed(f"Cloud-Anfrage fehlgeschlagen (HTTP {err.status}).") from None
        except (aiohttp.ClientSSLError, aiohttp.ServerFingerprintMismatch):
            raise UpdateFailed("TLS-Prüfung der Cloud-Verbindung fehlgeschlagen.") from None
        except (TimeoutError, aiohttp.ClientConnectionError, aiohttp.ClientPayloadError) as err:
            raise CloudUnavailable(f"Cloud nicht erreichbar: {type(err).__name__}") from None
        except (aiohttp.ClientError, ValueError) as err:
            raise UpdateFailed(f"Ungültige Cloud-Antwort: {type(err).__name__}") from None


class NeoomLocalCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Koordinator für den Abruf von lokalen Live-Daten vom BEAAM Gateway."""

    def __init__(
        self,
        hass: HomeAssistant,
        ip: str,
        key: str,
        site_id: str,
        scan_interval: int = DEFAULT_SCAN_INTERVAL_LOCAL,
    ) -> None:
        """Initialisiert den lokalen Koordinator.

        Args:
            hass: Die Home Assistant Instanz.
            ip: Die IP-Adresse des lokalen BEAAM Gateways.
            site_id: Die Site, zu der dieses Gateway gehört.
            key: Der Local-API-Key für die Authentifizierung.
            scan_interval: Aktualisierungsintervall in Sekunden.
        """
        super().__init__(
            hass,
            LOGGER,
            name=f"{DOMAIN}_local",
            # Häufigeres Update-Intervall für echtzeitnahe Energiedaten.
            update_interval=timedelta(seconds=scan_interval),
        )
        self._detail_slots = asyncio.Semaphore(MAX_DETAIL_REQUESTS)
        self.ip = ip
        self.key = key
        # Geräte-Kennung des Gateways; alle Things hängen über gateway_link daran
        self.gateway_identifier = gateway_identifier(site_id)
        # Registry-ID des Gateway-Geräts, wird beim Setup in __init__.py gesetzt
        self.gateway_device_id: str | None = None
        # Things, deren letzte Abfrage fehlgeschlagen ist (für einmalige Warnung/Erholungsmeldung)
        self._unreachable_things: set[str] = set()
        # Geplanter Refresh nach einer Einstellungsänderung (zum Abbrechen beim Entladen)
        self._unsub_setting_refresh: CALLBACK_TYPE | None = None
        self.session = async_get_clientsession(hass)

        # Speichert die Konfiguration des Gateways. Die Struktur der angebundenen Geräte
        # (Wechselrichter, Speicher) ändert sich selten und wird daher nur alle
        # CONFIG_REFRESH_INTERVAL Sekunden neu geladen, nicht bei jedem Zyklus.
        self.beaam_config: dict[str, Any] | None = None
        # Zeitpunkt (time.monotonic), ab dem die Konfiguration neu geladen werden soll.
        self._config_refresh_due: float = 0.0

        # Einstellungen ändern sich selten und werden nur alle SETTINGS_REFRESH_INTERVAL Sekunden
        # abgefragt; dazwischen bleibt der letzte Stand (thing_id -> {Schlüssel: Wert}) in Gebrauch.
        self._settings: dict[str, dict[str, Any]] = {}
        self._settings_refresh_due: float = 0.0
        # Fehler der letzten Settings-Abfrage pro Thing (gelten bis zur nächsten Settings-Abfrage)
        self._settings_errors: dict[str, str] = {}
        # Things ohne Einstellungen (HTTP 404 auf /settings); werden erst nach dem nächsten
        # Laden der Gerätestruktur erneut gefragt.
        self._things_without_settings: set[str] = set()

    @property
    def gateway_link(self) -> dict[str, Any]:
        """DeviceInfo-Felder, die ein Thing mit dem BEAAM Gateway verknüpfen."""
        if SUPPORTS_VIA_DEVICE_ID and self.gateway_device_id:
            return {"via_device_id": self.gateway_device_id}
        return {"via_device": self.gateway_identifier}

    async def _ensure_config_loaded(self) -> None:
        """Stellt sicher, dass die Gerätestruktur ("Konfiguration") vom Gateway geladen und aktuell ist.

        Diese Konfiguration enthält Informationen über alle verbundenen Geräte ("Things")
        und ihre verfügbaren Datenpunkte ("DataPoints").
        Die API wird beim ersten Aufruf und danach alle CONFIG_REFRESH_INTERVAL Sekunden abgefragt,
        damit neue Geräte ohne Neustart erkannt werden. Meldet das Gateway denselben
        versionTimestamp wie bisher, bleibt die bisherige Konfiguration unverändert in Gebrauch.
        Schlägt ein erneutes Laden fehl, bleibt die bisherige Konfiguration erhalten.
        """
        now = time.monotonic()
        if self.beaam_config is not None and now < self._config_refresh_due:
            return  # Konfiguration ist geladen und noch aktuell

        try:
            new_config = await self._fetch_config()
        except ConfigEntryAuthFailed:
            raise
        except Exception as err:
            if self.beaam_config is None:
                # Ohne Konfiguration können keine Entitäten angelegt werden.
                raise UpdateFailed(f"Konnte BEAAM Konfiguration nicht laden: {type(err).__name__}") from None
            LOGGER.warning(
                "Neuladen der BEAAM Konfiguration fehlgeschlagen (%s). Verwende bisherige Konfiguration.",
                type(err).__name__,
            )
            self._config_refresh_due = now + CONFIG_RETRY_INTERVAL
            return

        self._config_refresh_due = now + CONFIG_REFRESH_INTERVAL
        self._things_without_settings.clear()
        old_version = (self.beaam_config or {}).get("versionTimestamp")
        new_version = (new_config or {}).get("versionTimestamp")
        if old_version is not None and old_version == new_version:
            LOGGER.debug("BEAAM Konfiguration unverändert.")
            return
        if self.beaam_config is not None:
            LOGGER.info("BEAAM Konfiguration hat sich geändert.")
        self.beaam_config = new_config

    async def _fetch_config(self) -> dict[str, Any]:
        """Lädt die Gerätestruktur vom Gateway und ergänzt virtuelle Datenpunkte."""
        url = f"http://{self.ip}/api/v1/site/configuration"
        headers = {"Authorization": f"Bearer {self.key}"}

        # Längeres Timeout für den Konfigurationsabruf
        async with asyncio.timeout(10):
            async with self.session.get(url, headers=headers) as resp:
                if resp.status in (401, 403):
                    raise ConfigEntryAuthFailed("Lokaler BEAAM API Key ist ungültig oder abgewiesen.")

                resp.raise_for_status()
                config = await resp.json()

        # Meldet das Gateway bei einer Wärmepumpe keinen SG-Ready-Datenpunkt, wird ein virtueller
        # Datenpunkt ergänzt, damit der Modus angezeigt wird (der Wert kommt über den Schlüssel aus
        # den States). Er ist nicht steuerbar: Gesteuert wird nur, was das Gateway selbst als
        # steuerbar meldet.
        if config and "things" in config:
            for thing_id, thing_data in config["things"].items():
                if thing_data and thing_data.get("type") == "HEAT_PUMP":
                    datapoints = thing_data.setdefault("dataPoints", {})
                    sg_ready_exists = any(dp.get("key") == "OPERATING_MODE_SG_READY" for dp in datapoints.values())
                    if not sg_ready_exists:
                        datapoints[virtual_sg_ready_dp_id(thing_id)] = {
                            "key": "OPERATING_MODE_SG_READY",
                            "dataType": "STRING",
                            "unitOfMeasure": "None",
                            "controllable": False,
                            "virtual": True,
                        }
                        LOGGER.debug("Virtueller SG-Ready-Datenpunkt (nur lesend) für Wärmepumpe %s ergänzt", thing_id)

        LOGGER.debug("BEAAM Konfiguration (Gerätestruktur) erfolgreich geladen.")
        return config

    async def _fetch_thing_endpoint(self, thing_id: str, endpoint: str, headers: dict[str, str]) -> dict[str, Any]:
        """Ruft einen Endpunkt ('states' oder 'settings') eines einzelnen Geräts ('Thing') ab.

        Fehler werden geworfen und nach der Abfragerunde in _async_track_thing_errors ausgewertet.
        """
        url = f"http://{self.ip}/api/v1/things/{thing_id}/{endpoint}"
        async with asyncio.timeout(5):
            async with self.session.get(url, headers=headers) as resp:
                if endpoint == "settings" and resp.status == 404:
                    # Things ohne Einstellungen sind kein Fehler
                    self._things_without_settings.add(thing_id)
                    return {"settings": []}
                if resp.status in (401, 403):
                    raise DetailAccessDenied(f"HTTP {resp.status}")
                if resp.status != 200:
                    raise ThingFetchError(f"HTTP {resp.status}")
                return await resp.json()

    async def _fetch_thing_state(self, thing_id: str, headers: dict[str, str]) -> dict[str, Any]:
        """Hilfsfunktion: Ruft den detaillierten Status eines einzelnen Geräts ('Thing') auf dem BEAAM ab."""
        return await self._fetch_thing_endpoint(thing_id, "states", headers)

    async def _fetch_thing_settings(self, thing_id: str, headers: dict[str, str]) -> dict[str, Any]:
        """Hilfsfunktion: Ruft die Einstellungen eines einzelnen Geräts ('Thing') auf dem BEAAM ab."""
        return await self._fetch_thing_endpoint(thing_id, "settings", headers)

    async def _fetch_epc_state(self, epc_id: str, headers: dict[str, str]) -> dict[str, Any]:
        """Ruft die Zustände einer External Plant Control (Direkt-/Flexibilitätsvermarktung) ab.

        livenessUpdate=false: Home Assistant liest nur mit und meldet sich dem Gateway nicht als
        aktiver Händler. Fehler werden wie bei den Things nach der Abfragerunde ausgewertet.
        """
        url = f"http://{self.ip}/api/v1/externalPlantControls/{epc_id}/states"
        async with asyncio.timeout(5):
            async with self.session.get(url, headers=headers, params={"livenessUpdate": "false"}) as resp:
                if resp.status in (401, 403):
                    raise DetailAccessDenied(f"HTTP {resp.status}")
                if resp.status != 200:
                    raise ThingFetchError(f"HTTP {resp.status}")
                return await resp.json()

    @callback
    def _async_track_thing_errors(self, errors: dict[str, list[str]], thing_ids: list[str]) -> None:
        """Meldet Fehler einzelner Things einmalig als Warnung und die Erholung als Info.

        Solange ein Thing nicht erreichbar ist, landen weitere Fehler nur im Debug-Log.
        """
        for thing_id in thing_ids:
            thing_errors = errors.get(thing_id)
            if thing_errors and thing_id not in self._unreachable_things:
                self._unreachable_things.add(thing_id)
                LOGGER.warning(
                    "Gerät '%s' ist über das BEAAM Gateway nicht abrufbar: %s. "
                    "Weitere Fehler werden nur im Debug-Log protokolliert.",
                    thing_id, "; ".join(thing_errors),
                )
            elif thing_errors:
                LOGGER.debug("Gerät '%s' weiterhin nicht abrufbar: %s", thing_id, "; ".join(thing_errors))
            elif thing_id in self._unreachable_things:
                self._unreachable_things.discard(thing_id)
                LOGGER.info("Gerät '%s' ist wieder erreichbar.", thing_id)

        # Things, die das Gateway nicht mehr meldet, nicht weiter verfolgen
        self._unreachable_things.intersection_update(thing_ids)

    async def _async_update_data(self) -> dict[str, Any]:
        """Ruft die Echtzeit-Statusdaten vom BEAAM Gateway ab."""
        await self._ensure_config_loaded()

        headers = {"Authorization": f"Bearer {self.key}"}
        state_map: dict[str, Any] = {}
        fetch_settings = time.monotonic() >= self._settings_refresh_due

        try:
            async with asyncio.timeout(20):
                # Auch leere Zustandslisten sind gültig. Konfiguration und Einstellungen
                # allein sagen dagegen nichts über die Verfügbarkeit der Messdaten aus.
                state_request_ok = False
                access_denied = False
                # 1. Globalen Site-Status abrufen
                url_site = f"http://{self.ip}/api/v1/site/state"
                try:
                    async with asyncio.timeout(5), self.session.get(url_site, headers=headers) as resp:
                        if resp.status == 401:
                            raise ConfigEntryAuthFailed("Lokaler BEAAM API Key ist ungültig.")
                        access_denied = resp.status == 403
                        resp.raise_for_status()
                        site_data: dict[str, Any] = await resp.json()

                        state_request_ok = isinstance(site_data, dict)
                        if state_request_ok and "energyFlow" in site_data:
                            energy_flow = site_data.get("energyFlow")
                            if isinstance(energy_flow, dict) and "states" in energy_flow:
                                states_list = energy_flow.get("states")
                                if isinstance(states_list, list):
                                    for item in states_list:
                                        if isinstance(item, dict):
                                            dp_id = item.get("dataPointId")
                                            key = item.get("key")
                                            if dp_id is not None:
                                                state_map[str(dp_id)] = item
                                            if key is not None:
                                                state_map[f"energyFlow_{key}"] = item
                except ConfigEntryAuthFailed:
                    raise
                except Exception as err:
                    LOGGER.warning("Fehler beim Abrufen des globalen Site-Status (site/state): %s. Versuche dennoch, den Status der einzelnen Geräte abzurufen.", type(err).__name__)

                # 2. Detail-Status und Einstellungen für einzelne Geräte ("Things") abrufen
                if self.beaam_config and "things" in self.beaam_config and isinstance(self.beaam_config["things"], dict):
                    thing_ids = list(self.beaam_config["things"].keys())
                    epc_ids = list(external_plant_controls(self.beaam_config))

                    if thing_ids or epc_ids:
                        # Einstellungen nur, wenn sie fällig sind, und nur bei Things, die welche haben
                        settings_ids = (
                            [tid for tid in thing_ids if tid not in self._things_without_settings]
                            if fetch_settings
                            else []
                        )
                        # Bound the wait for a slot as well as the request. Each HTTP
                        # timeout starts after admission. Keep completed siblings on timeout.
                        deadline = asyncio.get_running_loop().time() + DETAIL_BUDGET

                        async def bounded(fetch, device_id):
                            async with asyncio.timeout_at(deadline), self._detail_slots:
                                return await fetch(device_id, headers)

                        results = await asyncio.gather(
                            *(bounded(self._fetch_thing_state, tid) for tid in thing_ids),
                            *(bounded(self._fetch_epc_state, eid) for eid in epc_ids),
                            *(bounded(self._fetch_thing_settings, tid) for tid in settings_ids),
                            return_exceptions=True,
                        )
                        state_count = len(thing_ids) + len(epc_ids)
                        results_states = results[: len(thing_ids)]
                        results_epcs = results[len(thing_ids) : state_count]
                        results_settings = results[state_count:]
                        # A scoped denial (especially settings) must not disable healthy devices.
                        if state_count and all(isinstance(r, DetailAccessDenied) for r in results[:state_count]):
                            access_denied = True

                        if fetch_settings:
                            self._settings_errors = {
                                thing_id: _safe_error(res)
                                for thing_id, res in zip(settings_ids, results_settings, strict=False)
                                if isinstance(res, BaseException)
                            }

                        errors: dict[str, list[str]] = {}
                        for thing_id, res in zip(thing_ids, results_states, strict=False):
                            if isinstance(res, BaseException):
                                errors.setdefault(thing_id, []).append(f"states: {_safe_error(res)}")
                        for thing_id, reason in self._settings_errors.items():
                            errors.setdefault(thing_id, []).append(f"settings: {reason}")
                        for epc_id, res in zip(epc_ids, results_epcs, strict=False):
                            if isinstance(res, BaseException):
                                errors.setdefault(epc_id, []).append(f"states: {_safe_error(res)}")
                        self._async_track_thing_errors(errors, thing_ids + epc_ids)

                        # Zustände der External Plant Controls liegen wie die der Things unter der
                        # Datenpunkt-ID und unter "<epc_id>_<Schlüssel>".
                        for thing_id, res in zip(
                            thing_ids + epc_ids, list(results_states) + list(results_epcs), strict=False
                        ):
                            if isinstance(res, dict) and "states" in res:
                                states_list = res.get("states")
                                if isinstance(states_list, list):
                                    state_request_ok = True
                                    for item in states_list:
                                        if isinstance(item, dict):
                                            dp_id = item.get("dataPointId")
                                            key = item.get("key")
                                            if dp_id is not None:
                                                state_map[str(dp_id)] = item
                                            if key is not None:
                                                state_map[f"{thing_id}_{key}"] = item

                        if fetch_settings and state_request_ok:
                            settings_map: dict[str, dict[str, Any]] = {
                                thing_id: {} for thing_id in thing_ids if thing_id in self._things_without_settings
                            }
                            for thing_id, res in zip(settings_ids, results_settings, strict=False):
                                if isinstance(res, dict) and "settings" in res:
                                    settings_list = res.get("settings")
                                    if isinstance(settings_list, list):
                                        settings_map[thing_id] = {
                                            s["key"]: s["value"]
                                            for s in settings_list
                                            if isinstance(s, dict) and s.get("key") is not None and "value" in s
                                        }
                            self._settings = settings_map
                            self._settings_refresh_due = time.monotonic() + SETTINGS_REFRESH_INTERVAL

                if not state_request_ok:
                    if access_denied:
                        raise ConfigEntryAuthFailed("BEAAM hat den Zugriff auf die Zustandsdaten abgewiesen.")
                    raise UpdateFailed("Kein Zustandsabruf am BEAAM Gateway erfolgreich.")

                return {
                    "config": self.beaam_config,
                    "states": state_map,
                    "settings": self._settings,
                }

        except ConfigEntryAuthFailed:
            raise
        except aiohttp.ClientError as err:
            raise UpdateFailed(f"Kommunikationsfehler (Netzwerk/HTTP) mit BEAAM Gateway: {type(err).__name__}") from None
        except TimeoutError:
            raise UpdateFailed("Timeout beim Erfassen lokaler Daten via BEAAM.") from None


    async def async_send_command(self, thing_id: str, key: str, value: Any) -> None:
        """Sendet einen Steuerungsbefehl an die BEAAM API."""
        url = f"http://{self.ip}/api/v1/things/{thing_id}/commands"
        headers = {
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json"
        }

        payload = [
            {
                "key": key,
                "value": value
            }
        ]

        try:
            async with asyncio.timeout(10):
                async with self.session.post(url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(_describe_send_error("Befehl", key, err)) from None

        # Außerhalb des Timeouts: Ein langsamer Refresh macht den gesendeten Befehl nicht ungültig
        await self.async_request_refresh()

    async def async_ingest_state(self, thing_id: str, key: str, value: Any) -> None:
        """Sendet (ingests) einen Sensorwert an ein generisches Gerät im BEAAM Gateway."""
        url = f"http://{self.ip}/api/v1/things/{thing_id}/states"
        headers = {
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json"
        }

        payload = [
            {
                "key": key,
                "value": value
            }
        ]

        try:
            async with asyncio.timeout(10):
                async with self.session.post(url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(_describe_send_error("State-Ingest", key, err)) from None

        # Außerhalb des Timeouts: Ein langsamer Refresh macht den gesendeten Wert nicht ungültig
        await self.async_request_refresh()

    async def async_send_setting(self, thing_id: str, key: str, value: Any) -> None:
        """Sendet eine Einstellungsänderung an die BEAAM API."""
        url = f"http://{self.ip}/api/v1/things/{thing_id}/settings"
        headers = {
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json"
        }

        api_value = value
        if isinstance(value, bool):
            api_value = "true" if value else "false"
        elif isinstance(value, (int, float)):
            api_value = str(int(value)) if value == int(value) else str(value)
        elif isinstance(value, str):
            if value.lower() == "true":
                api_value = "true"
            elif value.lower() == "false":
                api_value = "false"
            else:
                api_value = value
        else:
            api_value = str(value)

        payload = [
            {
                "key": key,
                "value": api_value
            }
        ]

        try:
            async with asyncio.timeout(10):
                async with self.session.put(url, headers=headers, json=payload) as resp:
                    resp.raise_for_status()

                    if self.data:
                        if "settings" not in self.data:
                            self.data["settings"] = {}
                        if thing_id not in self.data["settings"]:
                            self.data["settings"][thing_id] = {}
                        self.data["settings"][thing_id][key] = api_value
        except (aiohttp.ClientError, TimeoutError) as err:
            raise HomeAssistantError(_describe_send_error("Einstellung", key, err)) from None

        # Die Einstellung gilt als gesetzt, sobald das Gateway sie angenommen hat. Der neue Wert
        # wird sofort angezeigt und kurz darauf im Hintergrund vom Gateway bestätigt.
        self.async_update_listeners()
        self._async_schedule_setting_refresh()

    @callback
    def _async_schedule_setting_refresh(self) -> None:
        """Plant einen Refresh SETTING_REFRESH_DELAY Sekunden nach einer Einstellungsänderung.

        Mehrere Änderungen kurz hintereinander lösen nur einen Refresh aus.
        """
        if self._unsub_setting_refresh is not None:
            self._unsub_setting_refresh()

        async def _async_refresh(_now: Any) -> None:
            self._unsub_setting_refresh = None
            # Einstellungen beim nächsten Abruf in jedem Fall neu laden
            self._settings_refresh_due = 0.0
            await self.async_request_refresh()

        self._unsub_setting_refresh = async_call_later(self.hass, SETTING_REFRESH_DELAY, _async_refresh)

    async def close(self) -> None:
        """Bricht einen noch geplanten Refresh ab (die Session wird von Home Assistant verwaltet)."""
        if self._unsub_setting_refresh is not None:
            self._unsub_setting_refresh()
            self._unsub_setting_refresh = None


@dataclass
class NeoomData:
    """Laufzeitdaten eines Konfigurationseintrags (entry.runtime_data)."""

    cloud: NeoomCloudCoordinator
    local: NeoomLocalCoordinator


type NeoomConfigEntry = ConfigEntry[NeoomData]
