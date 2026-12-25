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

HA 2026.12.3 liegt außerhalb dieser Matrix. Das Framework 0.13.375 bindet
Core 2026.10.4 und importiert die in 2026.12.3 fehlende Logger-Funktion
`_clear_logger_overwrites`. Ein separater Smoke-Test mit Core 2026.12.3
und simulierten HTTP-Sessions deckt nur die Einrichtung ab. Die in hacs.json
angegebene Mindestversion 2024.12.0 wird von der Matrix ebenfalls nicht geprüft.
