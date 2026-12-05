"""Tests ohne Home Assistant: Das Paket wird ohne seine ``__init__.py`` geladen (die braucht Home Assistant).

Für die Teile, die Home Assistant brauchen (Einrichtung, Entitäten, Ablauf), stehen Attrappen bereit.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
import types
from pathlib import Path

import pytest

HIER = Path(__file__).resolve().parent
PAKET = HIER.parent / "custom_components" / "pebs_grundlast"
sys.path.insert(0, str(HIER))

import ha_attrappe  # noqa: E402

ha_attrappe.installieren()
if "pebs_grundlast" not in sys.modules:
    paket = types.ModuleType("pebs_grundlast")
    paket.__path__ = [str(PAKET)]  # type: ignore[attr-defined]
    sys.modules["pebs_grundlast"] = paket


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """async-Tests ohne Zusatzpaket: jeweils in einer eigenen Ereignisschleife ausführen."""
    if inspect.iscoroutinefunction(pyfuncitem.obj):
        argumente = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
        asyncio.run(pyfuncitem.obj(**argumente))
        return True
    return None
