# Changelog

## 1.1.12

Nach dem Update Home Assistant neu starten. Bei installierter beta.5 oder beta.6 ein Angebot für b4 ignorieren. Für Stable die Vorabversionen deaktivieren und ausdrücklich v1.1.12 auswählen, falls das Update ausbleibt. Das betrifft besonders ältere b-Versionen.

- Bestehende Installationen können bei vorübergehendem Cloud-Ausfall lokal starten. Cloud-Werte kehren nach Wiederverbindung zurück.
- BEAAM-Ausfälle, Zugriffsfehler und langsame Geräte werden getrennt behandelt. Bis zu acht parallele Detailabfragen pro Gateway.
- Bei mehreren Gateways erfordert neoom.ingest_state vollständig geladene Einträge und eine eindeutige Thing-ID.
- Zugangsdaten werden in Formularen nicht vorbelegt. Diagnosen und Protokolle enthalten weniger private Daten.
- Der Integrationscode entspricht beta.6. Rückkehr zur vorherigen stabilen Version über v1.1.11.

## 1.1.12-beta.6

- Nach dem Update Home Assistant neu starten. Bei abgewiesenem Cloud- oder Gateway-Zugriff die Berechtigungen prüfen und bei Aufforderung neu anmelden. Einzelne gesperrte Geräte blockieren erreichbare Zähler nicht.
- Pro Gateway laufen höchstens acht Detailabfragen gleichzeitig. Nach 14 Sekunden bleiben abgeschlossene Messwerte verfügbar. Bei sehr vielen langsamen Geräten können später eingereihte Abfragen ausfallen. Schreibbefehle werden nicht automatisch wiederholt.

## 1.1.12-beta.5

- Von b4 oder älteren b-Betas einmalig im Marketplace explizit auf `v1.1.12-beta.5` wechseln und Home Assistant neu starten. Für die Rückkehr `v1.1.12b4` manuell wählen und erneut starten.
- Der Marketplace kann aufeinanderfolgende SemVer-Betas numerisch vergleichen. Stable bleibt ohne Suffix. Gegenüber b4 ändert sich keine Integrationsfunktion.

## 1.1.11

### Geändert
- **Zugangsdaten werden verdeckt eingegeben.** Cloud-Token und BEAAM-API-Key sind in Einrichtung, Reauth, Neukonfiguration und Optionen Passwortfelder (Rückmeldung aus der Prüfung für HACS Default).

### Neu
- **External Plant Controls (Direkt- und Flexibilitätsvermarktung), nur lesend.** Meldet das BEAAM Gateway in seiner Gerätestruktur External Plant Controls (`DIRECT_MARKETING`, `FLEXIBILITY_MARKETING`), erscheint jede als eigenes Gerät („neoom Direct Marketing“ bzw. „neoom Flexibility Marketing“) mit ihren Datenpunkten, z. B. `ACTIVE_POWER`, `TARGET_POWER_SETPOINT`, `STATE_OF_CHARGE`, `POWER_CONTROL_MODE` als Sensoren und `CONNECTION_TRADER`, `SYSTEM_RUNNING`, `SYSTEM_FAILURE` als Binärsensoren (Verbindungen als Konnektivität, `SYSTEM_FAILURE` als Problem). Die Zustände kommen aus `GET /api/v1/externalPlantControls/{epcId}/states` mit `livenessUpdate=false`, damit sich Home Assistant nicht als aktiver Händler meldet. Steuerbefehle (`…/commands`) bietet die Integration bewusst nicht an, sie würden in die Regelung des Händlers eingreifen. Ohne External Plant Controls (der Normalfall) ändert sich nichts und es gibt keine zusätzlichen Abfragen.
- **Cloud-Sensor „Grid Feed-in Prioritization Notice“** (`grid_feed_in_prioritization_notice` aus `energy-flow/latest`): der Hinweis zur Einspeise-Priorisierung, wie ihn die neoom App anzeigt. Ist er leer, zeigt der Sensor `none`. Längere Texte werden im Zustand auf 255 Zeichen gekürzt, der vollständige Text steht im Attribut `text`. Der Sensor entsteht nur, wenn die Cloud das Feld für die Site liefert.
- **Bisher nicht abgebildete Werte werden deaktiviert angelegt.** Sie lassen sich bei Bedarf unter *Einstellungen → Entitäten* aktivieren:
  - Cloud: alle Felder aus `/sites/{id}` und `energy-flow/latest`, für die es keinen eigenen Sensor gibt, z. B. `power_grid`, `power_production`, `state_of_charge`, `self_sufficiency`, `fraction_*` (in Prozent) und `has_*`. Ausgenommen sind Kennungen, Name, Adresse und Koordinaten der Site sowie die Gesamtzahlen der Geräte (bereits Attribut `total` der Online-Zähler).
  - BEAAM-Energiefluss: Ja/Nein-Werte wie `PRODUCERS_ONLINE`, `STORAGES_ONLINE`, `GRID_METERS_ONLINE`, `CHARGING_POINTS_ONLINE`, `HEATING_ONLINE` als Binärsensoren am Gateway (Verbindungsstatus), andere Datentypen (z. B. Listen) als Sensor mit dem unveränderten Wert.
  - Datenpunkte von Geräten mit einem Datentyp, den die Integration nicht kennt, als Sensor mit dem unveränderten Wert (Attribute `data_type` und `raw_value`).

