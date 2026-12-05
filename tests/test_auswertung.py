"""Auswertung ohne Home Assistant: Messfenster, Ruhezeiten, Mittel je Nacht, Quellenprüfung und Gesamtwert."""

from __future__ import annotations

import datetime as dt

import pytest
import testdaten as T
from pebs_grundlast import auswertung as A

JETZT = dt.datetime(2026, 12, 5, 17, 47, tzinfo=T.TZ)
NACHT = dt.date(2026, 12, 5)


def _einstellung(**weitere) -> A.Einstellung:
    werte = dict(
        quellen=[A.Quelle("quelle1", "FRITZ Leistung", (T.Q1,)), A.Quelle("quelle2", "Fronius", (T.Q2,), (T.Q2E,))],
        wechselrichter=[T.WR],
        referenz=T.REF,
        sperr_schalter=[T.VERDICHTER],
        nachlauf_min=10,
        sperr_verbraucher=[T.WP, T.WALLBOX],
        schwelle_w=50,
        bekannte=[T.KUEHL, T.NAS],
        strompreis=0.3725,
    )
    werte.update(weitere)
    return A.Einstellung(**werte)


def _zustaende(haus: T.Haus) -> A.Zustaende:
    return {eid: list(w) for eid, w in haus.wechsel.items()}


def test_fenster_und_abschnitte():
    von, bis = A.fenster(NACHT, 0, 5, T.TZ)
    assert (von.hour, bis.hour, von.date(), bis.date()) == (0, 5, NACHT, NACHT)
    von, bis = A.fenster(NACHT, 23, 5, T.TZ)
    assert von == dt.datetime(2026, 12, 4, 23, 0, tzinfo=T.TZ) and bis == dt.datetime(2026, 12, 5, 5, 0, tzinfo=T.TZ)
    a = dt.datetime(2026, 12, 5, 0, 2, tzinfo=T.TZ)
    e = dt.datetime(2026, 12, 5, 0, 20, tzinfo=T.TZ)
    assert [dt.datetime.fromtimestamp(t, T.TZ).minute for t in A.abschnitte(a, e)] == [5, 10, 15]
    assert len(A.abschnitte(*A.fenster(NACHT, 0, 5, T.TZ))) == 60


def test_nacht_nur_ruhige_zeiten_mittel_mit_kuehlschrank():
    haus = T.bauen(JETZT)
    nacht = A.nacht_auswerten(NACHT, _einstellung(), T.reihen(haus), _zustaende(haus), T.TZ)
    soll, minuten = T.erwartet_nacht(NACHT)
    q1 = nacht["quellen"]["quelle1"]
    assert q1["minuten"] == minuten == 65
    assert q1["w"] == pytest.approx(soll, abs=0.1)
    assert q1["bekannt"][T.KUEHL] == pytest.approx(soll - 300, abs=0.1) and q1["bekannt"][T.NAS] == 20
    assert not q1["unstimmig"]
    # Quelle 2 misst nur 55 % – die Nacht selbst merkt das nicht, erst die Quellenprüfung
    assert nacht["quellen"]["quelle2"]["w"] == pytest.approx(soll * 0.55, abs=0.1)


def test_ausreisser_fallen_weg():
    haus = T.bauen(JETZT)
    r = T.reihen(haus)
    spitze = int(dt.datetime(2026, 12, 5, 2, 0, tzinfo=T.TZ).timestamp())
    r[T.Q1][spitze] += 2200  # Wasserkocher
    nacht = A.nacht_auswerten(NACHT, _einstellung(), r, _zustaende(haus), T.TZ)
    q1 = nacht["quellen"]["quelle1"]
    assert q1["ausreisser"] == 1 and q1["minuten"] == 60
    assert q1["w"] < 420


