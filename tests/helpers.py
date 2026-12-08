# Version: 2026-12-08 - Gemensamma testhjälpare för både CI-venv och HA Core ha-venv
"""Testhjälpare som laddar HA-testverktyg dynamiskt utan hårda plugin-importer."""

from __future__ import annotations

import importlib
from datetime import datetime
from types import ModuleType
from typing import Any

from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import HomeAssistant, State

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
    """Förladda Home Assistants RestoreState-cache inför uppstartstest.

    Args:
        hass: Home Assistant-kärninstansen.
        states: Sparade State-objekt som RestoreSensor ska läsa vid uppstart.
    """
    common = _load_ha_test_common()
    common.mock_restore_cache(hass, states)