## 1.1.10

### Behoben
- **Reauth startet auch beim Einrichten.** Lehnte das BEAAM Gateway den API Key schon beim Start ab (z. B. nach dem Rotieren des Keys und einem Neustart), wurde der Fehler als „nicht erreichbar“ behandelt: Home Assistant versuchte die Einrichtung endlos erneut, und der Dialog zum Eingeben eines neuen Keys erschien nie. Jetzt startet in diesem Fall der Reauth-Dialog. Ist das Gateway tatsächlich nicht erreichbar, wiederholt Home Assistant die Einrichtung wie bisher.

## 1.1.9

### Behoben
- Das Icon der Integration (`brand/icon.png`) ist 256×256 statt 48×48 Pixel groß, wie hassfest es verlangt. Die Kopien im Repository-Root und in `custom_components/neoom/` wurden ebenfalls ersetzt.

## 1.1.8

### Behoben
- **Geräteklassen richten sich nur noch nach der Einheit.** Bisher bekam jeder Datenpunkt mit `TEMPERATURE`, `TIME` oder `DURATION` im Schlüssel die Klasse Temperatur bzw. Dauer, auch ohne passende Einheit, z. B. `MAX_CELL_TEMPERATURE_NUMBER` (Nummer einer Zelle) oder `CHARGING_PROCESS_START_TIME` (Zeitpunkt). Das führte zu Warnungen im Log. Text-Datenpunkte haben grundsätzlich keine Einheit, Geräte- oder Statusklasse mehr.
- **`neoom.ingest_state` sendet Werte im Typ des Datenpunkts.** Zahlen gingen bisher als Text an das Gateway (`"250.5"` statt `250.5`). Jetzt wird anhand der Gerätestruktur als Zahl, Wahrheitswert oder Text gesendet; passt der Wert nicht zum Datenpunkt, wird der Aufruf abgelehnt.
- **Lesbare Fehlermeldung, wenn das Gateway einen Wert ablehnt.** Bisher kam die Ablehnung einer Einstellung, eines Befehls oder eines State-Ingests als roher HTTP-Fehler in Home Assistant an (in der Oberfläche „Unbekannter Fehler“). Jetzt nennt die Meldung Schlüssel, Wert und den Status des Gateways. `neoom.ingest_state` meldet außerdem ein unbekanntes Gerät an den Aufrufer, statt es nur ins Log zu schreiben.
- **Phasenumschaltung des Ladepunkts (`PHASE_SWITCHING_MODE`):** Die Optionen sind „Auto“ (`AUTOMATIC`), „1-phasig“ (`ONE_PHASE`) und „3-phasig“ (`THREE_PHASE`); alle drei sind am Gateway bestätigt. Die bisherigen Optionen „1 Phase erzwingen“ und „3 Phasen erzwingen“ lehnte das Gateway ab, und der gemeldete Wert `THREE_PHASE` wurde als „unbekannt“ angezeigt.
- Auswahl-Entitäten zeigen Werte an, die das Gateway meldet, die aber nicht in der Optionsliste stehen, statt „unbekannt“.
- Die Priorität (`PRIORITY`) ist „nicht verfügbar“, solange das Gateway dafür keinen Wert liefert. Das ist im Betriebsmodus „intelligent“ (`GRIID_CONTROLLED`) der Fall; die Entität zeigte dort „unbekannt“ und blieb bedienbar, obwohl die Priorität in diesem Modus nicht gilt.
- Wärmemengen der Wärmepumpe (`THERMAL_ENERGY`, `HEATING_ENERGY`, `COOLING_ENERGY`) haben die Statusklasse `total` statt `total_increasing`. Die Werte schwanken leicht, was Home Assistant als Zähler-Reset wertete und im Log bemängelte („state is not strictly increasing“).
- Generic Devices werden zusätzlich am Feld `genericDataIngest` der Gerätestruktur erkannt, nicht nur an „generic“ im Typ.