def test_grosser_verbraucher_sperrt_auch_die_nachbarn():
    haus = T.bauen(JETZT)
    r = T.reihen(haus)
    t = int(dt.datetime(2026, 12, 5, 2, 0, tzinfo=T.TZ).timestamp())
    r[T.WALLBOX][t] = 3500.0
    nacht = A.nacht_auswerten(NACHT, _einstellung(), r, _zustaende(haus), T.TZ)
    assert nacht["quellen"]["quelle1"]["minuten"] == 65 - 15


def test_ohne_verlauf_oder_unbekannt_wird_nicht_gemessen():
    haus = T.bauen(JETZT)
    nacht = A.nacht_auswerten(NACHT, _einstellung(), T.reihen(haus), {}, T.TZ)
    assert nacht["ruhe_minuten"] == 0 and nacht["quellen"]["quelle1"]["grund"] == "keine_ruhe"
    beginn = dt.datetime(2026, 12, 4, 20, 0, tzinfo=T.TZ)
    zust = {T.VERDICHTER: [(beginn, "off"), (dt.datetime(2026, 12, 5, 1, 50, tzinfo=T.TZ), "unavailable"),
                           (dt.datetime(2026, 12, 5, 2, 30, tzinfo=T.TZ), "off")]}
    nacht = A.nacht_auswerten(NACHT, _einstellung(sperr_verbraucher=[]), T.reihen(haus), zust, T.TZ)
    # 0–5 Uhr ohne 1:50–2:40 (40 min + 10 min Nachlauf)
    assert nacht["ruhe_minuten"] == 300 - 50


def test_wp_laeuft_die_ganze_nacht():
    haus = T.bauen(JETZT, wp_immer_an_ab=NACHT)
    nacht = A.nacht_auswerten(NACHT, _einstellung(), T.reihen(haus), _zustaende(haus), T.TZ)
    assert nacht["quellen"]["quelle1"]["w"] is None and nacht["quellen"]["quelle1"]["grund"] == "keine_ruhe"


def test_fehlende_messwerte():
    haus = T.bauen(JETZT, f1=None)
    nacht = A.nacht_auswerten(NACHT, _einstellung(), T.reihen(haus), _zustaende(haus), T.TZ)
    assert nacht["quellen"]["quelle1"]["grund"] == "keine_daten"


def test_bekannte_geraete_ueber_hauslast_ist_unstimmig():
    haus = T.bauen(JETZT)
    r = T.reihen(haus)
    for t in r[T.NAS]:
        r[T.NAS][t] = 600.0
    nacht = A.nacht_auswerten(NACHT, _einstellung(), r, _zustaende(haus), T.TZ)
    assert nacht["quellen"]["quelle1"]["unstimmig"]


@pytest.mark.parametrize(
    ("f1", "status"),
    [(1.0, A.OK), (1.03, A.OK), (0.55, A.ABWEICHUNG), (1.2, A.ABWEICHUNG), (0.0, A.KEINE_LEISTUNG), (None, A.KEINE_DATEN)],
)
def test_quellenpruefung(f1, status):
    haus = T.bauen(JETZT, f1=f1)
    p = A.pruefen((T.Q1,), T.REF, T.reihen(haus), JETZT, 0.05)
    assert p["status"] == status
    if status == A.ABWEICHUNG and f1 == 0.55:
        assert p["abweichung"] == pytest.approx(-0.45, abs=0.02) and p["stunden"] == 24


def test_quellenpruefung_ohne_referenz_und_bei_wenig_netzbezug():
    haus = T.bauen(JETZT, grund=50, kuehl=0, wp_last=0, wallbox=False)
    r = T.reihen(haus)
    assert A.pruefen((T.Q1,), None, r, JETZT, 0.05)["status"] == A.UNGEPRUEFT
    p = A.pruefen((T.Q1,), T.REF, r, JETZT, 0.05)
    # 50 W über 7 Tage = 8,4 kWh – zu wenig für ein Urteil
    assert p["status"] == A.UNENTSCHIEDEN and p["stunden"] == 168


