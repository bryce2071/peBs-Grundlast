# Hinweise für Claude

**Erster Schritt bei jeder Änderung** (Regel des Nutzers vom 2.1.2027): die Prüfliste durchgehen – `docs/pruefliste.md` im Repo
peBs-ha-assistent. Sind alle festen Regeln in dieser Karte enthalten und richtig umgesetzt, und stimmen die Hilfetexte hinter dem
Fragezeichen noch? Was fehlt oder falsch ist, gleich mit ändern und ihm danach sagen. Schnellprüfung (zeigt nur Abweichungen):
`python werkzeuge/karten_pruefen.py <Repo-Ordner>` im Repo peBs-ha-assistent.

## Überblick

Domain `pebs_grundlast`, Gerät „Grundlast“, keine eigene Karte – angezeigt wird über die Sensoren (siehe „Anzeige“).

- Entstanden am 5.12.2026 auf Wunsch des Nutzers: „Grundlast zuverlässig messen, am besten als HA-Integration“. Der Wert
  soll auch in peBs Hausanalyse (dort eingebaut ab 1.7.0) und in der Jahresbilanz-Karte stehen (noch offen).
- Misst die Grundlast aus ruhigen Nachtstunden: je Nacht (Standard 0–5 Uhr) der Mittelwert der ruhigen
  5-Minuten-Abschnitte, davon der Median der letzten 7 gültigen Nächte.
- Hauslast = Netzbezug − Einspeisung + Wechselrichter (nachts liefert der Akku über den Wechselrichter).
- Prüft jede Messquelle laufend gegen den offiziellen Zähler und zeigt lieber keinen Wert als einen falschen –
  Messqualität mit Hinweis, was zu tun ist.
- Versionen: 1.0.0 erste Version, 1.0.1 Einrichtung ließ sich nicht abschließen (Strompreis-Schritt), 1.0.2 klarere
  Hinweise und alle Quellen im Verlauf, 1.0.3 neue Quelle ab ihrem ersten Wert geprüft, 1.0.4 hält den Start von Home
  Assistant nicht mehr auf.

## Thema → Datei

Zuerst hier nachsehen und nur die genannten Dateien öffnen. Pfade unter `custom_components/pebs_grundlast/`. „Einstieg“
sind Klassen und Funktionen zum Suchen mit `grep`. Kommt eine Funktion dazu oder zieht sie um, Überblick und Tabelle
mitpflegen.

| Thema | Dateien | Einstieg |
| --- | --- | --- |
| Einstellungen, Felder, Standardwerte, Zeitplan | `const.py` | `ABSCHNITTE`, `Feld`, `RUECKBLICK_TAGE`, `TAKT_STUNDEN` |
| Rechnung je Nacht (ohne Home Assistant) | `auswertung.py` | `nacht_auswerten`, `sperrzeiten`, `ausreisser_entfernen` |
| Prüfung der Quellen gegen den offiziellen Zähler | `auswertung.py` | `pruefen`, `wirksamer_status` |
| Ergebnis, Messqualität, Hinweistexte | `auswertung.py` | `zusammenfassen`, `_qualitaet_ohne_wert`, `hinweis`, `quellen_text` |
| 5-Minuten-Statistik und Verlauf aus dem Recorder | `datenquellen.py` | `statistik`, `verlauf`, `reihen_aus_statistik` |
| Ablauf, Speicher, Zeitplan | `koordinator.py` | `Grundlast`, `async_auswerten`, `_auswerten`, `_nacht_uebernehmen` |
| Sensoren und ihre Attribute | `sensor.py` | `GrundlastSensor`, `QualitaetSensor`, `LetzteNachtSensor` |
| Knopf „Neu auswerten“, Dienst `auswerten` | `button.py`, `__init__.py`, `services.yaml` | `NeuAuswertenKnopf`, `_auswerten` |
| Einrichtung und Optionen (drei Schritte) | `config_flow.py`, `translations/*.json` | `GrundlastConfigFlow`, `GrundlastOptionsFlow`, `schema`, `bereinigen` |
| Diagnose | `diagnostics.py` | `async_get_config_entry_diagnostics` |
| Zeitgeber erst nach dem Start | `nach_start.py` | `async_call_later`, `async_track_time_interval` |

