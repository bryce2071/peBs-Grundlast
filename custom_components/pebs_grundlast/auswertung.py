"""Grundlast aus 5-Minuten-Mittelwerten – reines Python ohne Home Assistant, damit sich alles mit Testdaten prüfen lässt.

Je Nacht:

1. Das Messfenster (Standard 0–5 Uhr) wird in 5-Minuten-Abschnitte geteilt.
2. Verworfen werden Abschnitte, in denen ein Sperrsignal nicht „aus“ war (Verdichter, Warmwasser, Abtauen …, samt
   Nachlauf), ein großer Verbraucher lief (Wallbox, Trockner …, auch 5 Minuten davor und danach) oder Messwerte fehlen.
   Unbekannt, nicht verfügbar oder ohne Verlauf zählt wie „an“: lieber eine Nacht weniger als eine falsche.
3. Hauslast je Abschnitt = Netzbezug − Einspeisung + Wechselrichter (nachts gibt der Akku über den Wechselrichter Strom ins Haus).
4. Ausreißer (Wasserkocher, Licht im Bad) oberhalb Median + max(300 W, 4 MAD) fallen weg.
5. Bleiben genug ruhige Minuten (Standard 30), ist ihr Mittelwert die Grundlast dieser Nacht. Der Mittelwert enthält
   Kühlschrank und andere taktende Dauerverbraucher mit ihrem echten Anteil.

Quellenprüfung: Die Energie aus der Bezugsleistung einer Quelle wird mit dem Referenzzähler (dem offiziellen Zähler)
verglichen – über 24 Stunden, bei wenig Netzbezug über bis zu 7 Tage. So fallen ein falsch angeschlossener Zähler oder ein
Lesekopf ohne Momentanleistung auf, bevor falsche Werte als Grundlast erscheinen.

Gesamtwert: Median der letzten N (Standard 7) gültigen Nächte der ersten Quelle, die plausibel misst.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

ABSCHNITT_S = 300
KWH_JE_W_ABSCHNITT = ABSCHNITT_S / 3600 / 1000  # 1 W über 5 Minuten in kWh

# Ergebnis der Quellenprüfung
OK = "ok"
ABWEICHUNG = "abweichung"
KEINE_LEISTUNG = "keine_leistung"
KEINE_DATEN = "keine_daten"
UNENTSCHIEDEN = "unentschieden"
UNGEPRUEFT = "ungeprueft"
SCHLECHT = (ABWEICHUNG, KEINE_LEISTUNG, KEINE_DATEN)

# Messqualität (Zustand des Sensors)
QUALITAETEN = ("gut", "ungeprueft", "wenig_daten", "unplausibel", "keine_leistung", "keine_daten", "ausstehend")

PRUEF_STUNDEN = (24, 48, 72, 96, 120, 144, 168)
MIN_REFERENZ_KWH = 20.0
REFERENZ_AUFLOESUNG_KWH = 1.0  # der offizielle Zähler meldet über den Lesekopf ganze kWh
MIN_ABDECKUNG = 0.8
KEINE_LEISTUNG_ANTEIL = 0.05
AUSREISSER_MIN_W = 300.0
UNSTIMMIG_MIN_W = 30.0

Reihen = dict[str, dict[int, float]]  # Entität → {Beginn des Abschnitts (Unix-Zeit) → mittlere Leistung in W}
Zustaende = dict[str, list[tuple[dt.datetime, str]]]  # Sperrsignal → [(seit, Zustand)]


@dataclass(frozen=True)
class Quelle:
    key: str
    name: str
    bezug: tuple[str, ...]
    einspeisung: tuple[str, ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        return (*self.bezug, *self.einspeisung)


@dataclass
class Einstellung:
    quellen: list[Quelle]
    wechselrichter: list[str] = field(default_factory=list)
    referenz: str | None = None
    sperr_schalter: list[str] = field(default_factory=list)
    nachlauf_min: float = 10
    sperr_verbraucher: list[str] = field(default_factory=list)
    schwelle_w: float = 50
    fenster_start: int = 0
    fenster_ende: int = 5
    min_ruhe_min: float = 30
    naechte: int = 7
    min_naechte: int = 3
    max_abweichung: float = 0.05
    bekannte: list[str] = field(default_factory=list)
    strompreis: float | None = None


# ---------------------------------------------------------------- kleine Helfer


def median(werte: Sequence[float]) -> float:
    s = sorted(werte)
    n = len(s)
    if not n:
        raise ValueError("median() ohne Werte")
    m = n // 2
    return s[m] if n % 2 else (s[m - 1] + s[m]) / 2


def quantil(werte: Sequence[float], q: float) -> float:
    s = sorted(werte)
    if not s:
        raise ValueError("quantil() ohne Werte")
    pos = (len(s) - 1) * q
    unten = math.floor(pos)
    oben = min(unten + 1, len(s) - 1)
    return s[unten] + (s[oben] - s[unten]) * (pos - unten)


def mittel(werte: Iterable[float]) -> float | None:
    liste = list(werte)
    return sum(liste) / len(liste) if liste else None


def runden(wert: float | None, stellen: int = 1) -> float | None:
    return None if wert is None else round(wert, stellen)


def fenster(datum: dt.date, start_h: int, ende_h: int, tz: dt.tzinfo) -> tuple[dt.datetime, dt.datetime]:
    """Messfenster der Nacht, die am ``datum`` endet. Liegt der Beginn nicht vor dem Ende (z. B. 23–5 Uhr), beginnt es am Vortag."""
    start_h, ende_h = int(start_h) % 24, int(ende_h) % 24
    ende = dt.datetime.combine(datum, dt.time(ende_h), tzinfo=tz)
    tag = datum if start_h < ende_h else datum - dt.timedelta(days=1)
    return dt.datetime.combine(tag, dt.time(start_h), tzinfo=tz), ende


def abschnitte(von: dt.datetime | float, bis: dt.datetime | float) -> list[int]:
    """Beginn aller vollständigen 5-Minuten-Abschnitte in [von, bis) als Unix-Zeit."""
    a = von.timestamp() if isinstance(von, dt.datetime) else float(von)
    e = bis.timestamp() if isinstance(bis, dt.datetime) else float(bis)
    erster = math.ceil(a / ABSCHNITT_S - 1e-9) * ABSCHNITT_S
    return list(range(int(erster), int(math.floor(e + 1e-6)) - ABSCHNITT_S + 1, ABSCHNITT_S))


# ---------------------------------------------------------------- Ruhezeiten


def sperrzeiten(zustaende: Zustaende, von: dt.datetime, bis: dt.datetime, nachlauf_min: float) -> list[tuple[float, float]]:
    """Zeiträume (Unix-Zeit), in denen ein Sperrsignal nicht „aus“ war – jeweils bis ``nachlauf_min`` nach dem Ausschalten."""
    t0, t1 = von.timestamp(), bis.timestamp()
    nachlauf = float(nachlauf_min) * 60
    sperren: list[tuple[float, float]] = []
    for punkte in zustaende.values():
        liste = sorted(punkte, key=lambda p: p[0])
        if not liste:
            sperren.append((t0 - nachlauf, t1 + nachlauf))
            continue
        if liste[0][0].timestamp() > t0:
            sperren.append((t0 - nachlauf, liste[0][0].timestamp() + nachlauf))
        for i, (seit, zustand) in enumerate(liste):
            a = seit.timestamp()
            e = liste[i + 1][0].timestamp() if i + 1 < len(liste) else max(t1, a)
            if str(zustand).lower() != "off" and e >= a:
                sperren.append((a, e + nachlauf))
    return sperren


def _gesperrt(t: int, sperren: list[tuple[float, float]]) -> bool:
    return any(a < t + ABSCHNITT_S and b > t for a, b in sperren)


def _verbraucher_laeuft(t: int, reihen: Reihen, ids: Sequence[str], schwelle_w: float) -> bool:
    for eid in ids:
        r = reihen.get(eid) or {}
        for nachbar in (t - ABSCHNITT_S, t, t + ABSCHNITT_S):
            w = r.get(nachbar)
            if w is not None and w > schwelle_w:
                return True
    return False


def ausreisser_entfernen(werte: list[tuple[int, float]]) -> tuple[list[tuple[int, float]], int]:
    if len(werte) < 4:
        return werte, 0
    lasten = [w for _, w in werte]
    med = median(lasten)
    mad = median([abs(x - med) for x in lasten])
    grenze = med + max(AUSREISSER_MIN_W, 4 * 1.4826 * mad)
    behalten = [(t, w) for t, w in werte if w <= grenze]
    return behalten, len(werte) - len(behalten)


# ---------------------------------------------------------------- eine Nacht


def nacht_auswerten(datum: dt.date, e: Einstellung, reihen: Reihen, zustaende: Zustaende, tz: dt.tzinfo) -> dict[str, Any]:
    von, bis = fenster(datum, e.fenster_start, e.fenster_ende, tz)
    alle = abschnitte(von, bis)
    signale = {eid: zustaende.get(eid, []) for eid in e.sperr_schalter}
    sperren = sperrzeiten(signale, von, bis, e.nachlauf_min)
    frei = [t for t in alle if not _gesperrt(t, sperren) and not _verbraucher_laeuft(t, reihen, e.sperr_verbraucher, e.schwelle_w)]
    nacht: dict[str, Any] = {
        "datum": datum.isoformat(),
        "von": von.isoformat(),
        "bis": bis.isoformat(),
        "fenster_minuten": len(alle) * 5,
        "ruhe_minuten": len(frei) * 5,
        "quellen": {},
    }
    for q in e.quellen:
        werte: list[tuple[int, float]] = []
        fehlend = negativ = 0
        for t in frei:
            bezug = [(reihen.get(eid) or {}).get(t) for eid in q.bezug]
            einsp = [(reihen.get(eid) or {}).get(t) for eid in q.einspeisung]
            if any(x is None for x in bezug + einsp):
                fehlend += 1
                continue
            wr = sum((reihen.get(eid) or {}).get(t) or 0.0 for eid in e.wechselrichter)
            last = sum(bezug) - sum(einsp) + wr  # type: ignore[arg-type]
            if last < 0:
                negativ += 1
                continue
            werte.append((t, last))
        werte, ausreisser = ausreisser_entfernen(werte)
        eintrag: dict[str, Any] = {
            "ids": list(q.ids),
            "minuten": len(werte) * 5,
            "fehlend_minuten": fehlend * 5,
            "negativ_minuten": negativ * 5,
            "ausreisser": ausreisser,
            "w": None,
        }
        if not werte or len(werte) * 5 < e.min_ruhe_min:
            if not frei:
                eintrag["grund"] = "keine_ruhe"
            elif fehlend >= len(frei):
                eintrag["grund"] = "keine_daten"
            else:
                eintrag["grund"] = "zu_wenig_ruhe"
        else:
            lasten = [w for _, w in werte]
            w = sum(lasten) / len(lasten)
            bekannt: dict[str, float] = {}
            for eid in e.bekannte:
                r = reihen.get(eid) or {}
                vorhanden = [r[t] for t, _ in werte if r.get(t) is not None]
                if len(vorhanden) * 2 >= len(werte):
                    bekannt[eid] = round(sum(vorhanden) / len(vorhanden), 1)
            summe = sum(bekannt.values())
            eintrag.update(
                w=round(w, 1),
                p10=round(quantil(lasten, 0.1), 1),
                median=round(median(lasten), 1),
                min=round(min(lasten), 1),
                max=round(max(lasten), 1),
                bekannt=bekannt,
                bekannt_summe=round(summe, 1),
                # Physik: das Haus kann nicht weniger brauchen als die einzeln gemessenen Geräte zusammen
                unstimmig=bool(bekannt) and summe > w + max(UNSTIMMIG_MIN_W, 0.1 * w),
            )
        nacht["quellen"][q.key] = eintrag
    return nacht


# ---------------------------------------------------------------- Quellenprüfung


def pruefen(
    bezug: Sequence[str],
    referenz: str | None,
    reihen: Reihen,
    bis: dt.datetime,
    max_abweichung: float,
    frueheste: dt.datetime | None = None,
) -> dict[str, Any]:
    """Vergleicht die Energie aus der Bezugsleistung mit dem Referenzzähler – nur über Abschnitte, in denen beide Werte haben."""
    if not referenz:
        return {"status": UNGEPRUEFT}
    ref = reihen.get(referenz) or {}
    if not ref:
        return {"status": UNENTSCHIEDEN, "grund": "referenz_ohne_daten"}
    quellen = [reihen.get(eid) or {} for eid in bezug]
    ende = bis.timestamp()
    grenze = frueheste.timestamp() if frueheste else None
    # Eine Quelle, die es erst seit kurzem gibt (z. B. Lesekopf gerade freigeschaltet), ab ihrem ersten Wert prüfen
    if quellen and all(quellen):
        erster = max(min(q) for q in quellen)
        grenze = erster if grenze is None else max(grenze, erster)
    ergebnis: dict[str, Any] | None = None
    for stunden in PRUEF_STUNDEN:
        start = ende - stunden * 3600
        am_anfang = grenze is not None and start <= grenze
        if am_anfang:
            start = grenze  # type: ignore[assignment]
        mit_ref = mit_beiden = 0
        e_quelle = e_ref = e_ref_alle = 0.0
        for t in abschnitte(start, ende):
            r = ref.get(t)
            if r is None:
                continue
            mit_ref += 1
            e_ref_alle += max(0.0, r)
            werte = [q.get(t) for q in quellen]
            if any(x is None for x in werte):
                continue
            mit_beiden += 1
            e_quelle += sum(max(0.0, x) for x in werte)  # type: ignore[arg-type]
            e_ref += max(0.0, r)
        abdeckung = mit_beiden / mit_ref if mit_ref else 0.0
        if mit_ref and abdeckung < MIN_ABDECKUNG:
            if ergebnis is None:
                # schon im kürzesten Zeitraum fehlen die Werte der Quelle
                return {"status": KEINE_DATEN, "stunden": round((ende - start) / 3600), "abdeckung": round(abdeckung, 3),
                        "referenz_kwh": round(e_ref_alle * KWH_JE_W_ABSCHNITT, 2)}
            break  # weiter zurück fehlen Werte (z. B. Entität erst seit kurzem aktiv): beim letzten Zeitraum bleiben
        ergebnis = {
            "status": UNENTSCHIEDEN,
            "stunden": round((ende - start) / 3600),
            "quelle_kwh": round(e_quelle * KWH_JE_W_ABSCHNITT, 2),
            "referenz_kwh": round(e_ref * KWH_JE_W_ABSCHNITT, 2),
            "abdeckung": round(abdeckung, 3),
            "abweichung": None,
        }
        if ergebnis["referenz_kwh"] >= MIN_REFERENZ_KWH or am_anfang:
            break
    if ergebnis is None or ergebnis["referenz_kwh"] < MIN_REFERENZ_KWH:
        return {**(ergebnis or {}), "status": UNENTSCHIEDEN, "grund": "zu_wenig_netzbezug"}
    e_quelle, e_ref = ergebnis["quelle_kwh"], ergebnis["referenz_kwh"]
    abweichung = e_quelle / e_ref - 1
    ergebnis["abweichung"] = round(abweichung, 4)
    if e_quelle < KEINE_LEISTUNG_ANTEIL * e_ref:
        ergebnis["status"] = KEINE_LEISTUNG
    elif abs(abweichung) <= max_abweichung + REFERENZ_AUFLOESUNG_KWH / e_ref:
        ergebnis["status"] = OK
    else:
        ergebnis["status"] = ABWEICHUNG
    return ergebnis


# ---------------------------------------------------------------- Gesamtwert


def _datum(text: str) -> dt.date:
    return dt.date.fromisoformat(text)


def wirksamer_status(naechte: Sequence[dict[str, Any]], key: str, datum: dt.date) -> str:
    """Prüfstatus einer Nacht; bei „unentschieden“ zählt die nächstgelegene entschiedene Prüfung derselben Quelle (± 14 Tage)."""
    eigene = None
    kandidaten: list[tuple[int, str]] = []
    for n in naechte:
        p = ((n.get("quellen") or {}).get(key) or {}).get("pruefung") or {}
        s = p.get("status")
        if not s:
            continue
        abstand = abs((_datum(n["datum"]) - datum).days)
        if abstand == 0:
            eigene = s
        if s not in (UNENTSCHIEDEN, UNGEPRUEFT) and abstand <= 14:
            kandidaten.append((abstand, s))
    if eigene and eigene != UNENTSCHIEDEN:
        return eigene
    if kandidaten:
        return min(kandidaten)[1]
    return UNGEPRUEFT


def zusammenfassen(
    naechte: Sequence[dict[str, Any]],
    e: Einstellung,
    heute: dt.date,
    aktuell: dict[str, dict[str, Any]],
    max_alter_tage: int = 21,
) -> dict[str, Any]:
    """Gesamtwert aus den gespeicherten Nächten: erste Quelle, die aktuell nicht durchfällt und genug gültige Nächte hat."""
    sortiert = sorted((n for n in naechte if n.get("datum")), key=lambda n: n["datum"], reverse=True)
    kandidaten: dict[str, list[dict[str, Any]]] = {}
    gewaehlt: Quelle | None = None
    for q in e.quellen:
        if (aktuell.get(q.key) or {}).get("status") in SCHLECHT:
            continue
        liste = []
        for n in sortiert:
            datum = _datum(n["datum"])
            if (heute - datum).days > max_alter_tage:
                break
            eintrag = (n.get("quellen") or {}).get(q.key) or {}
            if eintrag.get("w") is None or eintrag.get("unstimmig") or list(eintrag.get("ids") or q.ids) != list(q.ids):
                continue
            status = wirksamer_status(sortiert, q.key, datum)
            if status in (OK, UNGEPRUEFT):
                liste.append({**eintrag, "datum": n["datum"], "status": status})
        kandidaten[q.key] = liste
        if len(liste[: e.naechte]) >= e.min_naechte and gewaehlt is None:
            gewaehlt = q
    ergebnis: dict[str, Any] = {
        "wert_w": None,
        "quelle": None,
        "quelle_name": None,
        "naechte_genutzt": 0,
        "pruefung": aktuell,
    }
    if gewaehlt:
        verwendet = kandidaten[gewaehlt.key][: e.naechte]
        wert = median([v["w"] for v in verwendet])
        ergebnis.update(
            wert_w=round(wert, 1),
            quelle=gewaehlt.key,
            quelle_name=gewaehlt.name,
            naechte_genutzt=len(verwendet),
            von=verwendet[-1]["datum"],
            bis=verwendet[0]["datum"],
            qualitaet="gut" if all(v["status"] == OK for v in verwendet) else "ungeprueft",
        )
        # Vorher: Nächte 8–35 Tage zurück, gleiche Quelle, für die Veränderung
        vorher = []
        for n in sortiert:
            alter = (heute - _datum(n["datum"])).days
            eintrag = (n.get("quellen") or {}).get(gewaehlt.key) or {}
            if 8 <= alter <= 35 and eintrag.get("w") is not None and not eintrag.get("unstimmig") \
                    and wirksamer_status(sortiert, gewaehlt.key, _datum(n["datum"])) in (OK, UNGEPRUEFT):
                vorher.append(eintrag["w"])
        if len(vorher) >= e.min_naechte:
            ergebnis["vorher_w"] = round(median(vorher), 1)
            ergebnis["veraenderung_w"] = round(wert - median(vorher), 1)
        # Bekannte Dauerverbraucher: Mittel über die verwendeten Nächte
        bekannt: dict[str, list[float]] = {}
        for v in verwendet:
            for eid, w in (v.get("bekannt") or {}).items():
                bekannt.setdefault(eid, []).append(w)
        mittelwerte = {eid: round(sum(ws) / len(ws), 1) for eid, ws in bekannt.items()}
        ergebnis["bekannt"] = mittelwerte
        if mittelwerte:
            ergebnis["bekannt_summe_w"] = round(sum(mittelwerte.values()), 1)
            ergebnis["unbekannt_w"] = round(wert - sum(mittelwerte.values()), 1)
        ergebnis["jahresverbrauch_kwh"] = round(wert * 8.76, 0)
        if e.strompreis is not None:
            ergebnis["kosten_jahr_eur"] = round(wert * 8.76 * e.strompreis, 0)
    else:
        ergebnis["qualitaet"] = _qualitaet_ohne_wert(sortiert, e, aktuell, kandidaten)
    ergebnis["hinweis"] = hinweis(ergebnis, e)
    # letzte Nacht und Verlauf für die Anzeige: gewählte Quelle, sonst die erste
    zeige = gewaehlt or (e.quellen[0] if e.quellen else None)
    verlauf = []
    for n in sortiert[:30]:
        eintrag = ((n.get("quellen") or {}).get(zeige.key) if zeige else None) or {}
        verlauf.append({
            "datum": n["datum"],
            "w": eintrag.get("w"),
            # was jede Quelle in dieser Nacht gemessen hat – auch eine unplausible, zum Vergleich
            "quellen": {q.name: ((n.get("quellen") or {}).get(q.key) or {}).get("w") for q in e.quellen},
            "minuten": eintrag.get("minuten", 0),
            "ruhe_minuten": n.get("ruhe_minuten", 0),
            "status": wirksamer_status(sortiert, zeige.key, _datum(n["datum"])) if zeige else None,
            **({"grund": eintrag["grund"]} if eintrag.get("grund") else {}),
            **({"unstimmig": True} if eintrag.get("unstimmig") else {}),
        })
    ergebnis["verlauf"] = verlauf
    ergebnis["letzte_nacht"] = verlauf[0] if verlauf else None
    return ergebnis


def _qualitaet_ohne_wert(
    sortiert: Sequence[dict[str, Any]], e: Einstellung, aktuell: dict[str, dict[str, Any]], kandidaten: dict[str, list[Any]]
) -> str:
    if not sortiert:
        return "ausstehend"
    erste = e.quellen[0].key if e.quellen else None
    status = (aktuell.get(erste) or {}).get("status") if erste else None
    if status == KEINE_DATEN:
        return "keine_daten"
    if status == KEINE_LEISTUNG:
        return "keine_leistung"
    if status == ABWEICHUNG:
        return "unplausibel"
    if erste:
        eintraege = [((n.get("quellen") or {}).get(erste) or {}) for n in sortiert[: e.naechte]]
        mit_wert = [x for x in eintraege if x.get("w") is not None]
        if mit_wert and sum(1 for x in mit_wert if x.get("unstimmig")) * 2 > len(mit_wert):
            return "unplausibel"
    return "wenig_daten"


def _prozent(anteil: float | None) -> str:
    if anteil is None:
        return "?"
    return f"{anteil * 100:+.0f} %".replace("-", "−")


def _kwh(wert: float | None) -> str:
    return "?" if wert is None else f"{wert:.0f}".replace(".", ",")


def quellen_text(q: Quelle, p: dict[str, Any]) -> str | None:
    s = p.get("status")
    if s == ABWEICHUNG:
        return (f"{q.name} weicht um {_prozent(p.get('abweichung'))} vom Referenzzähler ab "
                f"({_kwh(p.get('quelle_kwh'))} statt {_kwh(p.get('referenz_kwh'))} kWh in {p.get('stunden')} h). "
                "Meist ist ein Stromwandler falsch angeschlossen (falsche Phase oder verkehrt herum).")
    if s == KEINE_LEISTUNG:
        return (f"{q.name} meldet fast keine Leistung, obwohl der Referenzzähler {_kwh(p.get('referenz_kwh'))} kWh "
                f"gezählt hat. Bei einem Lesekopf am Stromzähler fehlt meist die PIN-Freischaltung "
                "(am Zähler „PIN oFF“ und „InF on“), erst dann sendet er die Momentanleistung.")
    if s == KEINE_DATEN:
        return (f"{q.name} liefert keine Werte. Ist die Entität aktiviert und erreichbar? Bei einem Lesekopf am "
                "Stromzähler fehlt meist die PIN-Freischaltung (am Zähler „PIN oFF“ und „InF on“) – ohne sie sendet "
                "der Zähler keine Momentanleistung.")
    return None


def hinweis(ergebnis: dict[str, Any], e: Einstellung) -> str:
    teile: list[str] = []
    q = ergebnis.get("qualitaet")
    fenster_text = f"{e.fenster_start}–{e.fenster_ende} Uhr"
    if ergebnis.get("wert_w") is not None:
        teile.append(
            f"Median aus {ergebnis['naechte_genutzt']} Nächten ({ergebnis.get('quelle_name')}), je Nacht der Mittelwert "
            f"der ruhigen 5-Minuten-Werte zwischen {fenster_text}."
        )
        if q == "ungeprueft":
            teile.append("Die Quelle ist nicht gegen einen Referenzzähler geprüft.")
    elif q == "ausstehend":
        teile.append("Noch keine Nacht ausgewertet.")
    elif q == "wenig_daten":
        teile.append(
            f"Noch zu wenig gültige Nächte (nötig: {e.min_naechte}). Gezählt wird eine Nacht, wenn zwischen {fenster_text} "
            f"mindestens {e.min_ruhe_min:.0f} Minuten Ruhe herrschen (Wärmepumpe, Wallbox und große Geräte aus)."
        )
    for quelle in e.quellen:
        p = (ergebnis.get("pruefung") or {}).get(quelle.key) or {}
        text = quellen_text(quelle, p)
        if text and (ergebnis.get("quelle") != quelle.key):
            teile.append(text)
    if q == "unplausibel" and not any(
        ((ergebnis.get("pruefung") or {}).get(x.key) or {}).get("status") == ABWEICHUNG for x in e.quellen
    ):
        teile.append("Die Hauslast lag öfter unter der Summe der einzeln gemessenen Geräte – die Messquelle stimmt so nicht.")
    return " ".join(teile)