def test_quellenpruefung_ab_dem_ersten_wert_einer_neuen_quelle():
    haus = T.bauen(JETZT, grund=200, kuehl=0, wp_last=0, wallbox=False)
    r = T.reihen(haus)
    seit = JETZT.timestamp() - 30 * 3600  # Entität erst seit 30 Stunden aktiv
    r[T.Q1] = {t: w for t, w in r[T.Q1].items() if t >= seit}
    p = A.pruefen((T.Q1,), T.REF, r, JETZT, 0.05)
    # 200 W: 30 h = 6 kWh reicht nicht für ein Urteil – aber geprüft wird nur ab dem ersten Wert, nicht „keine Daten“
    assert p["status"] == A.UNENTSCHIEDEN and p["stunden"] == 30
    # frisch freigeschalteter Lesekopf im Winter (Wärmepumpe läuft): nach 10 Stunden genug Netzbezug für ein Urteil
    haus = T.bauen(JETZT)
    r = T.reihen(haus)
    seit = JETZT.timestamp() - 10 * 3600
    r[T.Q1] = {t: w for t, w in r[T.Q1].items() if t >= seit}
    p = A.pruefen((T.Q1,), T.REF, r, JETZT, 0.05)
    assert p["status"] == A.OK and p["stunden"] == 10 and p["referenz_kwh"] >= 20


def test_quelle_faellt_aus_bleibt_keine_daten():
    haus = T.bauen(JETZT)
    r = T.reihen(haus)
    bis = JETZT.timestamp() - 10 * 3600  # seit 10 Stunden keine Werte mehr
    r[T.Q1] = {t: w for t, w in r[T.Q1].items() if t < bis}
    p = A.pruefen((T.Q1,), T.REF, r, JETZT, 0.05)
    assert p["status"] == A.KEINE_DATEN and p["referenz_kwh"] > 20


def _naechte(haus: T.Haus, e: A.Einstellung, tage: int = 9) -> list[dict]:
    r = T.reihen(haus)
    zust = _zustaende(haus)
    ergebnis = []
    for k in range(tage, -1, -1):
        datum = NACHT - dt.timedelta(days=k)
        n = A.nacht_auswerten(datum, e, r, zust, T.TZ)
        _, bis = A.fenster(datum, e.fenster_start, e.fenster_ende, T.TZ)
        for q in e.quellen:
            n["quellen"][q.key]["pruefung"] = A.pruefen(q.bezug, e.referenz, r, bis, e.max_abweichung,
                                                        frueheste=JETZT - dt.timedelta(days=11))
        ergebnis.append(n)
    return ergebnis


def _aktuell(haus: T.Haus, e: A.Einstellung) -> dict:
    r = T.reihen(haus)
    return {q.key: A.pruefen(q.bezug, e.referenz, r, JETZT, e.max_abweichung) for q in e.quellen}


def test_gesamtwert_aus_plausibler_quelle():
    haus = T.bauen(JETZT, f1=1.0, f2=0.55)
    e = _einstellung()
    erg = A.zusammenfassen(_naechte(haus, e), e, NACHT, _aktuell(haus, e))
    soll = A.median([T.erwartet_nacht(NACHT - dt.timedelta(days=k))[0] for k in range(7)])
    assert erg["quelle"] == "quelle1" and erg["qualitaet"] == "gut" and erg["naechte_genutzt"] == 7
    assert erg["wert_w"] == pytest.approx(soll, abs=0.2)
    assert erg["jahresverbrauch_kwh"] == round(erg["wert_w"] * 8.76)
    assert erg["kosten_jahr_eur"] == round(erg["wert_w"] * 8.76 * 0.3725)
    assert erg["unbekannt_w"] == pytest.approx(erg["wert_w"] - erg["bekannt_summe_w"], abs=0.2)
    assert "Fronius weicht um −45 %" in erg["hinweis"]
    assert erg["letzte_nacht"]["datum"] == "2026-12-05" and erg["letzte_nacht"]["status"] == A.OK


