# Version: 2026-12-08 - Gemensamma testhjälpare för både CI-venv och HA Core ha-venv
"""Testhjälpare som laddar HA-testverktyg dynamiskt utan hårda plugin-importer."""

from __future__ import annotations

import importlib
import json
from datetime import datetime
from types import ModuleType
from typing import Any

from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import restore_state as rs
from homeassistant.helpers.json import JSONEncoder
from homeassistant.util import dt as dt_util

from custom_components.nameday.const import (
    CONF_API_PROVIDER,
    CONF_BASE_URL,
    CONF_COUNTRY,
    CONF_EMPTY_TEXT,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_COUNTRY,
    DEFAULT_EMPTY_TEXT,
    DEFAULT_NAME,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DEFAULT_URL_SVENSKA_DAGAR,
    DOMAIN,
    PROVIDER_SVENSKA_DAGAR,
)


def _load_ha_test_common() -> ModuleType:
    """Ladda testmodulen 'common' från aktivt Home Assistant-testplugin.

    Returns:
        Modulen med MockConfigEntry, async_fire_time_changed och mock_restore_cache.

    Raises:
        RuntimeError: Om inget Home Assistant-testbibliotek finns tillgängligt.
    """
    for module_name in (
        "pytest_homeassistant_custom_component.common",
        "pytest_homeassistant.common",
        "tests.common",
    ):
        try:
            return importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue
    raise RuntimeError("Kunde inte ladda Home Assistants testmodul 'common'")


def create_mock_entry(
    title: str = DEFAULT_NAME,
    entry_id: str | None = None,
    **overrides: Any,
) -> Any:
    """Skapa en MockConfigEntry för Namnsdag med angivna testvärden.

    Args:
        title: Visningsnamn för konfigurationsposten.
        entry_id: Valfritt fast entry_id (t.ex. för RestoreSensor-tester).
        **overrides: Valfria överskrivningar för provider, base_url, country m.m.

    Returns:
        En instans av MockConfigEntry redo att läggas till i hass.
    """
    common = _load_ha_test_common()
    provider = str(overrides.get("provider", PROVIDER_SVENSKA_DAGAR))
    base_url = str(overrides.get("base_url", DEFAULT_URL_SVENSKA_DAGAR))
    country = str(overrides.get("country", DEFAULT_COUNTRY))
    resolved_unique_id = str(
        overrides.get("unique_id", f"{provider}:{country}:{base_url.lower()}")
    )
    kwargs: dict[str, Any] = {
        "domain": DOMAIN,
        "title": title,
        "unique_id": resolved_unique_id,
        "data": {
            CONF_NAME: title,
            CONF_API_PROVIDER: provider,
            CONF_BASE_URL: base_url,
            CONF_COUNTRY: country,
            CONF_API_KEY: str(overrides.get("api_key", "")),
            CONF_EMPTY_TEXT: str(overrides.get("empty_text", DEFAULT_EMPTY_TEXT)),
            CONF_UPDATE_INTERVAL_HOURS: int(
                overrides.get("update_interval_hours", DEFAULT_UPDATE_INTERVAL_HOURS)
            ),
        },
    }
    if entry_id is not None:
        kwargs["entry_id"] = entry_id
    return common.MockConfigEntry(**kwargs)


def fire_time_changed(hass: HomeAssistant, when: datetime) -> None:
    """Simulera att klockan i Home Assistant passerar en viss tidpunkt.

    Args:
        hass: Home Assistant-kärninstansen.
        when: Tidpunkten som ska skickas på händelsebussen.
    """
    common = _load_ha_test_common()
    common.async_fire_time_changed(hass, when)


def seed_restore_cache(hass: HomeAssistant, states: list[State]) -> None:
    """Förladda RestoreState-cachen för både äldre och nyare Home Assistant Core.

    Nyare versioner av Home Assistant Core (Stable & Dev i GitHub Actions) lagrar
    sparade tillstånd i last_states_by_entity_registry_id samt
    last_states_by_entity_id istället för det äldre attributet last_states som
    pytest-homeassistant-custom-component skriver till.

    Args:
        hass: Home Assistant-kärninstansen.
        states: Sparade State-objekt som RestoreSensor ska läsa vid uppstart.
    """
    data: Any = rs.async_get(hass)
    now = dt_util.utcnow()
    ent_reg = er.async_get(hass)

    legacy_last_states: dict[str, rs.StoredState] = {}
    by_entity_id: dict[str, rs.StoredState] = {}
    by_registry_id: dict[str, rs.StoredState] = {}

    for state in states:
        restored_state = state.as_dict()
        serialized_state = {
            **restored_state,
            "attributes": json.loads(
                json.dumps(restored_state["attributes"], cls=JSONEncoder)
            ),
        }
        stored: Any = rs.StoredState.from_dict(
            {"state": serialized_state, "last_seen": now}
        )
        legacy_last_states[state.entity_id] = stored

        reg_entry = ent_reg.async_get(state.entity_id)
        if reg_entry is not None and hasattr(stored, "entity_registry_id"):
            stored.entity_registry_id = reg_entry.id
            by_registry_id[reg_entry.id] = stored
        else:
            by_entity_id[state.entity_id] = stored

    if hasattr(data, "last_states"):
        data.last_states = legacy_last_states
    if hasattr(data, "last_states_by_entity_id"):
        data.last_states_by_entity_id = by_entity_id
    if hasattr(data, "last_states_by_entity_registry_id"):
        data.last_states_by_entity_registry_id = by_registry_id
