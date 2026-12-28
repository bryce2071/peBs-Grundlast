# peBs Grundlast

Misst die **Grundlast** des Hauses – das, was rund um die Uhr läuft (Kühlschrank, NAS, Router, Aquarium, Standby,
Bereitschaft der Wärmepumpe) – **zuverlässig aus den ruhigen Nachtstunden**, und prüft dabei laufend, ob die Messquelle
überhaupt richtig misst.

*English: Measures a home's base load from quiet night hours (heat pump, wallbox and large appliances off), checks every
power source against the utility meter and shows "unverified" instead of a wrong number. German UI.*

> **Start von Home Assistant (ab 1.0.4):** Neu geholt wird erst, wenn Home Assistant fertig gestartet ist – so hält das
> Einlesen den Start nicht auf. Ein paar Minuten danach ist alles aktuell.

## Wie gemessen wird

1. **Messfenster** jede Nacht, Standard 0–5 Uhr, in 5-Minuten-Abschnitten aus der Statistik von Home Assistant.
2. **Nur ruhige Zeiten:** Abschnitte fallen weg, solange ein Sperrsignal nicht „aus“ ist (z. B. Verdichter der Wärmepumpe,
   Warmwasser, Abtauen – samt 10 Minuten Nachlauf) oder ein großer Verbraucher läuft (Wallbox, Wärmepumpe, Trockner,
   Spülmaschine – auch 5 Minuten davor und danach). „Nicht verfügbar“ oder ein fehlender Verlauf zählt wie „an“:
   lieber eine Nacht weniger als eine falsche.
3. **Hauslast** je Abschnitt = Netzbezug − Einspeisung + Wechselrichter. Nachts liefert der Akku über den Wechselrichter –
   ohne diesen Teil wäre die Grundlast zu niedrig.
4. **Ausreißer** (Wasserkocher, Licht im Bad) oberhalb von Median + max(300 W, 4 MAD) fallen weg.
5. **Je Nacht** der Mittelwert der ruhigen Abschnitte (mindestens 30 Minuten). Der Mittelwert enthält taktende
   Dauerverbraucher wie den Kühlschrank mit ihrem echten Anteil.
6. **Grundlast** = Median der letzten 7 gültigen Nächte (mindestens 3). Eine Nacht, in der jemand wach war, verschiebt ihn nicht.

## Prüfung der Messquelle

Die Energie aus der Bezugsleistung jeder Quelle wird mit dem **Referenzzähler** (dem offiziellen Zähler, z. B. über einen
Lesekopf) verglichen – über 24 Stunden, bei wenig Netzbezug über bis zu 7 Tage, mit Rücksicht auf die Auflösung des Zählers
(ganze kWh). Weicht eine Quelle mehr als 5 % ab, meldet sie fast keine Leistung oder fehlen ihre Werte, gilt sie als
unplausibel. Dann nimmt die Integration die zweite Quelle – oder zeigt **keinen Wert** und sagt, was los ist:

| Messqualität | Bedeutung |
| --- | --- |
| Gut | Wert aus einer geprüften Quelle |
| Ungeprüft | Wert vorhanden, aber kein Referenzzähler (oder zu wenig Netzbezug zum Prüfen) |
| Zu wenig Daten | weniger als 3 Nächte mit genug Ruhe |
| Messquelle unplausibel | Quelle weicht vom Referenzzähler ab – meist ein falsch angeschlossener Stromwandler |
| Quelle liefert keine Leistung | z. B. Lesekopf ohne PIN: am Zähler „PIN oFF“ und „InF on“ einstellen |
| Quelle ohne Werte | Entität deaktiviert oder nicht erreichbar |

Zusätzliche Probe: Das Haus kann nicht weniger brauchen als die einzeln gemessenen Dauerverbraucher zusammen. Liegt die
gemessene Hauslast in den meisten Nächten darunter, stimmt die Quelle nicht.

## Entitäten

| Entität | Inhalt |
| --- | --- |
| `sensor.grundlast` | Grundlast in W (Median der Nächte); Attribute: Quelle, Nächte, Vorher und Veränderung, kWh und € pro Jahr, bekannte Geräte und unbekannter Rest, Verlauf der letzten 30 Nächte |
| `sensor.grundlast_letzte_nacht` | Wert der letzten Nacht mit ruhigen Minuten |
| `sensor.grundlast_pro_jahr` | Grundlast × 8.760 h in kWh |
| `sensor.grundlast_kosten_pro_jahr` | dazu die Kosten mit dem eingestellten Strompreis |
| `sensor.grundlast_messqualitaet` | Messqualität (siehe oben) mit Hinweis und Prüfung je Quelle |
| `button.grundlast_neu_auswerten` | sofort neu auswerten (z. B. nach der PIN-Eingabe) |

Dienst `pebs_grundlast.auswerten` wertet neu aus und gibt das ganze Ergebnis zurück.

Ausgewertet wird 20 Minuten nach dem Ende des Messfensters und dann alle 6 Stunden – jeweils die Nächte, die der Recorder
noch hat (meist 10 Tage). Jeder Nachtwert wird gespeichert, auch über die Aufbewahrung des Recorders hinaus.

## Zusammen mit peBs Hausanalyse

[peBs Hausanalyse](https://github.com/bryce2071/peBs-ha-live-hausanalysen) übernimmt ab Version 1.7.0 den geprüften Wert
samt der einzeln gemessenen Geräte (Einstellung „Grundlast aus peBs Grundlast“, wird von selbst erkannt). Misst die
Quelle falsch, zeigt sie statt einer Zahl den Hinweis „Grundlast: Messung unsicher“.

## Einrichtung

Über den Marketplace (HACS) als benutzerdefiniertes Repository `bryce2071/peBs-ha-grundlastberechnung` (Integration) hinzufügen,
installieren, Home Assistant neu starten, dann *Einstellungen → Geräte & Dienste → Integration hinzufügen → peBs Grundlast*.

1. **Messquellen:** Netzbezug-Leistung von Quelle 1 (am besten der offizielle Zähler) und optional Quelle 2 (z. B. das
   Smartmeter der PV-Anlage), alle Wechselrichter und der Referenzzähler (kWh).
2. **Ruhezeiten:** Sperrsignale (Verdichter, Warmwasser, Abtauen) und große Verbraucher (Wallbox, Wärmepumpe, Trockner …).
3. **Auswertung:** Messfenster, Anzahl der Nächte, erlaubte Abweichung, Strompreis und einzeln gemessene Dauerverbraucher.

Alles lässt sich später unter *Konfigurieren* ändern.

## Lizenz

MIT – siehe [LICENSE](LICENSE).

## Haftungsausschluss

Privates Hobbyprojekt – kostenlos und ohne Gewähr. Die Nutzung erfolgt auf eigene Gefahr; prüfe Ergebnisse und
Einstellungen selbst, bevor du dich darauf verlässt.

*Private hobby project, provided free of charge and without any warranty – use at your own risk.*