### Neu
- **Cloud-Sensoren:** maximale Netzanschlussleistung (`max_network_utilization`, W) und, sofern die Cloud sie für die Site liefert, CO₂-Faktor (`co2_factor`, kg/kWh) sowie als Diagnose-Sensoren maximale Einspeiseleistung, maximale Erzeuger- und Speicherleistung und gesamte Speicherkapazität. Dazu je Gerätegruppe (Erzeuger, Verbraucher, Speicher, Heizungen, Ladepunkte, Netze) ein Diagnose-Sensor, wie viele Geräte die Cloud gerade erreicht (Gesamtzahl im Attribut `total`); diese sind standardmäßig deaktiviert.
- Strompreis und Einspeisetarif haben eine Statusklasse und erhalten damit Langzeitstatistiken.
- **Einheiten:** Blindleistung (`VAr`), Scheinleistung (`VA`) und Druck (`Pa`) bekommen die passende Geräteklasse. Die Einheit der Blindleistung heißt in Home Assistant `var` statt `VAr`; für bestehende Sensoren fragt Home Assistant unter *Entwicklerwerkzeuge → Statistik* ggf. einmalig nach, ob die Einheit der Statistik angepasst werden soll.
- **Nur lesende Einstellungen als Diagnose-Sensor:** Einstellungen, für die es keine passende Eingabe gibt, erscheinen als Sensor, darunter `GRID_FEED_IN_PRIORITIZATION_TIMES` und das am Ladepunkt ausgewählte Fahrzeug („Selected EV“, `EV_SELECTED`, Kennung des Fahrzeugs). Das Schreiben der Fahrzeugwahl lehnt das Gateway (API 2.15.0) mit „400 Bad Request“ ab, eine Liste der Fahrzeuge liefert die API nicht. Andere unbekannte Einstellungen dieser Art sind standardmäßig deaktiviert.

### Geändert
- **Weniger Abfragen am Gateway:** Einstellungen werden nur noch alle 60 Sekunden abgefragt statt bei jedem Zyklus (Standard 15 s). Änderungen aus Home Assistant werden weiterhin sofort abgeglichen; Änderungen aus der neoom App erscheinen nach spätestens einer Minute. Geräte ohne Einstellungen (HTTP 404) werden erst beim nächsten Laden der Gerätestruktur (alle 5 Minuten) wieder gefragt.

## 1.1.7

### Behoben
- Diagnosedaten: In den Cloud-Daten standen noch die Koordinaten der Site (`lat`/`lng`), die Site-ID (Feld `id`) und die `organisation_id` im Klartext. Sie werden jetzt ebenfalls unkenntlich gemacht.

### Doku
- README: Die Priorität (`PRIORITY`) legt die Reihenfolge der Geräte im Solar-Modus fest. Im Modus Intelligent liefert das Gateway keinen Wert, die Entität zeigt dann „unbekannt“ (am echten Gateway bestätigt).

## 1.1.6