## Versionsnummern und Releases

- Umbenannt am 28.12.2026: Das Repo hieß bis dahin `peBs-Grundlast`. GitHub leitet alte Adressen weiter; der Marketplace
  behält in Home Assistant Ordner, Domain und Karten-Adresse unverändert – dort heißt also nichts neu.
- Jede Änderung an `custom_components/` bekommt eine neue Versionsnummer `x.y.z`: Fehlerbehebung → z, neue Funktion → y, große Umstellung → x.
- Die Nummer steht an diesen Stellen und muss überall gleich sein:
  - `custom_components/pebs_grundlast/manifest.json` („version“)
  - `custom_components/pebs_grundlast/const.py` (`VERSION`)
- Nach dem Push auf `main` legt die Action „Release“ (`.github/workflows/release.yml`) Tag und GitHub-Release mit dieser Nummer an (ohne „v“, z. B. `1.1.0`). Die Commit-Texte seit dem letzten Release werden zu den Release-Notes, die Home Assistant im Update-Dialog zeigt – deshalb als Betreff „x.y.z: Was ist neu“ und darunter kurz auf Deutsch, was sich ändert.
- Ohne neue Nummer gibt es kein Release, und der Marketplace in Home Assistant bietet kein Update an; die Action schlägt dann fehl. Tags und Releases nicht von Hand anlegen oder verschieben.
- In Home Assistant installieren: warten, bis GitHub das Release in der Liste zeigt (`gh api repos/bryce2071/peBs-ha-grundlastberechnung/releases --jq '.[0].tag_name'` ergibt `x.y.z`; das dauert manchmal einige Minuten, vorher sieht es der Marketplace nicht), dann im Marketplace `update_information` und `download` für dieses Repo. Den Neustart nie selbst auslösen, sondern in die Neustart-Zentrale eintragen (`pebs_logs_auswertung.neustart`: vor der Installation `aktion: arbeite`, danach `aktion: wunsch`; Regel seit 29.12.2026).
- Nur README/CLAUDE.md geändert: keine neue Nummer nötig, die Action meldet dann „schon veröffentlicht“.

## Tests

- `python -m pytest tests -q` – läuft ohne Home Assistant (Attrappen in `tests/ha_attrappe.py`, synthetisches Haus in `tests/testdaten.py`).
- Die eigentliche Rechnung steckt in `auswertung.py` (reines Python); Änderungen dort immer mit Tests in `tests/test_auswertung.py` absichern.
- `tests/ha_attrappe.py` lehnt einen `NumberSelector` mit `step` unter 0.001 ab – Home Assistant bricht den Schritt der
  Einrichtung sonst mit „400 Bad Request“ ab (so in 1.0.0 beim Strompreis mit 0.0001, behoben in 1.0.1).
- Das Repo ist öffentlich: in Tests und Beispielen nur erfundene Werte.

## Rechnung (`auswertung.py`, ohne Home Assistant)

- Abschnitte zu 5 Minuten aus der Statistik (`5minute`): Leistungen als Mittelwert, Energiezähler als Änderung × 12.000
  in W; Sprünge über 50 kWh je Abschnitt fallen weg (`datenquellen.py`).
- Gesperrt, also nicht gezählt: solange ein Sperrsignal nicht „off“ ist (auch „nicht verfügbar“; ohne Verlauf ist die
  ganze Nacht gesperrt) und `nachlauf_min` danach; außerdem, solange ein großer Verbraucher über `schwelle_w` zieht –
  dann der Abschnitt samt 5 Minuten davor und danach.
