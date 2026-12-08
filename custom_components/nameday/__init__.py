# Version: 2026-12-08 - Livscykelhantering, runtime_data och midnattsuppdatering för Namnsdag
"""Initiering och livscykelhantering för Namnsdag-integrationen."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_change

from .api import NamedayApiClient
from .const import (
    CONF_API_PROVIDER,
    CONF_BASE_URL,
    CONF_COUNTRY,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_API_PROVIDER,
    DEFAULT_COUNTRY,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DEFAULT_URL_SVENSKA_DAGAR,
)
from .coordinator import NamedayDataUpdateCoordinator

PLATFORMS: Final[list[Platform]] = [Platform.SENSOR]


@dataclass(slots=True)
class NamedayRuntimeData:
    """Körtidsdata som lagras typat på entry.runtime_data."""

    client: NamedayApiClient
    coordinator: NamedayDataUpdateCoordinator


type NamedayConfigEntry = ConfigEntry[NamedayRuntimeData]


def get_effective_entry_config(entry: ConfigEntry) -> dict[str, Any]:
    """Slå samman grunddata och options till en effektiv konfiguration.

    Args:
        entry: Konfigurationsposten som ska läsas.

    Returns:
        Ett uppslagsverk där värden i options har företräde framför data.
    """
    return {**entry.data, **entry.options}


async def _async_reload_entry(
    hass: HomeAssistant, updated_entry: NamedayConfigEntry
) -> None:
    """Ladda om konfigurationsposten automatiskt när inställningar ändras.

    Args:
        hass: Home Assistant-kärninstansen.
        updated_entry: Konfigurationsposten vars options har uppdaterats.
    """
    await hass.config_entries.async_reload(updated_entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: NamedayConfigEntry) -> bool:
    """Konfigurera en Namnsdag-instans från en konfigurationspost.

    Args:
        hass: Home Assistant-kärninstansen.
        entry: Den aktiva konfigurationsposten.

    Returns:
        True när koordinator, sensorplattform och tidslyssnare har satts upp.
    """
    effective = get_effective_entry_config(entry)
    client = NamedayApiClient(
        session=async_get_clientsession(hass),
        provider=str(effective.get(CONF_API_PROVIDER, DEFAULT_API_PROVIDER)),
        base_url=str(effective.get(CONF_BASE_URL, DEFAULT_URL_SVENSKA_DAGAR)),
        country=str(effective.get(CONF_COUNTRY, DEFAULT_COUNTRY)),
        api_key=str(effective.get(CONF_API_KEY, "")),
    )
    coordinator = NamedayDataUpdateCoordinator(
        hass=hass,
        config_entry=entry,
        client=client,
        update_interval_hours=int(
            effective.get(CONF_UPDATE_INTERVAL_HOURS, DEFAULT_UPDATE_INTERVAL_HOURS)
        ),
    )

    # Använd async_refresh() istället för async_config_entry_first_refresh() så att
    # sensorplattformen laddas även om nätverket ligger nere vid HA-omstart, vilket
    # låter RestoreSensor återställa redan känd namnsdag för innevarande dygn.
    await coordinator.async_refresh()

    entry.runtime_data = NamedayRuntimeData(client=client, coordinator=coordinator)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    @callback
    def _handle_midnight_refresh(_now: datetime) -> None:
        """Trigga omedelbar uppdatering av namnsdagar strax efter dygnsomslag."""
        entry.async_create_task(
            hass,
            coordinator.async_midnight_refresh(),
            "nameday_midnight_refresh",
        )

    # Uppdatera automatiskt kl. 00:00:05 lokal tid när nytt dygn inträder
    entry.async_on_unload(
        async_track_time_change(
            hass,
            _handle_midnight_refresh,
            hour=0,
            minute=0,
            second=5,
        )
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    return True


async def async_unload_entry(hass: HomeAssistant, entry: NamedayConfigEntry) -> bool:
    """Ladda ur en konfigurationspost för Namnsdag och städa alla lyssnare.

    Args:
        hass: Home Assistant-kärninstansen.
        entry: Den konfigurationspost som ska laddas ur.

    Returns:
        True om alla plattformar laddades ur korrekt.
    """
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
