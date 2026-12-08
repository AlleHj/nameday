# Version: 2026-12-08 - Enhetstester för koordinator, runtime_data, midnattslyssnare och omladdning
"""Enhetstester för coordinator.py och __init__.py (Task 3)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.nameday import NamedayRuntimeData
from custom_components.nameday.api import NamedayCannotConnectError
from custom_components.nameday.const import (
    CONF_API_PROVIDER,
    CONF_BASE_URL,
    CONF_COUNTRY,
    CONF_EMPTY_TEXT,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_URL_ABALIN,
    DOMAIN,
    PROVIDER_ABALIN,
)
from tests.helpers import create_mock_entry, fire_time_changed


async def test_setup_runtime_data_midnight_refresh_and_unload(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Verifiera runtime_data, midnattsuppdatering kl. 00:00:05 och ren urladdning."""
    await hass.config.async_set_time_zone("Europe/Stockholm")
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 12, 8, 23, 59, 50, tzinfo=tz))

    names_by_date: dict[date, tuple[str, ...]] = {
        date(2026, 12, 8): ("Virginia",),
        date(2026, 12, 9): ("Anna",),
        date(2026, 12, 10): ("Malin", "Malena"),
    }

    async def _fake_get_nameday(target_date: date) -> tuple[str, ...]:
        """Returnera testnamn utifrån efterfrågat kalenderdatum."""
        return names_by_date[target_date]

    entry = create_mock_entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=_fake_get_nameday),
    ) as mock_get:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        assert entry.state is ConfigEntryState.LOADED
        assert DOMAIN not in hass.data
        assert isinstance(entry.runtime_data, NamedayRuntimeData)

        snapshot = entry.runtime_data.coordinator.data
        assert snapshot is not None
        assert snapshot.today.date == date(2026, 12, 8)
        assert snapshot.today.names == ("Virginia",)
        assert snapshot.tomorrow.date == date(2026, 12, 9)
        assert snapshot.tomorrow.names == ("Anna",)
        assert mock_get.await_count == 2

        midnight_plus_5 = datetime(2026, 12, 9, 0, 0, 5, tzinfo=tz)
        freezer.move_to(midnight_plus_5)
        fire_time_changed(hass, midnight_plus_5)
        await hass.async_block_till_done()

        updated = entry.runtime_data.coordinator.data
        assert updated is not None
        assert updated.today.date == date(2026, 12, 9)
        assert updated.today.names == ("Anna",)
        assert updated.tomorrow.date == date(2026, 12, 10)
        assert updated.tomorrow.names == ("Malin", "Malena")
        assert mock_get.await_count == 4

        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.NOT_LOADED

        next_midnight = datetime(2026, 12, 10, 0, 0, 5, tzinfo=tz)
        freezer.move_to(next_midnight)
        fire_time_changed(hass, next_midnight)
        await hass.async_block_till_done()
        assert mock_get.await_count == 4


async def test_setup_stays_loaded_on_initial_api_error_and_reloads_on_options(
    hass: HomeAssistant,
    expected_error_log_patterns: list[str],
) -> None:
    """Verifiera att offline-uppstart inte kastar ConfigEntryNotReady samt options-reload."""
    expected_error_log_patterns.append("Kunde inte uppdatera namnsdagar")

    entry = create_mock_entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=NamedayCannotConnectError("Offline vid start")),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.coordinator.last_update_success is False
    assert entry.runtime_data.coordinator.data is None

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(return_value=("Virginia",)),
    ):
        hass.config_entries.async_update_entry(
            entry,
            options={
                CONF_API_PROVIDER: PROVIDER_ABALIN,
                CONF_BASE_URL: DEFAULT_URL_ABALIN,
                CONF_COUNTRY: "se",
                CONF_API_KEY: "token",
                CONF_EMPTY_TEXT: "Ingen",
                CONF_UPDATE_INTERVAL_HOURS: 12,
            },
        )
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.client.provider == PROVIDER_ABALIN
    assert entry.runtime_data.coordinator.update_interval == timedelta(hours=12)
    assert entry.runtime_data.coordinator.last_update_success is True
