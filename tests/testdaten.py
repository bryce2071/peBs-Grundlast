"""Synthetisches Haus für die Tests: einige Tage in 5-Minuten-Abschnitten, so wie der Recorder sie liefert.

Wahre Hauslast = Grundlast + Kühlschrank (30 min an, 15 min aus) + Wärmepumpe + Wallbox (mittwochs 18–20 Uhr).
Die Wärmepumpe pausiert jede Nacht 1:20–2:40 Uhr und mittags 12:00–12:30 Uhr.
Quelle 1 misst die Netzleistung mit Faktor ``f1``, Quelle 2 mit ``f2``; der Referenzzähler zählt die wahre Energie in ganzen kWh.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
UTC = dt.UTC
ABSCHNITT = 300

Q1 = "sensor.fritz_leistung_bezug"
Q2 = "sensor.fronius_netzbezug"
Q2E = "sensor.fronius_einspeisung"
WR = "sensor.gen24_leistung_ac"
REF = "sensor.fsz_bezug"
VERDICHTER = "binary_sensor.wp_compressor"
WP = "sensor.wp_inverter_aufnahmeleistung"
WALLBOX = "sensor.wallbox_ladeleistung"
KUEHL = "sensor.kuehlschrank_leistung"
NAS = "sensor.nas_leistung"


class Zustand:
    def __init__(self, state: str, last_changed: dt.datetime) -> None:
        self.state = state
        self.last_changed = last_changed


@dataclass
class Haus:
    zeilen: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    wechsel: dict[str, list[tuple[dt.datetime, str]]] = field(default_factory=dict)

    def statistik(self, start: dt.datetime, ende: dt.datetime, ids: set[str]) -> dict[str, list[dict[str, Any]]]:
        a, e = start.timestamp(), ende.timestamp()
        return {eid: [z for z in zeilen if a <= z["start"] < e] for eid, zeilen in self.zeilen.items() if eid in ids}

    def verlauf(self, start: dt.datetime, ende: dt.datetime, ids: list[str]) -> dict[str, list[Zustand]]:
        ergebnis: dict[str, list[Zustand]] = {}
        for eid in ids:
            liste = self.wechsel.get(eid)
            if liste is None:
                continue
            davor = [w for w in liste if w[0] <= start]
            mitte = [w for w in liste if start < w[0] < ende]
            zustaende = ([Zustand(davor[-1][1], davor[-1][0])] if davor else []) + [Zustand(s, t) for t, s in mitte]
            ergebnis[eid] = zustaende
        return ergebnis


def minute(lokal: dt.datetime) -> int:
    return lokal.hour * 60 + lokal.minute


def kuehlschrank_an(lokal: dt.datetime) -> bool:
    return minute(lokal) % 45 < 30


def wp_aus(lokal: dt.datetime) -> bool:
    m = minute(lokal)
    return 80 <= m < 160 or 720 <= m < 750


def bauen(
    jetzt: dt.datetime,
    tage: int = 11,
    grund: float = 300.0,
    kuehl: float = 120.0,
    wp_last: float = 2000.0,
    f1: float | None = 1.0,
    f2: float | None = 0.55,
    wp_immer_an_ab: dt.date | None = None,
    wallbox: bool = True,
) -> Haus:
    haus = Haus()
    start = int(math.floor((jetzt - dt.timedelta(days=tage)).timestamp() / ABSCHNITT) * ABSCHNITT)
    ende = int(math.floor(jetzt.timestamp() / ABSCHNITT) * ABSCHNITT)
    ids = [WR, REF, WP, WALLBOX, KUEHL, NAS] + ([Q1] if f1 is not None else []) + ([Q2, Q2E] if f2 is not None else [])
    haus.zeilen = {eid: [] for eid in ids}
    verdichter: list[tuple[dt.datetime, str]] = []
    kum = 0.37
    for t in range(start, ende, ABSCHNITT):
        lokal = dt.datetime.fromtimestamp(t, TZ)
        aus = wp_aus(lokal) and not (wp_immer_an_ab and lokal.date() >= wp_immer_an_ab)
        zustand = "off" if aus else "on"
        if not verdichter or verdichter[-1][1] != zustand:
            verdichter.append((dt.datetime.fromtimestamp(t, UTC), zustand))
        wp = 0.0 if aus else wp_last
        k = kuehl if kuehlschrank_an(lokal) else 0.0
        laden = 11000.0 if wallbox and lokal.weekday() == 2 and 18 * 60 <= minute(lokal) < 20 * 60 else 0.0
        last = grund + k + wp + laden
        if f1 is not None:
            haus.zeilen[Q1].append({"start": float(t), "mean": last * f1})
        if f2 is not None:
            haus.zeilen[Q2].append({"start": float(t), "mean": last * f2})
            haus.zeilen[Q2E].append({"start": float(t), "mean": 0.0})
        haus.zeilen[WR].append({"start": float(t), "mean": 0.0})
        haus.zeilen[WP].append({"start": float(t), "mean": wp})
        haus.zeilen[WALLBOX].append({"start": float(t), "mean": laden})
        haus.zeilen[KUEHL].append({"start": float(t), "mean": k})
        haus.zeilen[NAS].append({"start": float(t), "mean": 20.0})
        vorher = math.floor(kum)
        kum += last * ABSCHNITT / 3600 / 1000
        haus.zeilen[REF].append({"start": float(t), "change": float(math.floor(kum) - vorher)})
    haus.wechsel = {VERDICHTER: verdichter}
    return haus


def erwartet_nacht(datum: dt.date, grund: float = 300.0, kuehl: float = 120.0, nachlauf_min: int = 10) -> tuple[float, int]:
    """Mittelwert und Minuten der ruhigen Abschnitte dieser Nacht.

    Verdichter 1:20–2:40 aus; danach 10 Minuten Nachlauf, und weil die Leistung der Wärmepumpe als großer Verbraucher
    eingestellt ist, fällt auch der Abschnitt direkt vor ihrem Wiederanlauf weg (5 Minuten Puffer).
    """
    beginn = dt.datetime.combine(datum, dt.time(1, 20), tzinfo=TZ) + dt.timedelta(minutes=nachlauf_min)
    ende = dt.datetime.combine(datum, dt.time(2, 35), tzinfo=TZ)
    werte = []
    t = beginn
    while t < ende:
        werte.append(grund + (kuehl if kuehlschrank_an(t) else 0.0))
        t += dt.timedelta(minutes=5)
    return sum(werte) / len(werte), len(werte) * 5


def reihen(haus: Haus) -> dict[str, dict[int, float]]:
    """Wie datenquellen.reihen_aus_statistik – für Tests direkt an der Auswertung."""
    ergebnis: dict[str, dict[int, float]] = {}
    for eid, zeilen in haus.zeilen.items():
        r: dict[int, float] = {}
        for z in zeilen:
            if z.get("mean") is not None:
                r[int(z["start"])] = z["mean"]
            elif z.get("change") is not None:
                r[int(z["start"])] = z["change"] * 1000 * 3600 / ABSCHNITT
        ergebnis[eid] = r
    return ergebnis
