"""Einrichtung, Optionen, Ablauf und Entitäten mit Home-Assistant-Attrappen."""

from __future__ import annotations

import datetime as dt
import importlib.util
import sys

import ha_attrappe
import pytest
import testdaten as T
from pebs_grundlast import config_flow, const, datenquellen, koordinator, sensor

OPTIONEN = {
    const.Q1_BEZUG: T.Q1,
    const.Q1_EINSPEISUNG: "",
    const.Q2_BEZUG: T.Q2,
    const.Q2_EINSPEISUNG: T.Q2E,
    const.WECHSELRICHTER: [T.WR],
    const.REFERENZ: T.REF,
    const.SPERR_SCHALTER: [T.VERDICHTER],
    const.NACHLAUF: 10,
    const.SPERR_VERBRAUCHER: [T.WP, T.WALLBOX],
    const.SCHWELLE: 50,
    const.FENSTER_START: 0,
    const.FENSTER_ENDE: 5,
    const.MIN_RUHE: 30,
    const.NAECHTE: 7,
    const.MIN_NAECHTE: 3,
    const.MAX_ABWEICHUNG: 5,
    const.STROMPREIS_ENTITAET: "input_number.strompreis_bezug",
    const.STROMPREIS: 0.35,
    const.BEKANNTE: [T.KUEHL, T.NAS],
}


def _init_modul():
    if "pebs_grundlast._init_test" in sys.modules:
        return sys.modules["pebs_grundlast._init_test"]
    pfad = T.__file__.replace("tests/testdaten.py", "custom_components/pebs_grundlast/__init__.py")
    spec = importlib.util.spec_from_file_location("pebs_grundlast._init_test", pfad)
    modul = importlib.util.module_from_spec(spec)
    modul.__package__ = "pebs_grundlast"
    sys.modules[spec.name] = modul
    spec.loader.exec_module(modul)
    return modul


def _hass(haus: T.Haus | None) -> ha_attrappe.FakeHass:
    hass = ha_attrappe.FakeHass()
    for eid, name in {T.Q1: "FRITZ!Smart Energy Leistung", T.Q2: "Fronius Netzbezug", T.KUEHL: "Kühlschrank", T.NAS: "NAS"}.items():
        hass.states.setzen(eid, "0", {"friendly_name": name})
    hass.states.setzen("input_number.strompreis_bezug", "0.3725", {})
    ha_attrappe.RECORDER["aufrufe"] = []
    ha_attrappe.RECORDER["statistik"] = haus.statistik if haus else None
    ha_attrappe.RECORDER["verlauf"] = haus.verlauf if haus else None
    ha_attrappe.Store.gespeichert.clear()
    return hass


async def _lauf(haus: T.Haus | None, **optionen) -> koordinator.Grundlast:
    hass = _hass(haus)
    entry = ha_attrappe.ConfigEntry(options={**OPTIONEN, **optionen})
    g = koordinator.Grundlast(hass, entry)
    entry.runtime_data = g
    await g.async_auswerten("Test")
    return g


def test_alle_module_laden():
    modul = _init_modul()
    assert [str(p) for p in modul.PLATFORMS] == ["sensor", "button"]
    import pebs_grundlast.button  # noqa: F401
    import pebs_grundlast.diagnostics  # noqa: F401


async def test_dienst_wird_registriert():
    hass = ha_attrappe.FakeHass()
    assert await _init_modul().async_setup(hass, {})
    assert (const.DOMAIN, const.DIENST_AUSWERTEN) in hass.services.registriert


