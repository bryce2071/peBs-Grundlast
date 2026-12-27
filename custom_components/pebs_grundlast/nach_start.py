"""Verzögerte und regelmäßige Aufgaben erst, wenn Home Assistant fertig gestartet ist (in allen peBs-Integrationen gleich).

Home Assistant wartet am Ende des Starts auf alle angemeldeten Aufgaben, höchstens 5 Minuten. Liefen unsere Zeitgeber
schon während des Starts ab, hielt das Einlesen den ganzen Start auf. Diese beiden Funktionen haben dieselben Namen und
Argumente wie in homeassistant.helpers.event; die Zeit läuft aber erst ab dem fertigen Start. Läuft Home Assistant schon
(Integration neu geladen, Aufruf im Betrieb), ist alles wie dort.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import event
from homeassistant.helpers.start import async_at_started


@callback
def _ab_start(hass: HomeAssistant, einrichten: Callable[[], Callable[[], None]]) -> Callable[[], None]:
    """einrichten() sofort bzw. nach dem Start aufrufen. Die Rückgabe meldet ab – vor und nach dem Start."""
    abmelden: Callable[[], None] | None = None

    @callback
    def gestartet(_hass: HomeAssistant) -> None:
        nonlocal abmelden
        abmelden = einrichten()

    warten_beenden = async_at_started(hass, gestartet)

    @callback
    def beenden() -> None:
        nonlocal abmelden
        warten_beenden()
        if abmelden is not None:
            abmelden()
            abmelden = None

    return beenden


@callback
def async_call_later(hass: HomeAssistant, verzoegerung: Any, aktion: Any) -> Callable[[], None]:
    return _ab_start(hass, lambda: event.async_call_later(hass, verzoegerung, aktion))


@callback
def async_track_time_interval(hass: HomeAssistant, aktion: Any, intervall: Any, **weitere: Any) -> Callable[[], None]:
    return _ab_start(hass, lambda: event.async_track_time_interval(hass, aktion, intervall, **weitere))
