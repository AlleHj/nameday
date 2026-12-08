# Version: 2026-12-08 - DataUpdateCoordinator och dataklasser för dagens och morgondagens namnsdag
"""Koordinator som hämtar och håller samman dagens och morgondagens namnsdagar."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import NamedayApiClient, NamedayApiError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NamedayDayData:
    """Representerar namnsdagsdata för ett specifikt kalenderdatum."""

    date: date
    names: tuple[str, ...]
    source: str


@dataclass(frozen=True, slots=True)
class NamedaySnapshot:
    """Sammanhållen ögonblicksbild för dagens och morgondagens namnsdagar."""

    today: NamedayDayData
    tomorrow: NamedayDayData


class NamedayDataUpdateCoordinator(DataUpdateCoordinator[NamedaySnapshot]):
    """Koordinator som periodiskt samt vid midnatt uppdaterar namnsdagsdata."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: NamedayApiClient,
        update_interval_hours: int,
    ) -> None:
        """Initiera namnsdagskoordinatorn med klient och pollningsintervall.

        Args:
            hass: Home Assistant-kärninstansen.
            config_entry: Den aktiva konfigurationsposten.
            client: Konfigurerad asynkron API-klient.
            update_interval_hours: Pollningsintervall i antal timmar.
        """
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN}_{config_entry.entry_id}",
            update_interval=timedelta(hours=update_interval_hours),
        )
        self.client = client

    async def _async_update_data(self) -> NamedaySnapshot:
        """Hämta dagens och morgondagens namnsdagar parallellt utifrån lokal HA-tid.

        Returns:
            En NamedaySnapshot med data för både idag och imorgon.

        Raises:
            UpdateFailed: Om något av API-anropen misslyckas.
        """
        today_date = dt_util.now().date()
        tomorrow_date = today_date + timedelta(days=1)

        try:
            today_names, tomorrow_names = await asyncio.gather(
                self.client.async_get_nameday(today_date),
                self.client.async_get_nameday(tomorrow_date),
            )
        except NamedayApiError as err:
            raise UpdateFailed(f"Kunde inte uppdatera namnsdagar: {err}") from err

        return NamedaySnapshot(
            today=NamedayDayData(
                date=today_date,
                names=today_names,
                source=self.client.provider,
            ),
            tomorrow=NamedayDayData(
                date=tomorrow_date,
                names=tomorrow_names,
                source=self.client.provider,
            ),
        )

    async def async_midnight_refresh(self) -> None:
        """Uppdatera namnsdagar vid dygnsomslag och tvinga datumkontroll hos lyssnare.

        Om API:et låg nere redan före midnatt (False -> False) undertrycker
        DataUpdateCoordinator normalt lyssnaranropet, så vi anropar explicit
        async_update_listeners() för att ogiltigförklara gårdagens cache.
        """
        await self.async_refresh()
        if not self.last_update_success:
            self.async_update_listeners()