async def test_einrichtung_in_drei_schritten():
    flow = config_flow.GrundlastConfigFlow()
    flow.hass = ha_attrappe.FakeHass()
    flow.vorhandene = []
    form = await flow.async_step_user()
    assert form["step_id"] == "quellen" and const.Q1_BEZUG in form["data_schema"].felder
    form = await flow.async_step_quellen({const.WECHSELRICHTER: [T.WR]})
    assert form["type"] == "form" and form["errors"] == {const.Q1_BEZUG: "quelle_fehlt"}
    form = await flow.async_step_quellen({const.Q1_BEZUG: T.Q1, const.REFERENZ: T.REF, const.WECHSELRICHTER: [T.WR]})
    assert form["step_id"] == "ruhe"
    form = await flow.async_step_ruhe({const.SPERR_SCHALTER: [T.VERDICHTER], const.NACHLAUF: 10.0,
                                       const.SPERR_VERBRAUCHER: [T.WP], const.SCHWELLE: 50.0})
    assert form["step_id"] == "auswertung"
    form = await flow.async_step_auswertung({const.FENSTER_START: 5, const.FENSTER_ENDE: 5})
    assert form["errors"] == {const.FENSTER_ENDE: "fenster_leer"}
    erg = await flow.async_step_auswertung({const.FENSTER_START: 0.0, const.FENSTER_ENDE: 5.0, const.NAECHTE: 7.0,
                                            const.STROMPREIS: 0.3725, const.BEKANNTE: [T.KUEHL]})
    o = erg["options"]
    assert erg["type"] == "create_entry" and erg["title"] == "peBs Grundlast"
    assert o[const.Q1_BEZUG] == T.Q1 and o[const.Q2_BEZUG] == "" and o[const.WECHSELRICHTER] == [T.WR]
    assert o[const.SPERR_SCHALTER] == [T.VERDICHTER] and o[const.NACHLAUF] == 10 and isinstance(o[const.NACHLAUF], int)
    assert o[const.FENSTER_ENDE] == 5 and o[const.STROMPREIS] == 0.3725 and o[const.BEKANNTE] == [T.KUEHL]
    flow.vorhandene = [object()]
    assert (await flow.async_step_user())["type"] == "abort"


async def test_optionen_menue_und_abschnitt():
    flow = config_flow.GrundlastOptionsFlow()
    flow.config_entry = ha_attrappe.ConfigEntry(options=dict(OPTIONEN))
    menue = await flow.async_step_init()
    assert menue["menu_options"] == ["quellen", "ruhe", "auswertung"]
    form = await flow.async_step_ruhe()
    assert form["data_schema"].felder == [const.SPERR_SCHALTER, const.NACHLAUF, const.SPERR_VERBRAUCHER, const.SCHWELLE]
    erg = await flow.async_step_ruhe({const.SPERR_SCHALTER: [T.VERDICHTER, "binary_sensor.wp_is_heating_boiler"],
                                      const.NACHLAUF: 15.0, const.SPERR_VERBRAUCHER: [], const.SCHWELLE: 80.0})
    assert erg["data"][const.SPERR_SCHALTER][1] == "binary_sensor.wp_is_heating_boiler"
    assert erg["data"][const.Q1_BEZUG] == T.Q1  # andere Abschnitte bleiben


def test_selektoren_ohne_none():
    for felder in const.ABSCHNITTE.values():
        config_flow.schema(felder, dict(const.STANDARD))  # wirft bei ungültiger Selektor-Konfiguration


def test_reihen_aus_statistik():
    r = datenquellen.reihen_aus_statistik({
        "sensor.p": [{"start": 1000.0, "mean": 12.5}, {"start": 1300.0, "mean": None}],
        "sensor.e": [{"start": 1000.0, "change": 0.01}, {"start": 1300.0, "change": -3.0}, {"start": 1600, "change": 99.0}],
        "sensor.d": [{"start": dt.datetime(1970, 1, 1, 0, 30, tzinfo=dt.UTC), "mean": 1.0}],
    })
    assert r["sensor.p"] == {1000: 12.5}
    assert r["sensor.e"] == {1000: pytest.approx(120.0)}  # 10 Wh in 5 Minuten = 120 W; Rücksprung und Sprung verworfen
    assert r["sensor.d"] == {1800: 1.0}


