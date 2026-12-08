# Version: 2026-12-08 - Enhetstester för namnsdagssensorer, attribut och RestoreSensor
"""Enhetstester för sensor.py (Task 4)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import (
    ATTR_FRIENDLY_NAME,
    ATTR_ICON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.util import dt as dt_util

from custom_components.nameday.api import NamedayCannotConnectError
from custom_components.nameday.const import (
    ATTR_DATE,
    ATTR_HAS_NAMEDAY,
    ATTR_NAMES,
    ATTR_SOURCE,
    DEFAULT_EMPTY_TEXT,
    DEFAULT_URL_ABALIN,
    DOMAIN,
    INTEGRATION_VERSION,
    PROVIDER_ABALIN,
    PROVIDER_SVENSKA_DAGAR,
)
from custom_components.nameday.sensor import SENSOR_SPECS, NamedaySensor
from tests.helpers import create_mock_entry, fire_time_changed, seed_restore_cache


def _find_sensor_entity_ids(hass: HomeAssistant, entry_id: str) -> tuple[str, str]:
    """Slå upp entity_id för today- och tomorrow-sensorerna via entitetsregistret.

    Args:
        hass: Home Assistant-kärninstansen.
        entry_id: Konfigurationspostens entry_id.

    Returns:
        En tupel (today_entity_id, tomorrow_entity_id).
    """
    ent_reg = er.async_get(hass)
    today_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_today")
    tomorrow_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_tomorrow")
    assert today_id is not None
    assert tomorrow_id is not None
    return today_id, tomorrow_id


def _extract_custom_attributes(state: State) -> dict[str, Any]:
    """Filtrera ut sensorns egna attribut utan Home Assistants standardnycklar.

    Args:
        state: Tillståndsobjektet från hass.states.

    Returns:
        Ett uppslagsverk med enbart sensorns egna extra_state_attributes.
    """
    return {
        key: val
        for key, val in state.attributes.items()
        if key not in (ATTR_FRIENDLY_NAME, ATTR_ICON)
    }


async def test_sensors_values_pure_attributes_and_device_info(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Verifiera sensorernas värden, namnsdagsfria dagar, rena attribut och DeviceInfo."""
    await hass.config.async_set_time_zone("Europe/Stockholm")
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 1, 1, 10, 0, 0, tzinfo=tz))

    names_by_date: dict[date, tuple[str, ...]] = {
        date(2026, 1, 1): (),
        date(2026, 1, 2): ("Svea",),
        date(2026, 1, 3): ("Alfred", "Alfrida"),
    }

    entry = create_mock_entry()
    entry.add_to_hass(hass)

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=lambda d: names_by_date[d]),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        today_id, tomorrow_id = _find_sensor_entity_ids(hass, entry.entry_id)
        today_state = hass.states.get(today_id)
        tomorrow_state = hass.states.get(tomorrow_id)
        assert today_state is not None
        assert tomorrow_state is not None

        assert today_state.state == "(ingen namnsdag)"
        assert _extract_custom_attributes(today_state) == {
            ATTR_DATE: "2026-01-01",
            ATTR_NAMES: [],
            ATTR_HAS_NAMEDAY: False,
            ATTR_SOURCE: PROVIDER_SVENSKA_DAGAR,
        }

        assert tomorrow_state.state == "Svea"
        assert _extract_custom_attributes(tomorrow_state) == {
            ATTR_DATE: "2026-01-02",
            ATTR_NAMES: ["Svea"],
            ATTR_HAS_NAMEDAY: True,
            ATTR_SOURCE: PROVIDER_SVENSKA_DAGAR,
        }

        midnight = datetime(2026, 1, 2, 0, 0, 5, tzinfo=tz)
        freezer.move_to(midnight)
        fire_time_changed(hass, midnight)
        await hass.async_block_till_done()

        tomorrow_jan3 = hass.states.get(tomorrow_id)
        assert tomorrow_jan3 is not None
        assert tomorrow_jan3.state == "Alfred, Alfrida"
        assert tomorrow_jan3.attributes[ATTR_NAMES] == ["Alfred", "Alfrida"]

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    assert devices[0].entry_type is DeviceEntryType.SERVICE
    assert devices[0].manufacturer == "Svenska Dagar API"
    assert devices[0].model == "Namnsdagstjänst"
    assert devices[0].sw_version == INTEGRATION_VERSION


