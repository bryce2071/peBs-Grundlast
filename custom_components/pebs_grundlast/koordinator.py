"""Ablauf in Home Assistant: Daten holen, Nächte auswerten, Quellen prüfen, speichern, Entitäten aktualisieren."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import auswertung, datenquellen
from .auswertung import Einstellung, Quelle
from .const import (
    BEKANNTE,
    DOMAIN,
    FENSTER_ENDE,
    FENSTER_START,
    GERAET,
    MAX_ABWEICHUNG,
    MAX_NAECHTE_GESPEICHERT,
    MIN_NAECHTE,
    MIN_RUHE,
    NACHLAUF,
    NAECHTE,
    QUELLEN,
    REFERENZ,
    REPO,
    RUECKBLICK_TAGE,
    SCHWELLE,
    SIGNAL_NEU,
    SPEICHER_VERSION,
    SPERR_SCHALTER,
    SPERR_VERBRAUCHER,
    STANDARD,
    START_VERZOEGERUNG_S,
    STROMPREIS,
    STROMPREIS_ENTITAET,
    TAKT_MINUTE,
    TAKT_STUNDEN,
    VERSION,
    WECHSELRICHTER,
)
from .nach_start import async_call_later

_LOGGER = logging.getLogger(__name__)


def _liste(wert: Any) -> list[str]:
    if not wert:
        return []
    if isinstance(wert, str):
        return [wert]
    return [str(x) for x in wert if x]


def _zahl(wert: Any, standard: float) -> float:
    try:
        return float(wert)
    except (TypeError, ValueError):
        return standard


class Grundlast:
    """Hält Einstellungen, gespeicherte Nächte und das Ergebnis und führt die Auswertung aus."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.opt: dict[str, Any] = {**STANDARD, **(entry.data or {}), **(entry.options or {})}
        self.speicher: Store[dict[str, Any]] = Store(hass, SPEICHER_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.naechte: dict[str, dict[str, Any]] = {}
        self.ergebnis: dict[str, Any] = {"wert_w": None, "qualitaet": "ausstehend", "hinweis": "Die erste Auswertung läuft gleich."}
        self.letzte_auswertung: dt.datetime | None = None
        self.fehler: str | None = None
        self._sperre = asyncio.Lock()
        self._abmelden: list[Any] = []

    # ------------------------------------------------------------------ Einstellungen

    def name(self, eid: str) -> str:
        zustand = self.hass.states.get(eid)
        if zustand is not None and zustand.attributes.get("friendly_name"):
            return str(zustand.attributes["friendly_name"])
        return eid

    def strompreis(self) -> float | None:
        eid = self.opt.get(STROMPREIS_ENTITAET)
        if eid and (zustand := self.hass.states.get(eid)) is not None:
            try:
                return float(zustand.state)
            except (TypeError, ValueError):
                pass
        wert = self.opt.get(STROMPREIS)
        return None if wert in (None, "") else _zahl(wert, 0.0)

    def einstellung(self) -> Einstellung:
        o = self.opt
        quellen = []
        for key, bezug, einspeisung in QUELLEN:
            if o.get(bezug):
                quellen.append(Quelle(key, self.name(o[bezug]), (str(o[bezug]),), tuple(_liste(o.get(einspeisung)))))
        return Einstellung(
            quellen=quellen,
            wechselrichter=_liste(o.get(WECHSELRICHTER)),
            referenz=o.get(REFERENZ) or None,
            sperr_schalter=_liste(o.get(SPERR_SCHALTER)),
            nachlauf_min=_zahl(o.get(NACHLAUF), 10),
            sperr_verbraucher=_liste(o.get(SPERR_VERBRAUCHER)),
            schwelle_w=_zahl(o.get(SCHWELLE), 50),
            fenster_start=int(_zahl(o.get(FENSTER_START), 0)),
            fenster_ende=int(_zahl(o.get(FENSTER_ENDE), 5)),
            min_ruhe_min=_zahl(o.get(MIN_RUHE), 30),
            naechte=int(_zahl(o.get(NAECHTE), 7)),
            min_naechte=int(_zahl(o.get(MIN_NAECHTE), 3)),
            max_abweichung=_zahl(o.get(MAX_ABWEICHUNG), 5) / 100,
            bekannte=_liste(o.get(BEKANNTE)),
            strompreis=self.strompreis(),
        )

    def geraet_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, "grundlast")},
            name=GERAET,
            manufacturer="peBs",
            model="Grundlast aus ruhigen Nachtstunden mit Quellenprüfung",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=REPO,
        )

    # ------------------------------------------------------------------ Start, Stopp, Speicher

    async def async_laden(self) -> None:
        gespeichert = await self.speicher.async_load()
        if isinstance(gespeichert, dict):
            self.naechte = {k: v for k, v in (gespeichert.get("naechte") or {}).items() if isinstance(v, dict)}
            if isinstance(gespeichert.get("ergebnis"), dict):
                self.ergebnis = gespeichert["ergebnis"]

    async def async_speichern(self) -> None:
        await self.speicher.async_save({"naechte": self.naechte, "ergebnis": self.ergebnis})

    async def async_start(self) -> None:
        await self.async_laden()
        ende = int(_zahl(self.opt.get(FENSTER_ENDE), 5)) % 24
        stunden = sorted({(ende + k * TAKT_STUNDEN) % 24 for k in range(24 // TAKT_STUNDEN)})
        self._abmelden.append(async_track_time_change(self.hass, self._regelmaessig, hour=stunden, minute=TAKT_MINUTE, second=0))
        self._abmelden.append(async_call_later(self.hass, START_VERZOEGERUNG_S, self._erster_lauf))

    @callback
    def async_stop(self) -> None:
        for abmelden in self._abmelden:
            abmelden()
        self._abmelden.clear()

    async def _erster_lauf(self, _jetzt: Any = None) -> None:
        await self.async_auswerten("Start")

    async def _regelmaessig(self, _jetzt: Any = None) -> None:
        await self.async_auswerten("Zeitplan")

    # ------------------------------------------------------------------ Auswertung

    async def async_auswerten(self, anlass: str) -> dict[str, Any]:
        async with self._sperre:
            try:
                await self._auswerten()
                self.fehler = None
            except Exception as err:  # noqa: BLE001 – ein Fehler darf die Integration nicht stoppen
                _LOGGER.exception("Auswertung (%s) fehlgeschlagen", anlass)
                self.fehler = str(err) or err.__class__.__name__
            self.letzte_auswertung = dt_util.now()
            async_dispatcher_send(self.hass, SIGNAL_NEU)
            return self.ergebnis

    async def _auswerten(self) -> None:
        e = self.einstellung()
        if not e.quellen:
            raise ValueError("Keine Messquelle eingestellt")
        tz = dt_util.get_default_time_zone()
        jetzt = dt_util.now()
        start = jetzt - dt.timedelta(days=RUECKBLICK_TAGE)
        ids: set[str] = {i for q in e.quellen for i in q.ids}
        ids |= set(e.wechselrichter) | set(e.sperr_verbraucher) | set(e.bekannte)
        if e.referenz:
            ids.add(e.referenz)
        reihen = await datenquellen.statistik(self.hass, ids, start, jetzt)
        zustaende = await datenquellen.verlauf(
            self.hass, e.sperr_schalter, start - dt.timedelta(minutes=e.nachlauf_min), jetzt
        )
        if not any(reihen.values()):
            raise datenquellen.DatenFehler("Der Recorder hat keine 5-Minuten-Werte geliefert – gespeicherte Nächte bleiben.")

        fertig_bis = jetzt - dt.timedelta(minutes=10)  # die letzten 5-Minuten-Werte entstehen mit kurzer Verzögerung
        for tage in range(RUECKBLICK_TAGE, -1, -1):
            datum = (jetzt - dt.timedelta(days=tage)).date()
            von, bis = auswertung.fenster(datum, e.fenster_start, e.fenster_ende, tz)
            if von < start or bis > fertig_bis:
                continue
            nacht = auswertung.nacht_auswerten(datum, e, reihen, zustaende, tz)
            for q in e.quellen:
                nacht["quellen"][q.key]["pruefung"] = auswertung.pruefen(
                    q.bezug, e.referenz, reihen, bis, e.max_abweichung, frueheste=start
                )
            self._nacht_uebernehmen(nacht)

        aktuell = {q.key: auswertung.pruefen(q.bezug, e.referenz, reihen, jetzt, e.max_abweichung, frueheste=start)
                   for q in e.quellen}
        for q in e.quellen:
            aktuell[q.key]["name"] = q.name
        if len(self.naechte) > MAX_NAECHTE_GESPEICHERT:
            for alt in sorted(self.naechte)[: len(self.naechte) - MAX_NAECHTE_GESPEICHERT]:
                self.naechte.pop(alt, None)
        ergebnis = auswertung.zusammenfassen(list(self.naechte.values()), e, jetzt.date(), aktuell)
        ergebnis["namen"] = {eid: self.name(eid) for eid in (ergebnis.get("bekannt") or {})}
        ergebnis["fenster"] = f"{e.fenster_start}–{e.fenster_ende} Uhr"
        ergebnis["strompreis"] = e.strompreis
        self.ergebnis = ergebnis
        await self.async_speichern()

    def _nacht_uebernehmen(self, neu: dict[str, Any]) -> None:
        """Neue Auswertung einer Nacht speichern – einen gespeicherten Wert aber nicht durch „keine Daten“ ersetzen."""
        alt = self.naechte.get(neu["datum"])
        if alt:
            for key, eintrag in (neu.get("quellen") or {}).items():
                vorher = (alt.get("quellen") or {}).get(key) or {}
                if (eintrag.get("w") is None and eintrag.get("grund") == "keine_daten" and vorher.get("w") is not None
                        and vorher.get("ids") == eintrag.get("ids")):
                    neu["quellen"][key] = {**vorher, "pruefung": eintrag.get("pruefung") or vorher.get("pruefung")}
        self.naechte[neu["datum"]] = neu