### Behoben
- Der Dienst `neoom.ingest_state` schlug auf Home Assistant vor 2025.1 fehl (seit 1.1.5 wurde eine Funktion genutzt, die es dort noch nicht gibt). Die Integration unterstützt laut `hacs.json` weiterhin Home Assistant ab 2024.12.

### Doku
- README: Der SG-Ready-Modus der Wärmepumpe wird in der Regel vom BEAAM Gateway selbst je nach verfügbarer Energie gesetzt. Umstellbar ist er in Home Assistant nur, wenn das Gateway den Datenpunkt als steuerbar meldet; sonst wird er nur angezeigt.

## 1.1.5

### Neu
- **Binärsensoren für Ja/Nein-Datenpunkte** (Datentyp `BOOLEAN`): z. B. die Verbindung jedes Geräts zum Gateway (`CONNECTION`, Geräteklasse *Konnektivität*, unter „Diagnose“) und ob der Notstrombetrieb der Batterie aktiv ist (`EPS_MODE_ACTIVE`). Bisher wurden diese Datenpunkte ignoriert.
- **Array-Datenpunkte** werden unterstützt: Zahlen-Listen wie Spannung und Strom pro PV-String (`VOLTAGES`, `CURRENTS`) oder `INPUTS_POWER` ergeben einen Sensor pro Eintrag („Voltages 1“, „Voltages 2“, …), Ja/Nein-Listen (`CONNECTIONS`) einen Binärsensor pro Eintrag. Text-Listen wie `ERROR_CODES` oder `OPERATING_MODES` erscheinen als ein Sensor mit allen Einträgen (leer: `none`), die vollständige Liste steht im Attribut `values`.
- **Diagnosedaten**: Unter *Einstellungen → Geräte & Dienste → neoom AI → ⋮ → Diagnosedaten herunterladen* gibt es jetzt eine Datei mit Gerätestruktur, aktuellen Werten und Einstellungen für Fehlerberichte. Token, API-Key, IP-Adresse, Site-ID, Name und Adresse der Site sowie Seriennummern und RFID-Karten sind darin unkenntlich gemacht.

### Geändert
- Anteile im Energiefluss (`FRACTION_*`, z. B. „Fraction PV To Consumption“) werden in Prozent (0–100 %) statt als Wert zwischen 0 und 1 angezeigt.
- Die Energiefluss-Werte `POWER_CONSUMPTION`, `ENERGY_CONSUMED` und `POWER_GRID_REMAINING` liefert das Gateway nur mit eigenem Verbrauchszähler. Sie werden bei neuen Installationen deaktiviert angelegt. Bestehende Entitäten bleiben unverändert und lassen sich bei Bedarf in den Entitäts-Einstellungen deaktivieren.
- Das Cloud-Gerät heißt jetzt „neoom AI Cloud (<Site>)“ statt für jede Site gleich „neoom AI Cloud Site“.
- Wertebereiche der Einstellungen: Priorität 0–100, Leistungs-Schwellwerte und Einspeise-Priorisierung 0–50.000 W, Anlauf- und Sperrzeit 0–86.400 s (bisher jeweils bis 1.000.000).
- Die Gerätestruktur des Gateways wird alle 5 Minuten statt stündlich geprüft; neue Geräte erscheinen dadurch schneller. Meldet das Gateway denselben `versionTimestamp`, bleibt die bisherige Struktur unverändert in Gebrauch.

### Intern
- Die Coordinators liegen in `entry.runtime_data` statt in `hass.data[DOMAIN]`; die leere `close()`-Methode des Cloud-Coordinators entfällt.

## 1.1.4

### Geändert
- **SG-Ready bei Wärmepumpen ohne eigenen Datenpunkt ist nur noch lesend.** Meldet das Gateway bei einer Wärmepumpe keinen SG-Ready-Datenpunkt, ergänzt die Integration ihn weiterhin, damit der Modus als Sensor angezeigt wird. Die Auswahl zum Umstellen entfällt jedoch: Das Gateway kennt diesen Datenpunkt nicht, Befehle dafür wurden nicht zuverlässig umgesetzt. Gesteuert wird nur, was das Gateway selbst als steuerbar meldet. Bestehende Auswahl-Entitäten dieses virtuellen Datenpunkts werden automatisch entfernt. Wärmepumpen, deren Gateway SG-Ready als steuerbar meldet, sind nicht betroffen.

