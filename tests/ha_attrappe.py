"""Attrappen der benötigten Home-Assistant-Schnittstellen (und voluptuous) für Tests ohne Home Assistant.

Nachgebildet ist nur, was die Integration nutzt – so lassen sich Einrichtung, Optionen, Entitäten, Ablauf und
Datenaufbereitung durchspielen. Ob die echte Home-Assistant-API genau so aussieht, prüfen diese Tests nicht.
Übernommen aus peBs Hausanalyse Live; der Recorder liefert hier, was ein Test in ``RECORDER`` hinterlegt.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import types
from collections.abc import Callable
from enum import Enum, StrEnum
from typing import Any
from zoneinfo import ZoneInfo

ZEITZONE = ZoneInfo("Europe/Berlin")
KONFIG_ORDNER = tempfile.mkdtemp(prefix="ha_config_")


class Uhr:
    def __init__(self) -> None:
        self.jetzt = dt.datetime(2026, 12, 5, 17, 47, tzinfo=ZEITZONE)


UHR = Uhr()


def _modul(name: str, **inhalt: Any) -> types.ModuleType:
    modul = sys.modules.get(name) or types.ModuleType(name)
    for schluessel, wert in inhalt.items():
        setattr(modul, schluessel, wert)
    sys.modules[name] = modul
    if "." in name:
        eltern, _, kurz = name.rpartition(".")
        setattr(_modul(eltern), kurz, modul)
    else:
        modul.__path__ = []  # type: ignore[attr-defined]
    return modul


# ---------------------------------------------------------------- voluptuous


class Marker:
    def __init__(self, schema: str, default: Any = None, description: Any = None, msg: Any = None) -> None:
        self.schema = schema
        self.default = default
        self.description = description

    def __hash__(self) -> int:
        return hash(self.schema)

    def __eq__(self, anderes: object) -> bool:
        return str(anderes) == self.schema if not isinstance(anderes, Marker) else anderes.schema == self.schema

    def __str__(self) -> str:
        return self.schema


class Required(Marker):
    pass


class Optional(Marker):
    pass


class Schema:
    def __init__(self, schema: dict[Any, Any], extra: Any = None) -> None:
        self.schema = schema

    def __call__(self, daten: Any) -> Any:
        return daten

    @property
    def felder(self) -> list[str]:
        return [str(k) for k in self.schema]


def _durchreichen(*_a: Any, **_k: Any) -> Callable[[Any], Any]:
    return lambda x: x


# ---------------------------------------------------------------- Home Assistant Kern


def callback(funktion: Callable[..., Any]) -> Callable[..., Any]:
    return funktion


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class SupportsResponse(StrEnum):
    NONE = "none"
    OPTIONAL = "optional"
    ONLY = "only"


class ZustandHA:
    def __init__(self, entity_id: str, state: str, attributes: dict[str, Any] | None = None, last_changed: dt.datetime | None = None) -> None:
        self.entity_id = entity_id
        self.state = state
        self.attributes = attributes or {}
        self.last_changed = last_changed or UHR.jetzt
        self.domain = entity_id.split(".", 1)[0]


class Zustaende:
    def __init__(self) -> None:
        self.daten: dict[str, ZustandHA] = {}

    def setzen(self, eid: str, state: str, attributes: dict[str, Any] | None = None, last_changed: dt.datetime | None = None) -> None:
        self.daten[eid] = ZustandHA(eid, state, attributes, last_changed)

    def get(self, eid: str) -> ZustandHA | None:
        return self.daten.get(eid)

    def async_all(self) -> list[ZustandHA]:
        return list(self.daten.values())

    def async_entity_ids(self, domain: str | None = None) -> list[str]:
        return [e for e in self.daten if domain is None or e.startswith(domain + ".")]


class Dienste:
    def __init__(self, hass: FakeHass) -> None:
        self.hass = hass
        self.aufrufe: list[tuple[str, str, dict[str, Any]]] = []
        self.registriert: dict[tuple[str, str], Any] = {}

    async def async_call(self, domain: str, dienst: str, daten: dict[str, Any], blocking: bool = False, return_response: bool = False) -> Any:
        self.aufrufe.append((domain, dienst, dict(daten)))
        eid = daten.get("entity_id")
        if domain == "climate" and dienst == "set_temperature" and eid in self.hass.states.daten:
            z = self.hass.states.daten[eid]
            z.attributes = {**z.attributes, "temperature": daten["temperature"]}
        if domain in ("switch", "input_boolean") and eid in self.hass.states.daten:
            self.hass.states.daten[eid].state = "on" if dienst == "turn_on" else "off"
        if domain == "number" and eid in self.hass.states.daten:
            self.hass.states.daten[eid].state = str(daten["value"])
        if return_response:
            return {}
        return None

    def async_register(self, domain: str, dienst: str, funktion: Any, schema: Any = None, supports_response: Any = None) -> None:
        self.registriert[(domain, dienst)] = funktion


class Event:
    """Wie homeassistant.core.Event – nur die Daten."""

    def __init__(self, data: dict[str, Any] | None = None) -> None:
        self.data = data or {}


class Bus:
    def __init__(self) -> None:
        self.hoerer: list[tuple[str, Callable[..., Any]]] = []

    def async_listen(self, ereignis: str, funktion: Callable[..., Any]) -> Callable[[], None]:
        eintrag = (ereignis, funktion)
        self.hoerer.append(eintrag)
        return lambda: self.hoerer.remove(eintrag) if eintrag in self.hoerer else None


ZUSTANDS_HOERER: list[tuple[list[str], Callable[..., Any]]] = []


def async_track_state_change_event(hass: Any, ids: list[str], funktion: Callable[..., Any]) -> Callable[[], None]:
    """Merkt sich, wer auf welche Entitäten hört – Tests lösen Ereignisse mit ``zustand_melden`` aus."""
    eintrag = (list(ids), funktion)
    ZUSTANDS_HOERER.append(eintrag)
    return lambda: ZUSTANDS_HOERER.remove(eintrag) if eintrag in ZUSTANDS_HOERER else None


def zustand_melden(hass: Any, eid: str, state: str) -> None:
    """Zustand setzen und alle Hörer informieren (wie ein echtes state_changed)."""
    hass.states.setzen(eid, state, (hass.states.get(eid).attributes if hass.states.get(eid) else {}))
    for ids, funktion in list(ZUSTANDS_HOERER):
        if eid in ids:
            funktion(Event({"entity_id": eid, "new_state": hass.states.get(eid)}))


class FakeHass:
    def __init__(self) -> None:
        self.states = Zustaende()
        self.services = Dienste(self)
        self.data: dict[str, Any] = {}
        self.config_entries = types.SimpleNamespace(async_entries=lambda domain: [])
        self.bus = Bus()
        self.aufgaben: list[Any] = []
        self.config = types.SimpleNamespace(path=lambda *teile: os.path.join(KONFIG_ORDNER, *teile))
        self.http = types.SimpleNamespace(ansichten=[])
        self.http.register_view = self.http.ansichten.append

    async def async_add_executor_job(self, funktion: Callable[..., Any], *args: Any) -> Any:
        return funktion(*args)

    def async_create_task(self, coro: Any, name: str | None = None) -> Any:
        import asyncio

        aufgabe = asyncio.get_event_loop().create_task(coro)
        self.aufgaben.append(aufgabe)
        return aufgabe


class ConfigEntryState(Enum):
    LOADED = "loaded"
    NOT_LOADED = "not_loaded"


class ConfigEntry:
    def __init__(self, data: dict[str, Any] | None = None, options: dict[str, Any] | None = None, entry_id: str = "e1") -> None:
        self.data = data or {}
        self.options = options or {}
        self.entry_id = entry_id
        self.state = ConfigEntryState.LOADED
        self.runtime_data: Any = None
        self.beim_entladen: list[Callable[[], Any]] = []

    def async_on_unload(self, funktion: Callable[[], Any]) -> None:
        self.beim_entladen.append(funktion)

    def __class_getitem__(cls, _item: Any) -> type:
        return cls


class _Ablauf:
    hass: Any = None

    def async_show_form(self, **werte: Any) -> dict[str, Any]:
        return {"type": "form", **werte}

    def async_show_menu(self, **werte: Any) -> dict[str, Any]:
        return {"type": "menu", **werte}

    def async_create_entry(self, **werte: Any) -> dict[str, Any]:
        return {"type": "create_entry", **werte}

    def async_abort(self, reason: str) -> dict[str, Any]:
        return {"type": "abort", "reason": reason}


class ConfigFlow(_Ablauf):
    vorhandene: list[Any] = []

    def __init_subclass__(cls, domain: str | None = None, **weitere: Any) -> None:
        super().__init_subclass__(**weitere)
        cls.domain = domain

    def _async_current_entries(self) -> list[Any]:
        return self.vorhandene


class OptionsFlow(_Ablauf):
    config_entry: Any = None


class _Konfig(dict):
    """Wie die TypedDicts von HA: ein einfaches dict."""

    def __init__(self, **werte: Any) -> None:
        super().__init__(**werte)


class _Selektor:
    """Prüft wie HA: Konfiguration muss ein dict sein, None-Werte sind ungültig."""

    def __init__(self, config: Any = None) -> None:
        if config is not None:
            if not isinstance(config, dict):
                raise ValueError(f"Selektor-Konfiguration muss ein dict sein: {config!r}")
            leer = [k for k, v in config.items() if v is None]
            if leer:
                raise ValueError(f"Selektor-Konfiguration mit None: {leer}")
            if "domain" in config and not config["domain"]:
                raise ValueError("Leere Domain-Liste im EntitySelector")
            schritt = config.get("step")
            if schritt is not None and schritt != "any" and float(schritt) < 1e-3:
                # HA: NumberSelector verlangt step >= 0.001 – sonst scheitert die Maske mit „400 Bad Request“
                raise ValueError(f"Schrittweite {schritt} kleiner als 0.001")
        self.config = config


class DeviceEntryType(StrEnum):
    SERVICE = "service"


class DeviceInfo(dict):
    def __init__(self, **werte: Any) -> None:
        super().__init__(**werte)


class Store:
    gespeichert: dict[str, Any] = {}

    def __init__(self, hass: Any, version: int, schluessel: str) -> None:
        self.schluessel = schluessel

    async def async_load(self) -> Any:
        return Store.gespeichert.get(self.schluessel)

    def async_delay_save(self, liefern: Callable[[], Any], verzoegerung: float = 0) -> None:
        Store.gespeichert[self.schluessel] = liefern()

    async def async_save(self, daten: Any) -> None:
        Store.gespeichert[self.schluessel] = daten


class SensorEntity:
    hass: Any = None
    entity_id: str = ""
    _attr_name: str | None = None

    def async_on_remove(self, f: Any) -> None:
        pass

    def async_write_ha_state(self) -> None:
        pass


class SensorDeviceClass(StrEnum):
    ENUM = "enum"
    POWER = "power"
    ENERGY = "energy"
    MONETARY = "monetary"


class SensorStateClass(StrEnum):
    MEASUREMENT = "measurement"


class ButtonEntity:
    pass


class NumberEntity:
    def async_write_ha_state(self) -> None:
        pass


class NumberMode(StrEnum):
    BOX = "box"


class Platform(StrEnum):
    SENSOR = "sensor"
    BUTTON = "button"
    NUMBER = "number"
    IMAGE = "image"


class ImageEntity:
    hass: Any = None
    entity_id: str = ""
    _attr_image_last_updated: dt.datetime | None = None
    _attr_content_type: str = "image/jpeg"

    def __init__(self, hass: Any, verify_ssl: bool = False) -> None:
        self.hass = hass

    async def async_added_to_hass(self) -> None:
        pass

    def async_on_remove(self, f: Any) -> None:
        pass

    def async_write_ha_state(self) -> None:
        pass


class HomeAssistantView:
    url = ""
    name = ""
    requires_auth = True

    def json(self, daten: Any, status_code: int = 200) -> dict[str, Any]:
        return {"status": int(status_code), "json": daten}

    def json_message(self, nachricht: str, status_code: int = 200) -> dict[str, Any]:
        return {"status": int(status_code), "message": nachricht}


class UnitOfTemperature(StrEnum):
    CELSIUS = "°C"


SIGNAL_HOERER: list[tuple[str, Callable[..., Any]]] = []


def async_dispatcher_connect(hass: Any, signal: str, funktion: Callable[..., Any]) -> Callable[[], None]:
    eintrag = (signal, funktion)
    SIGNAL_HOERER.append(eintrag)
    return lambda: SIGNAL_HOERER.remove(eintrag) if eintrag in SIGNAL_HOERER else None


def async_dispatcher_send(hass: Any, signal: str, *daten: Any) -> None:
    for s, funktion in list(SIGNAL_HOERER):
        if s == signal:
            funktion(*daten)


def _entitaeten_register(hass: Any) -> types.SimpleNamespace:
    eintraege = getattr(hass, "registry", {})
    return types.SimpleNamespace(async_get=eintraege.get, entities=eintraege, async_remove=lambda eid: eintraege.pop(eid, None))


RECORDER: dict[str, Any] = {"statistik": None, "verlauf": None, "aufrufe": []}


def _statistik(hass: Any, start: Any, ende: Any, ids: Any, periode: Any, einheiten: Any, typen: Any) -> Any:
    RECORDER["aufrufe"].append(("statistik", start, ende, sorted(ids), periode, dict(einheiten or {}), sorted(typen or [])))
    liefern = RECORDER.get("statistik")
    return liefern(start, ende, set(ids)) if liefern else {}


def _verlauf(hass: Any, start: Any, ende: Any, ids: Any, **weitere: Any) -> Any:
    RECORDER["aufrufe"].append(("verlauf", start, ende, list(ids), dict(weitere)))
    liefern = RECORDER.get("verlauf")
    return liefern(start, ende, list(ids)) if liefern else {}


def installieren() -> None:
    _modul("voluptuous", Schema=Schema, Required=Required, Optional=Optional, In=_durchreichen, All=_durchreichen,
           Coerce=_durchreichen, Range=_durchreichen, Invalid=Exception)
    _modul("homeassistant")
    _modul("homeassistant.core", HomeAssistant=FakeHass, callback=callback, ServiceCall=object, ServiceResponse=dict,
           SupportsResponse=SupportsResponse, Event=Event)
    _modul("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ServiceValidationError=ServiceValidationError)
    _modul("homeassistant.const", MATCH_ALL="*", Platform=Platform, UnitOfTemperature=UnitOfTemperature)
    _modul("homeassistant.util.dt", now=lambda: UHR.jetzt, utcnow=lambda: UHR.jetzt.astimezone(dt.UTC),
           parse_datetime=lambda t: dt.datetime.fromisoformat(t), get_default_time_zone=lambda: ZEITZONE)
    _modul("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigEntryState=ConfigEntryState, ConfigFlow=ConfigFlow,
           ConfigFlowResult=dict, OptionsFlow=OptionsFlow)
    _modul("homeassistant.helpers.selector", BooleanSelector=_Selektor, NumberSelector=_Selektor, NumberSelectorConfig=_Konfig,
           NumberSelectorMode=StrEnum("NumberSelectorMode", {"BOX": "box"}), TextSelector=_Selektor, TextSelectorConfig=_Konfig,
           EntitySelector=_Selektor, EntitySelectorConfig=_Konfig)
    _modul("homeassistant.helpers.device_registry", DeviceEntryType=DeviceEntryType, DeviceInfo=DeviceInfo,
           async_get=lambda hass: types.SimpleNamespace(async_get=lambda _id: getattr(hass, "geraete", {}).get(_id)))
    _modul("homeassistant.helpers.entity_registry", async_get=_entitaeten_register,
           async_entries_for_config_entry=lambda reg, entry_id: [e for e in list(reg.entities.values())
                                                                 if getattr(e, "config_entry_id", None) == entry_id],
           async_entries_for_device=lambda reg, device_id: [], EVENT_ENTITY_REGISTRY_UPDATED="entity_registry_updated")
    _modul("homeassistant.helpers.area_registry", async_get=lambda hass: types.SimpleNamespace(
        async_get_area=lambda _id: None, async_list_areas=lambda: []))
    _modul("homeassistant.helpers.floor_registry", async_get=lambda hass: types.SimpleNamespace(async_get_floor=lambda _id: None))
    _modul("homeassistant.helpers.config_validation", config_entry_only_config_schema=lambda d: None, string=str, boolean=bool)
    _modul("homeassistant.helpers.typing", ConfigType=dict)
    _modul("homeassistant.helpers.dispatcher", async_dispatcher_send=async_dispatcher_send,
           async_dispatcher_connect=async_dispatcher_connect)
    _modul("homeassistant.helpers.start", async_at_started=lambda hass, aktion: (aktion(hass), lambda: None)[1])
    _modul("homeassistant.helpers.event", async_call_later=lambda *a, **k: (lambda: None),
           async_track_time_change=lambda *a, **k: (lambda: None), async_track_time_interval=lambda *a, **k: (lambda: None),
           async_track_state_change_event=async_track_state_change_event)
    _modul("homeassistant.helpers.storage", Store=Store)
    _modul("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=Any)
    _modul("homeassistant.components.recorder", get_instance=lambda hass: hass, history=types.SimpleNamespace(
        get_significant_states=_verlauf))
    _modul("homeassistant.components.recorder.statistics", statistics_during_period=_statistik)
    _modul("homeassistant.components.sensor", SensorEntity=SensorEntity, SensorDeviceClass=SensorDeviceClass,
           SensorStateClass=SensorStateClass)
    _modul("homeassistant.components.button", ButtonEntity=ButtonEntity)
    _modul("homeassistant.components.number", NumberEntity=NumberEntity, NumberMode=NumberMode)
    _modul("homeassistant.components.frontend", add_extra_js_url=lambda hass, url: None, remove_extra_js_url=lambda hass, url: None)
    _modul("homeassistant.components.http", StaticPathConfig=lambda *a: a, HomeAssistantView=HomeAssistantView, KEY_HASS="hass")
    _modul("homeassistant.components.image", ImageEntity=ImageEntity)
    _modul("homeassistant.components.energy.data", async_get_manager=None)
