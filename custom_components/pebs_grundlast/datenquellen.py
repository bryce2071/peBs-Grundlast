"""Daten aus dem Recorder: 5-Minuten-Statistik als mittlere Leistung je Abschnitt und der Verlauf der Sperrsignale."""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterable
from functools import partial
from typing import Any

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant

from .auswertung import ABSCHNITT_S, Reihen, Zustaende

_LOGGER = logging.getLogger(__name__)

EINHEITEN = {"power": "W", "energy": "kWh"}
TYPEN = {"mean", "change"}
# Mehr als 50 kWh in 5 Minuten (600 kW) ist ein Zählersprung, kein Verbrauch
MAX_KWH_JE_ABSCHNITT = 50.0


class DatenFehler(Exception):
    """Der Recorder hat die Daten nicht geliefert."""


def _sekunden(wert: Any) -> float:
    if isinstance(wert, (int, float)):
        return float(wert)
    if isinstance(wert, dt.datetime):
        return (wert if wert.tzinfo else wert.replace(tzinfo=dt.UTC)).timestamp()
    return dt.datetime.fromisoformat(str(wert)).timestamp()


def reihen_aus_statistik(roh: dict[str, list[dict[str, Any]]] | None) -> Reihen:
    """Statistikzeilen → mittlere Leistung in W je 5-Minuten-Abschnitt (Energiezähler: Änderung je Abschnitt umgerechnet)."""
    ergebnis: Reihen = {}
    for eid, zeilen in (roh or {}).items():
        reihe: dict[int, float] = {}
        for z in zeilen:
            t = int(round(_sekunden(z["start"])))
            mittel = z.get("mean")
            if mittel is not None:
                reihe[t] = float(mittel)
                continue
            aenderung = z.get("change")
            if aenderung is not None and 0 <= float(aenderung) <= MAX_KWH_JE_ABSCHNITT:
                reihe[t] = float(aenderung) * 1000 * 3600 / ABSCHNITT_S
        ergebnis[eid] = reihe
    return ergebnis


def zustaende_aus_verlauf(roh: dict[str, list[Any]] | None, start: dt.datetime) -> Zustaende:
    ergebnis: Zustaende = {}
    for eid, liste in (roh or {}).items():
        punkte: list[tuple[dt.datetime, str]] = []
        for s in liste:
            if isinstance(s, dict):
                roh_zeit = s.get("last_changed") or s.get("lc") or s.get("last_updated") or s.get("lu")
                zeit = dt.datetime.fromtimestamp(_sekunden(roh_zeit), tz=dt.UTC) if roh_zeit is not None else start
                zustand = s.get("state", s.get("s"))
            else:
                zeit, zustand = s.last_changed, s.state
            if zeit.tzinfo is None:
                zeit = zeit.replace(tzinfo=dt.UTC)
            zeit = max(zeit, start)
            if punkte and punkte[-1][1] == str(zustand):
                continue
            punkte.append((zeit, str(zustand)))
        ergebnis[eid] = punkte
    return ergebnis


async def statistik(hass: HomeAssistant, ids: Iterable[str], start: dt.datetime, ende: dt.datetime) -> Reihen:
    liste = sorted({i for i in ids if i})
    if not liste:
        return {}
    try:
        roh = await get_instance(hass).async_add_executor_job(
            statistics_during_period, hass, start, ende, set(liste), "5minute", EINHEITEN, TYPEN
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("5-Minuten-Statistik für %s nicht lesbar", liste)
        raise DatenFehler(f"Statistik nicht lesbar: {err}") from err
    return reihen_aus_statistik(roh)


async def verlauf(hass: HomeAssistant, ids: Iterable[str], start: dt.datetime, ende: dt.datetime) -> Zustaende:
    liste = sorted({i.lower() for i in ids if i})
    if not liste:
        return {}
    try:
        roh = await get_instance(hass).async_add_executor_job(
            partial(
                history.get_significant_states, hass, start, ende, liste,
                include_start_time_state=True, significant_changes_only=False, minimal_response=False, no_attributes=True,
            )
        )
    except Exception as err:  # noqa: BLE001
        _LOGGER.exception("Verlauf für %s nicht lesbar", liste)
        raise DatenFehler(f"Verlauf nicht lesbar: {err}") from err
    zustaende = zustaende_aus_verlauf(roh, start)
    return {eid: zustaende.get(eid, []) for eid in liste}
