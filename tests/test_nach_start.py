"""nach_start.py: Zeitgeber laufen erst, wenn Home Assistant fertig gestartet ist, und lassen sich jederzeit abmelden."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
from typing import Any

import pytest

DATEI = next((Path(__file__).resolve().parents[1] / "custom_components").glob("*/nach_start.py"))


class Hass:
    def __init__(self, laeuft: bool) -> None:
        self.laeuft = laeuft
        self.wartend: list[Any] = []
        self.geplant: list[tuple[Any, ...]] = []

    def fertig(self) -> None:
        self.laeuft = True
        for aktion in self.wartend:
            aktion(self)
        self.wartend.clear()


def _planen(hass: Hass, eintrag: tuple[Any, ...]) -> Any:
    hass.geplant.append(eintrag)
    return lambda: hass.geplant.remove(eintrag) if eintrag in hass.geplant else None


def _at_started(hass: Hass, aktion: Any) -> Any:
    if hass.laeuft:
        aktion(hass)
        return lambda: None
    hass.wartend.append(aktion)
    return lambda: hass.wartend.remove(aktion) if aktion in hass.wartend else None


@pytest.fixture
def modul(monkeypatch: pytest.MonkeyPatch) -> Any:
    event = types.ModuleType("homeassistant.helpers.event")
    event.async_call_later = lambda hass, s, aktion: _planen(hass, ("spaeter", s, aktion))
    event.async_track_time_interval = lambda hass, aktion, i, **w: _planen(hass, ("takt", i, aktion, w))
    start = types.ModuleType("homeassistant.helpers.start")
    start.async_at_started = _at_started
    helpers = types.ModuleType("homeassistant.helpers")
    helpers.event, helpers.start = event, start
    core = types.ModuleType("homeassistant.core")
    core.callback, core.HomeAssistant = (lambda f: f), object
    ha = types.ModuleType("homeassistant")
    for m in (ha, core, helpers, event, start):
        monkeypatch.setitem(sys.modules, m.__name__, m)
    spec = importlib.util.spec_from_file_location("nach_start_test", DATEI)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_im_betrieb_sofort(modul: Any) -> None:
    hass = Hass(True)
    ab = modul.async_call_later(hass, 45, print)
    assert hass.geplant == [("spaeter", 45, print)]
    ab()
    ab()  # zweimal abmelden stört nicht
    assert hass.geplant == []


def test_waehrend_des_starts_erst_danach(modul: Any) -> None:
    hass = Hass(False)
    modul.async_call_later(hass, 45, print)
    ab = modul.async_track_time_interval(hass, print, 60, name="Takt")
    assert hass.geplant == []
    hass.fertig()
    assert hass.geplant == [("spaeter", 45, print), ("takt", 60, print, {"name": "Takt"})]
    ab()
    assert hass.geplant == [("spaeter", 45, print)]


def test_vor_dem_start_abgemeldet(modul: Any) -> None:
    hass = Hass(False)
    modul.async_call_later(hass, 45, print)()
    hass.fertig()
    assert hass.geplant == []


def test_ueberall_benutzt() -> None:
    """Kein Modul der Integration nimmt die Zeitgeber direkt aus Home Assistant."""
    for datei in DATEI.parent.glob("*.py"):
        if datei == DATEI:
            continue
        text = datei.read_text(encoding="utf-8")
        block = text.partition("from homeassistant.helpers.event import")[2]
        block = block.partition(")" if block.lstrip().startswith("(") else "\n")[0]
        assert "async_call_later" not in block and "async_track_time_interval" not in block, datei.name