async def test_same_day_cache_resilience_and_midnight_expiry_on_outage(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    expected_error_log_patterns: list[str],
) -> None:
    """Verifiera att cachat värde hålls samma dygn men löper ut vid midnatt vid avbrott."""
    expected_error_log_patterns.append("Kunde inte uppdatera namnsdagar")
    await hass.config.async_set_time_zone("Europe/Stockholm")
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 12, 8, 12, 0, 0, tzinfo=tz))

    entry = create_mock_entry(
        title="Abalin SE",
        provider=PROVIDER_ABALIN,
        base_url=DEFAULT_URL_ABALIN,
    )
    entry.add_to_hass(hass)

    initial_names = {
        date(2026, 12, 8): ("Virginia",),
        date(2026, 12, 9): ("Anna",),
    }

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=lambda d: initial_names[d]),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    today_id, tomorrow_id = _find_sensor_entity_ids(hass, entry.entry_id)
    assert hass.states.get(today_id).state == "Virginia"

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=NamedayCannotConnectError("Tillfälligt avbrott")),
    ):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

        assert hass.states.get(today_id).state == "Virginia"
        assert hass.states.get(tomorrow_id).state == "Anna"

        midnight = datetime(2026, 12, 9, 0, 0, 5, tzinfo=tz)
        freezer.move_to(midnight)
        fire_time_changed(hass, midnight)
        await hass.async_block_till_done()

        assert hass.states.get(today_id).state == STATE_UNAVAILABLE
        assert hass.states.get(tomorrow_id).state == STATE_UNAVAILABLE

    recovered_names = {
        date(2026, 12, 9): ("Anna",),
        date(2026, 12, 10): ("Malin", "Malena"),
    }
    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=lambda d: recovered_names[d]),
    ):
        await entry.runtime_data.coordinator.async_refresh()
        await hass.async_block_till_done()

    assert hass.states.get(today_id).state == "Anna"
    assert hass.states.get(tomorrow_id).state == "Malin, Malena"


async def test_restore_sensor_matching_date_and_fallback_parsing(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    expected_error_log_patterns: list[str],
) -> None:
    """Verifiera RestoreSensor vid offline-omstart när sparat datum matchar idag/imorgon."""
    expected_error_log_patterns.append("Kunde inte uppdatera namnsdagar")
    await hass.config.async_set_time_zone("Europe/Stockholm")
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 12, 25, 8, 0, 0, tzinfo=tz))

    entry = create_mock_entry(entry_id="restore_test_entry")
    entry.add_to_hass(hass)

    ent_reg = er.async_get(hass)
    today_reg = ent_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_today",
        config_entry=entry,
        suggested_object_id="namnsdag_dagens",
    )
    tomorrow_reg = ent_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_tomorrow",
        config_entry=entry,
        suggested_object_id="namnsdag_morgondagens",
    )

    seed_restore_cache(
        hass,
        [
            State(
                today_reg.entity_id,
                DEFAULT_EMPTY_TEXT,
                {ATTR_DATE: "2026-12-25"},
            ),
            State(
                tomorrow_reg.entity_id,
                "Stefan, Staffan",
                {
                    ATTR_DATE: "2026-12-26",
                    ATTR_SOURCE: PROVIDER_SVENSKA_DAGAR,
                },
            ),
        ],
    )

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=NamedayCannotConnectError("Offline vid omstart")),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    today_state = hass.states.get(today_reg.entity_id)
    tomorrow_state = hass.states.get(tomorrow_reg.entity_id)
    assert today_state is not None
    assert tomorrow_state is not None

    assert today_state.state == DEFAULT_EMPTY_TEXT
    assert today_state.attributes[ATTR_NAMES] == []
    assert today_state.attributes[ATTR_HAS_NAMEDAY] is False
    assert today_state.attributes[ATTR_SOURCE] == PROVIDER_SVENSKA_DAGAR

    assert tomorrow_state.state == "Stefan, Staffan"
    assert tomorrow_state.attributes[ATTR_NAMES] == ["Stefan", "Staffan"]
    assert tomorrow_state.attributes[ATTR_HAS_NAMEDAY] is True


async def test_restore_sensor_with_names_list_and_stale_date_rejection(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    expected_error_log_patterns: list[str],
) -> None:
    """Verifiera RestoreSensor med names-lista samt avvisning av föråldrat datum."""
    expected_error_log_patterns.append("Kunde inte uppdatera namnsdagar")
    await hass.config.async_set_time_zone("Europe/Stockholm")
    tz = dt_util.get_default_time_zone()
    freezer.move_to(datetime(2026, 12, 8, 9, 0, 0, tzinfo=tz))

    entry = create_mock_entry(entry_id="restore_stale_entry")
    entry.add_to_hass(hass)

    ent_reg = er.async_get(hass)
    today_reg = ent_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_today",
        config_entry=entry,
        suggested_object_id="namnsdag_idag_lista",
    )
    tomorrow_reg = ent_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{entry.entry_id}_tomorrow",
        config_entry=entry,
        suggested_object_id="namnsdag_imorgon_gammal",
    )

    # Today har korrekt datum och names-lista, Tomorrow har utgånget gårdagsdatum
    seed_restore_cache(
        hass,
        [
            State(
                today_reg.entity_id,
                "Virginia",
                {
                    ATTR_DATE: "2026-12-08",
                    ATTR_NAMES: ["Virginia"],
                    ATTR_SOURCE: PROVIDER_SVENSKA_DAGAR,
                },
            ),
            State(
                tomorrow_reg.entity_id,
                "Virginia",
                {
                    ATTR_DATE: "2026-12-08",
                    ATTR_NAMES: ["Virginia"],
                },
            ),
        ],
    )

    with patch(
        "custom_components.nameday.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=NamedayCannotConnectError("Offline")),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert hass.states.get(today_reg.entity_id).state == "Virginia"
    assert hass.states.get(tomorrow_reg.entity_id).state == STATE_UNAVAILABLE

    offline_sensor = NamedaySensor(
        coordinator=entry.runtime_data.coordinator,
        entry=entry,
        spec=SENSOR_SPECS[1],
    )
    assert offline_sensor.available is False
    assert offline_sensor.native_value is None
    assert offline_sensor.extra_state_attributes is None