### Behoben
- Einstellungen (Number, Select, Switch, Time) werden nicht mehr als fehlgeschlagen gemeldet, wenn das Gateway sie angenommen hat, der anschließende Abgleich aber länger dauert. Der Abgleich läuft jetzt 1,5 s später im Hintergrund, statt innerhalb des 10-s-Timeouts des Sendens. Die Bedienung in der Oberfläche blockiert dadurch nicht mehr. Mehrere Änderungen kurz hintereinander lösen nur einen Abgleich aus.
- Auch nach Befehlen und `neoom.ingest_state` zählt der Abgleich nicht mehr zum Timeout des Sendens.

### Verbessert
- Der Antworttext des Gateways nach einer Einstellungsänderung steht nur noch im Debug-Log statt bei jeder Änderung im normalen Log.
- Hinweis in README und Einrichtungsdialog: Die lokale BEAAM-API ist unverschlüsseltes HTTP (das BEAAM bietet kein HTTPS an); die Integration nur im vertrauenswürdigen lokalen Netz verwenden und den BEAAM-Port nicht ins Internet freigeben.
- **Einstellungen werden über eine feste Tabelle zugeordnet.** Bekannte Einstellungen bekommen passende Einheiten: Schwellwerte der Wärmepumpe (`POWER_THRESHOLD_*`) in W, Sperr- und Anlaufzeit (`LOCK_TIME`, `RAMP_UP_TIME`) in Sekunden. Einstellungen, die das Gateway neu meldet und die die Integration noch nicht kennt, werden weiterhin anhand ihres Werts erkannt, aber standardmäßig deaktiviert angelegt; sie lassen sich in den Entitäts-Einstellungen aktivieren. Bereits vorhandene Entitäten bleiben aktiv. Jede Einstellung erzeugt nur noch eine Entität (bisher konnte z. B. ein Schlüssel mit „POWER“ und dem Wert `true` gleichzeitig Schalter und Zahl werden).
- Neu in der Tabelle laut offizieller BEAAM-API-Doku: Einspeise-Priorisierung (`GRID_FEED_IN_PRIORITIZATION_ENABLED` als Schalter, `GRID_FEED_IN_PRIORITIZATION_POWER` in W). Einstellungen, deren Wert das Gateway als echten Boolean statt als Text `"true"`/`"false"` liefert, werden jetzt ebenfalls als Schalter erkannt.
- States und Einstellungen aller Geräte werden in einer gemeinsamen Runde parallel vom Gateway abgefragt statt in zwei Runden nacheinander. Ein Abfragezyklus dauert dadurch etwa halb so lang.
- Ist ein einzelnes Gerät (z. B. die Batterie) über das Gateway nicht abrufbar, erscheint jetzt einmalig eine Warnung mit Gerätename und Ursache im Log; sobald es wieder antwortet, eine Info. Bisher standen solche Fehler nur im Debug-Log, und Antworten mit HTTP-Fehlercode wurden gar nicht protokolliert. Weitere Fehler desselben Geräts landen weiterhin nur im Debug-Log. Geräte ohne Einstellungen (HTTP 404 auf `/settings`) gelten nicht als Fehler.

### Intern
- Neuer CI-Workflow „Lint & Test“: `ruff check` und `pytest` laufen bei jedem Push und Pull Request (Tests mit einer älteren und der aktuellen Home Assistant Version). Ruff-Konfiguration in `pyproject.toml`; der bestehende Code wurde entsprechend bereinigt (u. a. moderne Typschreibweise `dict`/`X | None`, keine Leerzeichen am Zeilenende), ohne Verhaltensänderung.

## 1.1.3