def test_zweite_quelle_springt_ein():
    haus = T.bauen(JETZT, f1=None, f2=1.0)
    e = _einstellung()
    erg = A.zusammenfassen(_naechte(haus, e), e, NACHT, _aktuell(haus, e))
    assert erg["quelle"] == "quelle2" and erg["qualitaet"] == "gut"
    assert "FRITZ Leistung liefert keine Werte" in erg["hinweis"]


@pytest.mark.parametrize(("f1", "qualitaet", "text"), [
    (0.0, "keine_leistung", "PIN"),
    (0.55, "unplausibel", "Stromwandler"),
    (None, "keine_daten", "keine Werte"),
])
def test_ohne_plausible_quelle_kein_wert(f1, qualitaet, text):
    haus = T.bauen(JETZT, f1=f1, f2=0.55)
    e = _einstellung()
    erg = A.zusammenfassen(_naechte(haus, e), e, NACHT, _aktuell(haus, e))
    assert erg["wert_w"] is None and erg["qualitaet"] == qualitaet
    assert text in erg["hinweis"] and "Fronius weicht" in erg["hinweis"]
    assert erg["letzte_nacht"]["status"] in A.SCHLECHT
    # der Verlauf zeigt trotzdem, was jede Quelle gemessen hätte
    soll = T.erwartet_nacht(NACHT)[0]
    assert erg["letzte_nacht"]["quellen"]["Fronius"] == pytest.approx(soll * 0.55, abs=0.2)


def test_wenig_daten_und_ausstehend():
    haus = T.bauen(JETZT)
    e = _einstellung(quellen=[A.Quelle("quelle1", "FRITZ", (T.Q1,))])
    zwei = _naechte(haus, e, tage=1)
    erg = A.zusammenfassen(zwei, e, NACHT, _aktuell(haus, e))
    assert erg["wert_w"] is None and erg["qualitaet"] == "wenig_daten" and "nötig: 3" in erg["hinweis"]
    assert A.zusammenfassen([], e, NACHT, {})["qualitaet"] == "ausstehend"


def test_veraenderung_gegen_vorher():
    e = _einstellung(quellen=[A.Quelle("quelle1", "FRITZ", (T.Q1,))])
    naechte = []
    for k in range(0, 30):
        datum = NACHT - dt.timedelta(days=k)
        naechte.append({"datum": datum.isoformat(), "quellen": {"quelle1": {
            "w": 300.0 if k < 7 else 250.0, "minuten": 60, "ids": [T.Q1], "pruefung": {"status": A.OK}}}})
    erg = A.zusammenfassen(naechte, e, NACHT, {"quelle1": {"status": A.OK}})
    assert erg["wert_w"] == 300 and erg["vorher_w"] == 250 and erg["veraenderung_w"] == 50


def test_unentschiedene_nacht_nimmt_naechste_entschiedene_pruefung():
    n = [
        {"datum": "2026-12-05", "quellen": {"q": {"pruefung": {"status": A.UNENTSCHIEDEN}}}},
        {"datum": "2026-12-03", "quellen": {"q": {"pruefung": {"status": A.ABWEICHUNG}}}},
        {"datum": "2026-11-30", "quellen": {"q": {"pruefung": {"status": A.OK}}}},
    ]
    assert A.wirksamer_status(n, "q", dt.date(2026, 12, 5)) == A.ABWEICHUNG
    assert A.wirksamer_status(n[:1], "q", dt.date(2026, 12, 5)) == A.UNGEPRUEFT


def test_andere_entitaet_zaehlt_nicht():
    """Wird die Quelle in den Optionen getauscht, gelten ihre alten Nächte nicht mehr."""
    e = _einstellung(quellen=[A.Quelle("quelle1", "Neu", ("sensor.neu",))])
    naechte = [{"datum": (NACHT - dt.timedelta(days=k)).isoformat(), "quellen": {"quelle1": {
        "w": 300.0, "minuten": 60, "ids": [T.Q1], "pruefung": {"status": A.OK}}}} for k in range(5)]
    erg = A.zusammenfassen(naechte, e, NACHT, {"quelle1": {"status": A.OK}})
    assert erg["wert_w"] is None