async def test_lauf_wie_heute_fritz_ohne_pin_fronius_falsch():
    """FRITZ-Lesekopf ohne PIN (0 W), Fronius-Smartmeter misst 55 % – keine Zahl, sondern ein klarer Hinweis."""
    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt, f1=0.0, f2=0.55))
    e = g.ergebnis
    assert g.fehler is None
    assert e["wert_w"] is None and e["qualitaet"] == "keine_leistung"
    assert "PIN" in e["hinweis"] and "Fronius Netzbezug weicht um −45 %" in e["hinweis"]
    werte = {type(s).__name__: s for s in (sensor.GrundlastSensor(g), sensor.LetzteNachtSensor(g),
                                            sensor.ProJahrSensor(g), sensor.KostenSensor(g), sensor.QualitaetSensor(g))}
    assert werte["GrundlastSensor"].native_value is None
    assert werte["LetzteNachtSensor"].native_value is None
    assert werte["LetzteNachtSensor"].extra_state_attributes["gemessen_w"] == 0
    assert werte["QualitaetSensor"].native_value == "keine_leistung"
    quellen = werte["QualitaetSensor"].extra_state_attributes["quellen"]
    assert quellen["Fronius Netzbezug"]["status"] == "abweichung"
    assert quellen["Fronius Netzbezug"]["abweichung_prozent"] == pytest.approx(-45, abs=2)
    assert quellen["FRITZ!Smart Energy Leistung"]["status"] == "keine_leistung"
    # Recorder: einmal 5-Minuten-Statistik in W/kWh, einmal Verlauf des Verdichters
    arten = [a[0] for a in ha_attrappe.RECORDER["aufrufe"]]
    assert arten == ["statistik", "verlauf"]
    statistik = ha_attrappe.RECORDER["aufrufe"][0]
    assert statistik[4] == "5minute" and statistik[5] == {"power": "W", "energy": "kWh"}


async def test_lauf_mit_freigeschaltetem_zaehler():
    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt, f1=1.0, f2=0.55))
    e = g.ergebnis
    soll = T.erwartet_nacht(dt.date(2026, 12, 5))[0]
    assert e["qualitaet"] == "gut" and e["quelle"] == "quelle1" and e["naechte_genutzt"] == 7
    assert e["wert_w"] == pytest.approx(soll, abs=0.2)
    s = sensor.GrundlastSensor(g)
    attr = s.extra_state_attributes
    assert s.native_value == e["wert_w"] and attr["quelle"] == "FRITZ!Smart Energy Leistung"
    assert attr["bekannte_geraete"] == {"Kühlschrank": pytest.approx(soll - 300, abs=0.2), "NAS": 20.0}
    assert attr["unbekannt_w"] == pytest.approx(280, abs=0.5)
    assert attr["letzte_nacht_w"] == pytest.approx(soll, abs=0.2) and len(attr["verlauf"]) == 10
    assert sensor.KostenSensor(g).native_value == round(e["wert_w"] * 8.76 * 0.3725)
    assert sensor.ProJahrSensor(g).native_value == round(e["wert_w"] * 8.76)
    assert sensor.LetzteNachtSensor(g).native_value == pytest.approx(soll, abs=0.2)
    assert sensor.QualitaetSensor(g).icon == "mdi:check-decagram-outline"
    # gespeichert für den nächsten Start
    gespeichert = next(iter(ha_attrappe.Store.gespeichert.values()))
    assert len(gespeichert["naechte"]) == 10 and gespeichert["ergebnis"]["wert_w"] == e["wert_w"]


async def test_zweite_quelle_wenn_lesekopf_fehlt():
    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt, f1=None, f2=1.0))
    e = g.ergebnis
    assert e["quelle"] == "quelle2" and e["qualitaet"] == "gut" and "liefert keine Werte" in e["hinweis"]


async def test_recorder_ohne_daten_behaelt_gespeicherte_naechte():
    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt, f1=1.0))
    vorher = dict(g.naechte)
    ha_attrappe.RECORDER["statistik"] = None
    await g.async_auswerten("Test")
    assert g.fehler and "keine 5-Minuten-Werte" in g.fehler
    assert g.naechte == vorher and g.ergebnis["wert_w"] is not None


async def test_ohne_quelle_meldet_fehler():
    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt), **{const.Q1_BEZUG: "", const.Q2_BEZUG: ""})
    assert g.fehler == "Keine Messquelle eingestellt"


async def test_diagnose():
    from pebs_grundlast import diagnostics

    g = await _lauf(T.bauen(ha_attrappe.UHR.jetzt, f1=1.0))
    d = await diagnostics.async_get_config_entry_diagnostics(g.hass, g.entry)
    assert d["ergebnis"]["qualitaet"] == "gut" and len(d["naechte"]) == 10