### Behoben
- Vorbereitung auf Home Assistant 2027.8: Geräte verweisen auf das BEAAM Gateway jetzt über `via_device_id` statt über den veralteten Parameter `via_device`. Die Warnung „calls `device_registry.async_get_or_create` with a deprecated `via_device` parameter“ im Log entfällt. Auf Home Assistant vor 2026.8 wird weiterhin `via_device` verwendet.
- Die Migration des Gateway-Geräts aus Version 1.0.x nutzt ab Home Assistant 2026.8 die neue Geräte-Abfrage pro Eintrag (`async_get_device_by_identifier`) statt des veralteten `async_get_device`.

## 1.1.2

### Behoben
- Vom Gateway berechnete Energie-Bilanzen (`ENERGY_CONSUMED_CALC`, `ENERGY_APPLIANCES` u. ä.) können sinken oder negativ sein. Sie werden jetzt mit `state_class: total` statt `total_increasing` angelegt, damit Home Assistant einen Rückgang nicht als Zähler-Reset wertet und die Statistiken nicht verfälscht.

## 1.1.1

### Behoben
- Ladezustands-Sensoren mit dem Schlüssel `STATE_OF_CHARGE` (z. B. „Batterie Master State Of Charge“) erhalten jetzt die Geräteklasse *Batterie* und sind im Energie-Dashboard als Ladezustand auswählbar. Bisher wurde nur `SOC` erkannt ([#1](https://github.com/MovingLlama/neoom/issues/1)).

### Neu
- Standortweite Energiefluss-Werte des BEAAM Gateways (z. B. Hausverbrauch, Netz, Speicher, PV, Gesamt-SoC) werden – sofern das Gateway sie in seiner Konfiguration meldet – als Sensoren am Gerät „BEAAM Gateway“ angelegt. Damit ist der Gesamtverbrauch wie in der neoom App („Stromverbrauch allgemein“) in Home Assistant verfügbar ([#1](https://github.com/MovingLlama/neoom/issues/1)).

## 1.1.0

### ⚠️ Breaking Changes
- **Ein BEAAM Gateway-Gerät pro Site.** Bisher teilten sich alle Sites in einer Home Assistant Instanz ein gemeinsames Gerät „BEAAM Gateway“. Jetzt erhält jede Site (= jeder Integrationseintrag) ein eigenes Gateway-Gerät mit der Kennung `beaam_<site_id>`.
  - **Nur eine Site eingerichtet:** keine Auswirkung. Gerät, Bereich und Entity-IDs bleiben erhalten; das Gerät heißt künftig „BEAAM Gateway (<Site-Name>)“, sofern nicht selbst umbenannt.
  - **Mehrere Sites eingerichtet:** Das bisher gemeinsame Gerät bleibt bei einer Site, die anderen Sites erhalten ein neues Gateway-Gerät. Bitte Bereich und ggf. Dashboards/Automationen prüfen, die sich auf das Gateway-Gerät beziehen.
- **Ingest-Entitäten nur noch für Generic Devices.** Die standardmäßig deaktivierten „(Ingest)“-Number-/Select-Entitäten werden nur noch für Geräte vom Typ *generic* angelegt. Deaktivierte Ingest-Entitäten anderer Geräte werden automatisch entfernt; selbst aktivierte bleiben erhalten. Der Dienst `neoom.ingest_state` ist unverändert.

### Behoben
- Neue Zugangsdaten aus „Erneut authentifizieren“ und „Neu konfigurieren“ wurden ignoriert, sobald einmal die Optionen (Zahnrad) gespeichert waren. Zugangsdaten werden jetzt nur noch an einer Stelle gespeichert; bestehende Einträge werden automatisch migriert.
- Neu im neoom-System angelegte Geräte erschienen erst nach einem Neuladen der Integration. Die Gerätestruktur wird jetzt stündlich neu geladen.

### Neu
- Geräte, die das BEAAM Gateway nicht mehr meldet, können in Home Assistant gelöscht werden.
- Bei der Einrichtung werden bereits eingebundene Sites nicht mehr angeboten, und dasselbe BEAAM Gateway kann nicht doppelt eingebunden werden.
- Automatisierte Tests (`pytest`, siehe `requirements_test.txt`).