- Hauslast je Abschnitt = Σ Bezug − Σ Einspeisung + Σ Wechselrichter (fehlende Wechselrichter-Werte zählen als 0).
  Negative Abschnitte fallen weg, ebenso Ausreißer über Median + max(300 W, 4 · 1,4826 · MAD).
- Nachtwert = Mittel der ruhigen Abschnitte, wenn mindestens `min_ruhe_min` Minuten ruhig waren; dazu p10, Median,
  Minimum, Maximum und die bekannten Geräte. „Unstimmig“, wenn die bekannten Geräte zusammen mehr brauchen als die
  Hauslast + max(30 W, 10 %) – dann stimmt die Quelle nicht.
- `pruefen` (Bezug jeder Quelle gegen den Referenzzähler, nur über Abschnitte mit beiden Werten): Zeitraum 24, 48 … 168
  Stunden, bis der Referenzzähler mindestens 20 kWh zeigt; frühestens ab dem ersten Wert der Quelle (seit 1.0.3).
  Ergebnisse: `keine_daten` (unter 80 % der Abschnitte mit Werten, mit `referenz_kwh`), `keine_leistung` (unter 5 % der
  Referenz), `ok` (Abweichung ≤ erlaubt + 1 kWh ÷ Referenz – der Zähler meldet ganze kWh), `abweichung`,
  `unentschieden` (zu wenig Netzbezug; dann gilt die nächstgelegene Entscheidung ± 14 Tage, `wirksamer_status`),
  `ungeprueft` (kein Referenzzähler eingestellt).
- `zusammenfassen`: die erste Quelle, die gerade nicht schlecht misst und mindestens `min_naechte` akzeptierte Nächte in
  den letzten 21 Tagen hat (mit denselben Entitäten); Wert = Median der letzten `naechte`. Dazu `vorher_w` und
  `veraenderung_w` (Nächte 8–35 Tage zurück), bekannte Geräte und unbekannter Rest, kWh (W × 8,76) und € pro Jahr,
  Verlauf der letzten 30 Nächte mit dem Wert jeder Quelle (`quellen`, seit 1.0.2).
- Messqualität (`QUALITAETEN`): `gut`, `ungeprueft`, `wenig_daten`, `unplausibel`, `keine_leistung`, `keine_daten`,
  `ausstehend`. Die Texte in `hinweis` sagen, was zu tun ist – bei `keine_daten`/`keine_leistung` mit der PIN am Zähler
  („PIN oFF“, „InF on“).

## Ablauf und Speicher (`koordinator.py`)

- Erster Lauf 60 s nach dem fertigen Start (`nach_start.async_call_later`), danach 20 Minuten nach dem Ende des
  Messfensters und alle 6 Stunden. Ausgewertet werden alle Nächte, die der Recorder noch hat (`RUECKBLICK_TAGE` = 10;
  der Recorder hält beim Nutzer 10 Tage).
- Speicher `pebs_grundlast.<entry_id>`: alle Nachtwerte (höchstens 400) und das letzte Ergebnis. Eine neu ausgewertete
  Nacht ersetzt einen gespeicherten Wert nicht durch „keine Daten“ (`_nacht_uebernehmen`). Liefert der Recorder gar
  nichts, steht ein Fehler im Attribut `fehler` und die gespeicherten Nächte bleiben.
- `letzte_auswertung` wird nicht gespeichert: Nach einem Neustart zeigt sie den ersten Lauf – daran sieht man, ob ein
  Neustart wirklich stattgefunden hat (das HA-Werkzeug meldet beim Neustart oft „Bad Gateway“, obwohl er läuft).
- Eine Auswertung dauert einige Sekunden (beim Nutzer am 5.12.2026 etwa 7 s).

## Entitäten, Attribute, Dienst

