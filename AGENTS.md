# neoom AI · Hinweise für Codex

Vor jeder Änderung die betroffenen Punkte unten prüfen. Vor jedem Release die
gesamte Liste durchgehen, die verlinkten Regeln erneut abgleichen und Änderungen
hier nachtragen. Im Ergebnis geprüfte Punkte und offene Grenzen nennen.

Stand der Quellenprüfung 25.12.2026. Der [Marketplace](https://contributors.home-assistant.io/marketplace/)
ist seit HA 2026.11 integriert und verwendet den bisherigen HACS-Katalog.
[MovingLlama/neoom steht in der Liste integration](https://github.com/hacs/default/blob/3e4c4befbd89cecebc5423df95922f0deafc9871/integration#L4220).
Bei Bedarf die [aktuelle Liste](https://github.com/hacs/default/blob/master/integration)
prüfen. Es gelten die Regeln für **Custom Integrations**. Die Regeln für
Supervisor-Apps (Add-ons), Container, Dashboard-Plugins und Themes liegen
außerhalb dieses Projekts. Die Katalogkategorie `integration` ist unabhängig
von `integration_type: hub` und den optionalen Manifest-Kategorien.

## Externe Pflichten

- [Katalog](https://contributors.home-assistant.io/marketplace/guides/catalog/):
  öffentliches, aktives GitHub-Repository mit Beschreibung, Topics, aktivierten
  Issues, erkennbarer OSI-Lizenz (hier MIT), README.md und hacs.json mit
  `name` im Stamm. Mindestens ein veröffentlichtes reguläres GitHub-Release
  für die Aufnahme. Ein Tag allein genügt nicht. Bei regionaler Einschränkung
  die Länder als ISO-3166-1-Alpha-2-Codes angeben.
- [Struktur](https://contributors.home-assistant.io/marketplace/reference/repository-structure/):
  genau eine Integration. Alle benötigten Laufzeitdateien gehören unter
  `custom_components/neoom/`, einschließlich `__init__.py` und `manifest.json`.
  Der Installer nimmt den ersten Integrationsordner und ersetzt ihn bei Updates.
  Keine dauerhaften Nutzerdaten ungeschützt darin ablegen.
- [Custom Integration](https://contributors.home-assistant.io/marketplace/guides/integrations/):
  Ordner und `domain` müssen übereinstimmen. Keine Überschneidung mit
  Core-Domains oder anderen installierten Integrationen. Manifest mit
  `domain`, `name`, `codeowners`, `documentation`, `issue_tracker` und gültiger
  `version`. Nur zusätzliche Python-Abhängigkeiten in `requirements` aufnehmen.
  Fertige Übersetzungen unter `translations/` mit vollständiger `en.json`
  ausliefern. `strings.json` allein genügt nicht. Eigene Markenbilder
  (`brand/icon.png` hier vorhanden) oder Eintrag im Brands-Repository verwenden.
  Keine Home-Assistant-Markenbilder als eigenes Logo einsetzen.
- [Validierung](https://contributors.home-assistant.io/marketplace/reference/validation/):
  `hacs/action` mit `category: integration` ohne ignorierte Prüfungen und
  Hassfest müssen für die Katalogprüfung bestehen. Falls `categories` gesetzt
  wird, ein bis drei gültige, eindeutige Werte verwenden. Für `connectivity`
  bei Angabe mindestens einen gültigen Wert und keine Duplikate verwenden.
- [hacs.json](https://contributors.home-assistant.io/marketplace/reference/hacs-json/):
  Bei höherem Core-Bedarf `homeassistant` im betreffenden Release anpassen.
  Für Installation aus dem ZIP sind `zip_release: true` und der passende
  `filename` erforderlich. Dann muss jedes Release das benannte Archiv mit
  den Integrationsdateien direkt im Archivstamm enthalten.

## Offizielle Empfehlungen

- [Kategorien](https://contributors.home-assistant.io/core/integrations/categories/)
  und [Verbindungsarten](https://contributors.home-assistant.io/core/integrations/connectivity/)
  für die Suche ergänzen, wenn fachlich passend. Fehlende Kategorien führen
  zu einer Warnung, fehlende Verbindungsarten sind zulässig.
- [Releases](https://contributors.home-assistant.io/marketplace/guides/releases/):
  Änderungen und nötige Nutzerschritte an den Anfang der Release Notes setzen.
  Vorabversionen als GitHub-Prerelease kennzeichnen. Auf den erforderlichen
  Neustart nach Updates einer geladenen Integration hinweisen.
- Reine GitHub-Installationshinweise im README bei Bedarf mit den
  `ha-marketplace:exclude-start`- und `ha-marketplace:exclude-end`-Kommentaren
  aus der Strukturreferenz ausblenden (ab HA 2026.12).

## Projektregeln für Änderungen und Releases

- Bestehende Entitäts- und Gerätekennungen, Datenpunkte und Service-APIs
  erhalten oder Migration und Rückweg dokumentieren. Keine echten Secrets
  in Tests, Logs, Diagnosen oder Commits. Für Tests simulierte Antworten
  verwenden. Produktive Anlagen nur mit ausdrücklichem Auftrag ansprechen.
- Bei Codeänderungen und vor Releases [TESTING.md](TESTING.md) für beide
  Python-Versionen ausführen und `ruff check custom_components tests scripts` prüfen.
  Betroffene Nutzerpfade testen, insbesondere Einrichtung, Updates, Ausfall
  und Wiederverbindung. Beide zusätzlichen HA-Versionen einschließlich
  der deklarierten Mindestversion 2024.12.0 vollständig testen.
- Vor jedem Push die [Beta-](.github/workflows/beta_release.yml) und
  [Stable-Workflows](.github/workflows/stable_release.yml) im Zielzweig prüfen. Bis zur Übernahme der
  neuen Workflows kann dort jeder Push veröffentlichen. Für Dokumentation
  einen Entwicklungszweig nutzen. Nur mit explizitem Release-Auftrag und
  grünen Vorabtests veröffentlichen.
- Neuer Ablauf: Auf `dev/**` vorprüfen. Für ein Release die Manifestversion
  im Release-Push erhöhen. Letzte Commit-Nachricht exakt `release: vX.Y.Z-beta.N`
  (N positiv ohne führende Nullen, alte `bN`-Tags nur zum Vergleich lesen)
  für `beta` oder `release: vX.Y.Z` für `main`. Erst nach erfolgreichen
  Prüfungen desselben Commits darf [publish.yml](.github/workflows/publish.yml)
  veröffentlichen. Bei einem abgebrochenen Upload vorhandene Tags und Assets
  stehen lassen, Ursache prüfen und eine neue Version freigeben.
- Freien Tag `v<manifest.version>` und passenden Kanal prüfen. Danach Commit,
  Tag, Prerelease-Status, alle CI-Ergebnisse und Rückkehrversion verifizieren.
  `neoom.zip` entpackt mit dem Integrationsordner des Tags vergleichen.
  Aktuell fehlt `zip_release: true`. Daher zusätzlich den Quellordner des
  Tags als Marketplace-Installationspfad prüfen. Das ZIP allein belegt
  keine erfolgreiche Marketplace-Installation.
