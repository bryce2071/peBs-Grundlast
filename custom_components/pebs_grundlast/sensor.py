"""Sensoren: Grundlast, letzte Nacht, Verbrauch und Kosten pro Jahr, Messqualität."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .auswertung import OK, QUALITAETEN, UNGEPRUEFT
from .const import DOMAIN, SIGNAL_NEU
from .koordinator import Grundlast

QUALITAET_SYMBOL = {
    "gut": "mdi:check-decagram-outline",
    "ungeprueft": "mdi:help-circle-outline",
    "wenig_daten": "mdi:timer-sand",
    "ausstehend": "mdi:timer-sand",
}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    g: Grundlast = entry.runtime_data
    async_add_entities([GrundlastSensor(g), LetzteNachtSensor(g), ProJahrSensor(g), KostenSensor(g), QualitaetSensor(g)])


def _zeit(g: Grundlast) -> str | None:
    return g.letzte_auswertung.isoformat() if g.letzte_auswertung else None


def _pruefung(g: Grundlast) -> dict[str, Any]:
    ergebnis: dict[str, Any] = {}
    for key, p in (g.ergebnis.get("pruefung") or {}).items():
        abw = p.get("abweichung")
        ergebnis[p.get("name") or key] = {
            "status": p.get("status"),
            "abweichung_prozent": None if abw is None else round(abw * 100, 1),
            "quelle_kwh": p.get("quelle_kwh"),
            "referenz_kwh": p.get("referenz_kwh"),
            "zeitraum_stunden": p.get("stunden"),
        }
    return ergebnis


class Basis(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, g: Grundlast, key: str, name: str | None, icon: str) -> None:
        self.g = g
        self._attr_unique_id = f"{DOMAIN}_{key}"
        self.entity_id = f"sensor.grundlast{'_' + key if key != 'wert' else ''}"
        self._attr_name = name
        self._attr_icon = icon
        self._attr_device_info = g.geraet_info()

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_NEU, self._neu))

    @callback
    def _neu(self) -> None:
        self.async_write_ha_state()


class GrundlastSensor(Basis):
    """Median der letzten gültigen Nächte – leer, solange keine Quelle plausibel misst."""

    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "W"
    _attr_suggested_display_precision = 0
    _unrecorded_attributes = frozenset({"verlauf", "hinweis", "bekannte_geraete", "methode"})

    def __init__(self, g: Grundlast) -> None:
        super().__init__(g, "wert", None, "mdi:power-plug-outline")

    @property
    def native_value(self) -> float | None:
        return self.g.ergebnis.get("wert_w")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        e = self.g.ergebnis
        namen = e.get("namen") or {}
        letzte = e.get("letzte_nacht") or {}
        return {
            "qualitaet": e.get("qualitaet"),
            "hinweis": e.get("hinweis"),
            "quelle": e.get("quelle_name"),
            "naechte_genutzt": e.get("naechte_genutzt"),
            "von": e.get("von"),
            "bis": e.get("bis"),
            "letzte_nacht_w": letzte.get("w") if letzte.get("status") in (OK, UNGEPRUEFT) else None,
            "vorher_w": e.get("vorher_w"),
            "veraenderung_w": e.get("veraenderung_w"),
            "jahresverbrauch_kwh": e.get("jahresverbrauch_kwh"),
            "kosten_jahr_eur": e.get("kosten_jahr_eur"),
            "bekannte_geraete": {namen.get(eid, eid): w for eid, w in (e.get("bekannt") or {}).items()},
            "bekannt_summe_w": e.get("bekannt_summe_w"),
            "unbekannt_w": e.get("unbekannt_w"),
            "fenster": e.get("fenster"),
            "methode": "Je Nacht Mittelwert der ruhigen 5-Minuten-Werte (Wärmepumpe, Wallbox, große Geräte aus), "
                       "davon der Median der letzten Nächte",
            "verlauf": e.get("verlauf") or [],
            "letzte_auswertung": _zeit(self.g),
            "fehler": self.g.fehler,
        }


class LetzteNachtSensor(Basis):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "W"
    _attr_suggested_display_precision = 0

    def __init__(self, g: Grundlast) -> None:
        super().__init__(g, "letzte_nacht", "Letzte Nacht", "mdi:weather-night")

    @property
    def native_value(self) -> float | None:
        n = self.g.ergebnis.get("letzte_nacht") or {}
        if n.get("status") not in (OK, UNGEPRUEFT) or n.get("unstimmig"):
            return None
        return n.get("w")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        n = self.g.ergebnis.get("letzte_nacht") or {}
        return {
            "datum": n.get("datum"),
            "ruhige_minuten": n.get("minuten"),
            "ruhe_minuten_gesamt": n.get("ruhe_minuten"),
            "pruefung": n.get("status"),
            "grund": n.get("grund"),
            "gemessen_w": n.get("w"),
            "fenster": self.g.ergebnis.get("fenster"),
        }


class ProJahrSensor(Basis):
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = "kWh"
    _attr_suggested_display_precision = 0

    def __init__(self, g: Grundlast) -> None:
        super().__init__(g, "pro_jahr", "Pro Jahr", "mdi:calendar-range")

    @property
    def native_value(self) -> float | None:
        return self.g.ergebnis.get("jahresverbrauch_kwh")


class KostenSensor(Basis):
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = "EUR"
    _attr_suggested_display_precision = 0

    def __init__(self, g: Grundlast) -> None:
        super().__init__(g, "kosten_pro_jahr", "Kosten pro Jahr", "mdi:cash")

    @property
    def native_value(self) -> float | None:
        return self.g.ergebnis.get("kosten_jahr_eur")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"strompreis_eur_kwh": self.g.ergebnis.get("strompreis")}


class QualitaetSensor(Basis):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = list(QUALITAETEN)
    _attr_translation_key = "qualitaet"

    def __init__(self, g: Grundlast) -> None:
        super().__init__(g, "messqualitaet", "Messqualität", "mdi:alert-decagram-outline")

    @property
    def native_value(self) -> str | None:
        return self.g.ergebnis.get("qualitaet") or "ausstehend"

    @property
    def icon(self) -> str:
        return QUALITAET_SYMBOL.get(self.native_value or "", "mdi:alert-decagram-outline")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "hinweis": self.g.ergebnis.get("hinweis"),
            "quellen": _pruefung(self.g),
            "letzte_auswertung": _zeit(self.g),
            "fehler": self.g.fehler,
        }