- `sensor.grundlast` (W, unique_id `pebs_grundlast_wert` – daran erkennt peBs Hausanalyse die Integration). Attribute:
  `qualitaet`, `hinweis`, `quelle`, `naechte_genutzt`, `von`, `bis`, `letzte_nacht_w`, `vorher_w`, `veraenderung_w`,
  `jahresverbrauch_kwh`, `kosten_jahr_eur`, `bekannte_geraete` (Name → W), `bekannt_summe_w`, `unbekannt_w`, `fenster`,
  `methode`, `verlauf`, `letzte_auswertung`, `fehler` (`verlauf`, `hinweis`, `bekannte_geraete` und `methode` nicht im
  Recorder).
- `sensor.grundlast_letzte_nacht`, `sensor.grundlast_pro_jahr` (kWh), `sensor.grundlast_kosten_pro_jahr` (€),
  `sensor.grundlast_messqualitaet` (Enum, `translation_key` `qualitaet`; Attribute `hinweis`, `quellen` = Prüfung je
  Quelle, `letzte_auswertung`, `fehler`), `button.grundlast_neu_auswerten`.
- Dienst `pebs_grundlast.auswerten`: wertet sofort aus und gibt das ganze Ergebnis zurück.
- Wer die Attribute liest – bei Änderungen an Namen von Attributen oder Messqualitäten dort mitziehen:
  - peBs Hausanalyse: `qualitaet`, `hinweis`, `vorher_w`, `bekannte_geraete`, `unbekannt_w` (`analyse/strom.py`,
    `grundlast_aus_integration`; Erkennung in `erkennung.py`).
  - Gruppe „Grundlast“ im Dashboard (Markdown-Karte): Hinweis, bekannte Geräte und Verlauf von `sensor.grundlast`,
    Prüfung je Quelle (`quellen`) von `sensor.grundlast_messqualitaet`.

## Einstellungen (`config_flow.py`, `const.py`)

Drei Schritte, später im Optionsmenü einzeln zu ändern:

1. `quellen`: `quelle1_bezug` (Pflicht), `quelle1_einspeisung`, `quelle2_bezug`, `quelle2_einspeisung`,
   `wechselrichter` (mehrere), `referenz_bezug` (Energie, offizieller Zähler).
2. `ruhe`: `sperr_schalter` (binary_sensor, switch, input_boolean), `nachlauf_min` (10), `sperr_verbraucher` (Leistung
   oder Energie), `schwelle_w` (50).
3. `auswertung`: `fenster_start` (0), `fenster_ende` (5), `min_ruhe_min` (30), `naechte` (7), `min_naechte` (3),
   `max_abweichung` (5 %), `strompreis_entitaet`, `strompreis` (0,35 €/kWh, Schritt 0,001), `bekannte_geraete`.

## Einrichtung beim Nutzer (eingerichtet am 5.12.2026, unverändert am 28.12.2026)

- Eintrag `01M93K4P8J22F846P5ZN7NH37X`, über den Marketplace installiert (am 28.12.2026: 1.0.4).
- Quelle 1: `sensor.fritz_smart_energy_250_20_leistung_2` – FRITZ!Smart Energy 250 als Lesekopf am offiziellen Zähler.
  Der Sensor war deaktiviert und wurde am 5.12.2026 wieder aktiviert.
- Quelle 2: `sensor.pv_solarnet_leistung_netzbezug` und `sensor.pv_solarnet_leistung_netzeinspeisung` (Fronius-Smartmeter).
- Wechselrichter: `sensor.pv_gen24_leistung_ac`, `sensor.pv_primo_leistung_ac`.
- Referenz: `sensor.fsz_bezug` (offizieller Zähler über den Lesekopf, ganze kWh).
- Sperrsignale: `binary_sensor.wp_compressor`, `binary_sensor.wp_is_heating_boiler`, `binary_sensor.wp_evaporator_defrost`.
- Große Verbraucher: Leistung der Wärmepumpe laut Steuerung, Ladeleistung der Wallbox (evcc), die Energiezähler von
  Spülmaschine, Waschmaschine und Trockner sowie der Poolroboter.
