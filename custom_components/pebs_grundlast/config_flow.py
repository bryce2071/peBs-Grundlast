"""Einrichtung in drei Schritten (Messquellen, Ruhezeiten, Auswertung) und dieselben Abschnitte unter „Konfigurieren“."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import ABSCHNITTE, DOMAIN, FENSTER_ENDE, FENSTER_START, NAME, Q1_BEZUG, STANDARD, Feld


def _selektor(f: Feld) -> Any:
    if f.art == "zahl":
        # HA prüft die Selektor-Konfiguration streng: kein Schlüssel darf None sein.
        konfig = selector.NumberSelectorConfig(
            min=f.min if f.min is not None else 0,
            max=f.max if f.max is not None else 100000,
            step=f.schritt or 1,
            mode=selector.NumberSelectorMode.BOX,
        )
        if f.einheit:
            konfig["unit_of_measurement"] = f.einheit
        return selector.NumberSelector(konfig)
    konfig = selector.EntitySelectorConfig(domain=list(f.domain), multiple=f.art == "entitaeten")
    if f.geraeteklasse:
        konfig["device_class"] = list(f.geraeteklasse)
    return selector.EntitySelector(konfig)


def schema(felder: tuple[Feld, ...], werte: dict[str, Any]) -> vol.Schema:
    inhalt: dict[Any, Any] = {}
    for f in felder:
        wert = werte.get(f.key, f.standard)
        if f.art == "zahl":
            inhalt[vol.Optional(f.key, default=wert if wert is not None else (f.standard or 0))] = _selektor(f)
        elif f.art == "entitaeten":
            inhalt[vol.Optional(f.key, description={"suggested_value": list(wert or [])})] = _selektor(f)
        elif f.pflicht:
            inhalt[vol.Required(f.key, description={"suggested_value": wert or None})] = _selektor(f)
        else:
            inhalt[vol.Optional(f.key, description={"suggested_value": wert or None})] = _selektor(f)
    return vol.Schema(inhalt)


def bereinigen(felder: tuple[Feld, ...], eingabe: dict[str, Any], alt: dict[str, Any]) -> dict[str, Any]:
    neu = dict(alt)
    for f in felder:
        wert = eingabe.get(f.key)
        if f.art == "entitaeten":
            neu[f.key] = [str(x) for x in (wert or []) if x] if not isinstance(wert, str) else [wert]
        elif f.art == "entitaet":
            neu[f.key] = str(wert) if wert else ""
        else:
            neu[f.key] = float(wert) if wert is not None else f.standard
            if f.schritt == 1 and neu[f.key] is not None:
                neu[f.key] = int(neu[f.key])
    return neu


def fehler(werte: dict[str, Any]) -> dict[str, str]:
    probleme: dict[str, str] = {}
    if not werte.get(Q1_BEZUG):
        probleme[Q1_BEZUG] = "quelle_fehlt"
    start, ende = werte.get(FENSTER_START), werte.get(FENSTER_ENDE)
    if start is not None and ende is not None and int(start) % 24 == int(ende) % 24:
        probleme[FENSTER_ENDE] = "fenster_leer"
    return probleme


class GrundlastConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        super().__init__()
        self.werte: dict[str, Any] = dict(STANDARD)

    async def _schritt(self, name: str, naechster: str | None, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        felder = ABSCHNITTE[name]
        probleme: dict[str, str] = {}
        if user_input is not None:
            kandidat = bereinigen(felder, user_input, self.werte)
            probleme = {k: v for k, v in fehler(kandidat).items() if k in {f.key for f in felder}}
            if not probleme:
                self.werte = kandidat
                if naechster:
                    return await getattr(self, f"async_step_{naechster}")()
                return self.async_create_entry(title=NAME, data={}, options=self.werte)
        return self.async_show_form(step_id=name, data_schema=schema(felder, {**self.werte, **(user_input or {})}), errors=probleme)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return await self.async_step_quellen(user_input)

    async def async_step_quellen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._schritt("quellen", "ruhe", user_input)

    async def async_step_ruhe(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._schritt("ruhe", "auswertung", user_input)

    async def async_step_auswertung(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._schritt("auswertung", None, user_input)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GrundlastOptionsFlow()


class GrundlastOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=list(ABSCHNITTE))

    async def _abschnitt(self, name: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        felder = ABSCHNITTE[name]
        alt = {**STANDARD, **dict(self.config_entry.options or {})}
        probleme: dict[str, str] = {}
        if user_input is not None:
            neu = bereinigen(felder, user_input, alt)
            probleme = {k: v for k, v in fehler(neu).items() if k in {f.key for f in felder}}
            if not probleme:
                return self.async_create_entry(data=neu)
        return self.async_show_form(step_id=name, data_schema=schema(felder, {**alt, **(user_input or {})}), errors=probleme)

    async def async_step_quellen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._abschnitt("quellen", user_input)

    async def async_step_ruhe(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._abschnitt("ruhe", user_input)

    async def async_step_auswertung(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._abschnitt("auswertung", user_input)
