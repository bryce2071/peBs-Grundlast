"""peBs Grundlast – misst die Grundlast des Hauses zuverlässig aus den ruhigen Nachtstunden.

Jede Nacht werden die 5-Minuten-Werte im Messfenster (Standard 0–5 Uhr) ausgewertet, in denen Wärmepumpe, Wallbox und große
Geräte aus waren. Die Messquelle wird laufend gegen den offiziellen Zähler geprüft: Misst sie falsch (z. B. ein falsch
angeschlossener Stromwandler oder ein Lesekopf ohne Momentanleistung), zeigt die Integration „unsicher“ statt einer falschen Zahl
und nimmt, wenn vorhanden, die zweite Quelle.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DIENST_AUSWERTEN, DOMAIN
from .koordinator import Grundlast

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GrundlastConfigEntry = ConfigEntry[Grundlast]


def _grundlast(hass: HomeAssistant) -> Grundlast:
    for eintrag in hass.config_entries.async_entries(DOMAIN):
        if eintrag.state is ConfigEntryState.LOADED:
            return eintrag.runtime_data
    raise ServiceValidationError("peBs Grundlast ist nicht eingerichtet oder noch nicht geladen.")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def _auswerten(call: ServiceCall) -> ServiceResponse:
        g = _grundlast(hass)
        ergebnis = await g.async_auswerten("Dienst")
        return {"ergebnis": ergebnis, "fehler": g.fehler}

    hass.services.async_register(DOMAIN, DIENST_AUSWERTEN, _auswerten, supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GrundlastConfigEntry) -> bool:
    g = Grundlast(hass, entry)
    entry.runtime_data = g
    await g.async_laden()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await g.async_start()
    entry.async_on_unload(g.async_stop)
    entry.async_on_unload(entry.add_update_listener(_optionen_geaendert))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GrundlastConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await entry.runtime_data.async_speichern()
    return ok


async def _optionen_geaendert(hass: HomeAssistant, entry: GrundlastConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