- Strompreis: `input_number.strompreis_bezug`, dazu ein fester Ersatzwert.
- Bekannte Dauerverbraucher: NAS (Leistung), Kühlschrank, Aquarium und HA-Server (Energie der Steckdosen).
- Die genauen Entitäten liefert `ha_get_integration` für den Eintrag (Repo öffentlich – lange Geräte-Kennungen und
  Preise stehen deshalb nicht hier).
- In peBs Hausanalyse ist die Option `grundlast_quelle` auf `sensor.grundlast` gesetzt.

## Anzeige

- Dashboard „Haus“ (`dashboard-hausanalyse`), Tab „Hausanalyse“ (Pfad `hausanalyse`; seit 20.12.2026 der zweite Tab
  hinter „Energie“), Abschnitt „Grundlast“ direkt nach „Kennzahlen“ (seit 5.12.2026, Wunsch des Nutzers):
  - Kacheln Grundlast, Messqualität, Letzte Nacht und Kosten pro Jahr.
  - Markdown-Karte mit der Messqualität in Worten, dem Hinweis, den bekannten Geräten und einer Tabelle der letzten
    7 Nächte (ruhige Minuten, Wert je Quelle; ⚠️ = Quelle misst gerade nicht plausibel, ihre Werte zählen nicht).
  - Knopf: seit 27.12.2026 `custom:pebs-aktualisieren-knopf` (Titel „Auswertung“, Knopf „Neu auswerten“, Ziel
    `button.grundlast_neu_auswerten`, Zeit aus `letzte_auswertung` von `sensor.grundlast`, `warten: 60`) statt der
    früheren Shortcut-Karte.
  - Ganz unten (seit 28.12.2026, Wunsch des Nutzers): Markdown-Karte mit der zugeklappten Erklärung „ℹ️ So funktioniert
    die Grundlast-Messung“ (`<details>`) – was die Grundlast ist, wie gemessen und gegen den offiziellen Zähler geprüft
    wird, die Messqualitäten mit dem, was zu tun ist (PIN, Elektriker), wann ausgewertet wird und wo der Wert noch
    steht. Das Messfenster liest sie aus dem Attribut `fenster`, die übrigen Zahlen (10 Minuten Nachlauf, 30 Minuten
    Ruhe, 7 bzw. 3 Nächte, 5 %) stehen fest im Text – ändern sich Einstellungen oder Rechnung, dort mitziehen.
  - Die Kachel „Grundlast nachts“ der Hausanalyse unter „Kennzahlen“ (`sensor.hausanalyse_kennzahl_grundlast`) blieb.
- peBs Hausanalyse ab 1.7.0: nimmt den geprüften Wert statt ihrer eigenen Nachtrechnung; misst die Quelle unsicher, zeigt
  sie „unsicher“ und den Hinweis „Grundlast: Messung unsicher“ (dort in der CLAUDE.md beschrieben). Ihre Karte erklärt
  das seit 1.25.2 unter „Wichtig zu wissen“ und verweist auf die Erklärung in der Dashboard-Gruppe.
- Jahresbilanz-Karte („peBs Jahresbilanz Strom“, `www/peBs-jahresbilanz-card/peBs-jahresbilanz-card.js`, Version 1.2.0,
  ohne GitHub-Repo; Dashboard „Haus“, Tab „Energie“): soll den geprüften Wert übernehmen, sobald es einen gibt – Stand
  28.12.2026 noch offen. Sie rechnet bisher selbst: „Grundlast (ungemessen)“ = mittlerer Rest nachts
  (`grundlast_nacht`, Standard 1–5 Uhr) je Monat, der keinem gemessenen Gerät gehört – ohne die einzeln gemessenen
  Dauerläufer. Beim Umstellen deshalb nicht den Gesamtwert nehmen, sondern den Rest ohne die in der Karte gemessenen
  Geräte (`unbekannt_w`, wenn `bekannte_geraete` dieselben Geräte enthält).

