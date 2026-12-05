"""Diagnose-Download: Einstellungen, Ergebnis, Prüfung der Quellen und die gespeicherten Nächte."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .koordinator import Grundlast


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    g: Grundlast = entry.runtime_data
    return {
        "optionen": dict(entry.options),
        "letzte_auswertung": g.letzte_auswertung.isoformat() if g.letzte_auswertung else None,
        "fehler": g.fehler,
        "ergebnis": g.ergebnis,
        "naechte": [g.naechte[k] for k in sorted(g.naechte)[-30:]],
    }
