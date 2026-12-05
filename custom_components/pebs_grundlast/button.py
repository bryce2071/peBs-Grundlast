"""Knopf: jetzt neu auswerten (z. B. nach der PIN-Eingabe am Zähler oder nach der Reparatur der Messung)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .koordinator import Grundlast


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([NeuAuswertenKnopf(entry.runtime_data)])


class NeuAuswertenKnopf(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, g: Grundlast) -> None:
        self.g = g
        self._attr_unique_id = f"{DOMAIN}_neu_auswerten"
        self.entity_id = "button.grundlast_neu_auswerten"
        self._attr_name = "Neu auswerten"
        self._attr_icon = "mdi:refresh"
        self._attr_device_info = g.geraet_info()

    async def async_press(self) -> None:
        await self.g.async_auswerten("Knopf")