## Stand der Messung beim Nutzer

- 5.12.2026: noch kein geprüfter Wert, Messqualität `keine_daten`. Die FRITZ-Leistung liefert erst Werte, wenn am
  offiziellen Zähler die PIN eingegeben und „PIN oFF“ sowie „InF on“ eingestellt sind. Der Nutzer hat die PIN, die
  Eingabe mit der Taschenlampe klappte am 5.12.2026 noch nicht.
- 5.12.2026: Das Fronius-Smartmeter misst deutlich zu wenig (Stromwandler falsch angeschlossen) – unplausibel, seine
  Nachtwerte zählen nicht. Abhilfe nur durch einen Elektriker. In den meisten Nächten gab es genug ruhige Minuten.
- 28.12.2026: unverändert – `sensor.grundlast` leer, `keine_daten`; die FRITZ-Leistung liefert weiter keine Werte,
  das Fronius-Smartmeter weicht weiter deutlich ab.
- Genaue Messwerte bewusst nicht hier (Repo öffentlich, siehe „Veröffentlichung“) – aktuell stehen sie im Attribut
  `hinweis` und in `quellen` von `sensor.grundlast_messqualitaet`.
- Nach der PIN-Eingabe „Neu auswerten“ drücken. Die Prüfung der FRITZ-Quelle braucht mindestens 24 Stunden mit Werten,
  ein Wert erscheint nach 3 ruhigen Nächten mit Werten.

## Zeitgeber erst nach dem Start (ab 1.0.4, gemeinsamer Baustein)

- `nach_start.py` ist in allen Integrationen mit diesem Baustein gleich (Änderungen überall mitziehen): `async_call_later`
  und `async_track_time_interval` von dort statt aus `homeassistant.helpers.event` nehmen – `tests/test_nach_start.py`
  prüft das. Die Zeit läuft erst ab dem fertigen Start. Grund: Home Assistant wartet am Ende des Starts auf alle
  angemeldeten Aufgaben, höchstens 5 Minuten; das Einlesen hielt den Start so lange auf. Auch der erste Lauf beim Start
  gehört dahin – kein `hass.async_create_task` in `async_start`.
  Eingebaut in (Stand 27.12.2026): Assistent, Kostenaufstellung, Versicherungen, Strom & Wasser, Gehaltsabrechnungen,
  Kontoauszüge, Krankenkassenleistungen, Diabetes-Live, Hausanalyse, Garantieablaufliste, Google Play, Laborwerte,
  Einkäufe, Update-Überwachung, Grundlast, YouTube-Serien, FRITZ!Box-Infos, BVB-Infos, Geräteverwaltung. Bewusst nicht:
  YourLoops und Medikamente (Alarme und Erinnerungen sollen nach einem Neustart nicht später kommen), Warmwasser und
  Aquarium (Steuerung), Logs-Auswertung (misst den Start selbst); Fahrtenbuch und Dawarich warten schon selbst mit
  `async_at_started`; die übrigen haben beim Start keine solche Aufgabe.

## Veröffentlichung: Lizenz, Haftungsausschluss, keine echten Daten

Das Repo ist öffentlich. Seit 6.12.2026 gilt (so für alle peBs-Repos festgelegt):

- Lizenz MIT (Datei `LICENSE`). Die README endet mit dem Abschnitt „Haftungsausschluss“ (privates Hobbyprojekt,
  kostenlos und ohne Gewähr, Nutzung auf eigene Gefahr, darunter eine englische Zeile) – beim Überarbeiten der
  README stehen lassen.
- Tests, Beispiele und Kommentare nur mit erfundenen Namen und Orten (z. B. „Musterstadt“): keine echten Namen,
  Adressen, Koordinaten, Kennzeichen, Vertrags- oder Versichertennummern, Zugangsdaten oder Messwerte.
