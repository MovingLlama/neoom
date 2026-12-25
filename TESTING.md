# Lokale Tests

Für jede Linux-Umgebung ein frisches venv mit CPython 3.13 oder 3.14 verwenden.
Für native Erweiterungen wie lru-dict können C-Compiler und Python-Header nötig sein.

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements_test.txt
python -m pip check
python -m pytest --disable-socket --allow-unix-socket
```

Die Tests verwenden simulierte Antworten. Der Test
`test_user_flow_loads_and_unloads_entry` prüft HA vom Start des Benutzerflows
über die Standortauswahl bis zum Laden und Entladen des Eintrags.

| Python | HA Core | pytest-homeassistant-custom-component | habluetooth |
| --- | --- | --- | --- |
| 3.13 | 2026.2.3 | 0.13.316 | 5.8.0 |
| 3.14 | 2026.10.4 | 0.13.375 | 7.1.2 |

`constraints_test.txt` fixiert die aufgelösten Laufzeitabhängigkeiten der
Testumgebungen. Build-Werkzeuge und Systembibliotheken sind davon ausgenommen.
Bei Updates pro Python-Version in einem neuen venv das passende Testframework
installieren und habluetooth gemäß `requirements_all.txt` des zugehörigen
HA-Core-Tags wählen. Mit habluetooth 10.0.1 fehlt dem Testframework 0.13.375
bereits beim Fixture-Setup `habluetooth.util.recover_adapter`.
Die Ergebnisse von `python -m pip freeze` beider Umgebungen zusammenführen,
abweichende Pins durch Python-Versionsmarker trennen und beide Installationen
sowie die Tests erneut in leeren Umgebungen prüfen.

## Zusätzliche Pflichtläufe vor dem Release

Mit uv 0.13.9 im PATH und dem passenden CPython als `python` jeweils aus
dem Projektstamm ausführen. Das Skript legt ein frisches temporäres venv an
und führt dieselbe Suite mit gesperrten Netzwerksockets aus.

| Python | HA Core | Testframework | Befehl |
| --- | --- | --- | --- |
| 3.13 | 2024.12.0 (Minimum) | 0.13.190 | `bash scripts/test_compat.sh 2024.12.0` |
| 3.14 | 2026.12.3 | 0.13.375 | `bash scripts/test_compat.sh 2026.12.3` |

Die Dateien `constraints_<HA-Version>.txt` enthalten jeweils den vollständigen
Paketstand (uv pip freeze auf Linux). Für das Minimum bleiben habluetooth
3.6.0 und pycares 4.5.0 fixiert, um Fehler beim Fixture-Abbau zu vermeiden.

Nur für 2026.12.3 überschreibt uv zwei Pins des Testframeworks, Core
2026.10.4 und SQLAlchemy 2.0.54. Core 2026.12.3 benötigt SQLAlchemy 2.1.9.
`uv pip check` meldet deshalb zwei erwartete Konflikte mit dem Testframework.
Das pytest-Plugin `scripts.ha_2026_12` macht die verschobene Logger-Funktion
unter dem bisherigen Importpfad verfügbar. Weder die Integration noch die
HA-Installation werden dadurch geändert. Sobald ein passendes Framework
vorliegt, Overrides und Importbrücke entfernen und die Pins neu erstellen.

Bei erreichbarer Cloud ohne lokales Gateway bleibt der Eintrag im
Einrichtungs-Retry. Der Test dafür beschreibt keinen Cloud-only-Modus.
