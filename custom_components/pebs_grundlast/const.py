"""Konstanten, Einstellungsfelder und Standardwerte."""

from __future__ import annotations

from dataclasses import dataclass

DOMAIN = "pebs_grundlast"
NAME = "peBs Grundlast"
GERAET = "Grundlast"
VERSION = "1.0.5"
REPO = "https://github.com/bryce2071/peBs-ha-grundlastberechnung"

SIGNAL_NEU = f"{DOMAIN}_neu"
SPEICHER_VERSION = 1
START_VERZOEGERUNG_S = 60
# So viele Tage Verlauf und 5-Minuten-Statistik hält der Recorder üblicherweise (purge_keep_days)
RUECKBLICK_TAGE = 10
# Gespeicherte Nachtwerte (für Vorher-Vergleich und Verlauf)
MAX_NAECHTE_GESPEICHERT = 400
# Ausgewertet wird alle 6 Stunden, das erste Mal 20 Minuten nach dem Ende des Messfensters
TAKT_STUNDEN = 6
TAKT_MINUTE = 20

DIENST_AUSWERTEN = "auswerten"

# ---------------------------------------------------------------- Einstellungen

Q1_BEZUG = "quelle1_bezug"
Q1_EINSPEISUNG = "quelle1_einspeisung"
Q2_BEZUG = "quelle2_bezug"
Q2_EINSPEISUNG = "quelle2_einspeisung"
WECHSELRICHTER = "wechselrichter"
REFERENZ = "referenz_bezug"
SPERR_SCHALTER = "sperr_schalter"
NACHLAUF = "nachlauf_min"
SPERR_VERBRAUCHER = "sperr_verbraucher"
SCHWELLE = "schwelle_w"
FENSTER_START = "fenster_start"
FENSTER_ENDE = "fenster_ende"
MIN_RUHE = "min_ruhe_min"
NAECHTE = "naechte"
MIN_NAECHTE = "min_naechte"
MAX_ABWEICHUNG = "max_abweichung"
STROMPREIS = "strompreis"
STROMPREIS_ENTITAET = "strompreis_entitaet"
BEKANNTE = "bekannte_geraete"

QUELLEN = (("quelle1", Q1_BEZUG, Q1_EINSPEISUNG), ("quelle2", Q2_BEZUG, Q2_EINSPEISUNG))


@dataclass(frozen=True)
class Feld:
    key: str
    art: str  # entitaet, entitaeten, zahl
    domain: tuple[str, ...] = ("sensor",)
    geraeteklasse: tuple[str, ...] = ()
    standard: float | None = None
    min: float | None = None
    max: float | None = None
    schritt: float | None = None
    einheit: str | None = None
    pflicht: bool = False


LEISTUNG = ("power",)
LEISTUNG_ENERGIE = ("power", "energy")

FELDER: dict[str, Feld] = {
    f.key: f
    for f in (
        Feld(Q1_BEZUG, "entitaet", geraeteklasse=LEISTUNG, pflicht=True),
        Feld(Q1_EINSPEISUNG, "entitaet", geraeteklasse=LEISTUNG),
        Feld(Q2_BEZUG, "entitaet", geraeteklasse=LEISTUNG),
        Feld(Q2_EINSPEISUNG, "entitaet", geraeteklasse=LEISTUNG),
        Feld(WECHSELRICHTER, "entitaeten", geraeteklasse=LEISTUNG),
        Feld(REFERENZ, "entitaet", geraeteklasse=("energy",)),
        Feld(SPERR_SCHALTER, "entitaeten", domain=("binary_sensor", "switch", "input_boolean")),
        Feld(NACHLAUF, "zahl", standard=10, min=0, max=120, schritt=1, einheit="min"),
        Feld(SPERR_VERBRAUCHER, "entitaeten", geraeteklasse=LEISTUNG_ENERGIE),
        Feld(SCHWELLE, "zahl", standard=50, min=5, max=5000, schritt=5, einheit="W"),
        Feld(FENSTER_START, "zahl", standard=0, min=0, max=23, schritt=1, einheit="Uhr"),
        Feld(FENSTER_ENDE, "zahl", standard=5, min=1, max=23, schritt=1, einheit="Uhr"),
        Feld(MIN_RUHE, "zahl", standard=30, min=10, max=600, schritt=5, einheit="min"),
        Feld(NAECHTE, "zahl", standard=7, min=1, max=60, schritt=1),
        Feld(MIN_NAECHTE, "zahl", standard=3, min=1, max=30, schritt=1),
        Feld(MAX_ABWEICHUNG, "zahl", standard=5, min=1, max=50, schritt=0.5, einheit="%"),
        Feld(STROMPREIS_ENTITAET, "entitaet", domain=("sensor", "input_number", "number")),
        Feld(STROMPREIS, "zahl", standard=0.35, min=0, max=5, schritt=0.001, einheit="€/kWh"),
        Feld(BEKANNTE, "entitaeten", geraeteklasse=LEISTUNG_ENERGIE),
    )
}

ABSCHNITTE: dict[str, tuple[Feld, ...]] = {
    "quellen": tuple(FELDER[k] for k in (Q1_BEZUG, Q1_EINSPEISUNG, Q2_BEZUG, Q2_EINSPEISUNG, WECHSELRICHTER, REFERENZ)),
    "ruhe": tuple(FELDER[k] for k in (SPERR_SCHALTER, NACHLAUF, SPERR_VERBRAUCHER, SCHWELLE)),
    "auswertung": tuple(
        FELDER[k]
        for k in (FENSTER_START, FENSTER_ENDE, MIN_RUHE, NAECHTE, MIN_NAECHTE, MAX_ABWEICHUNG, STROMPREIS_ENTITAET,
                  STROMPREIS, BEKANNTE)
    ),
}

STANDARD: dict[str, object] = {
    k: ([] if f.art == "entitaeten" else ("" if f.art == "entitaet" else f.standard)) for k, f in FELDER.items()
}
