# Version: 2026-12-08 - Dagens och morgondagens namnsdagssensorer med RestoreSensor
"""Sensorplattform som exponerar dagens och morgondagens namnsdagar."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorEntityDescription,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import NamedayConfigEntry, get_effective_entry_config
from .const import (
    ATTR_DATE,
    ATTR_HAS_NAMEDAY,
    ATTR_NAMES,
    ATTR_SOURCE,
    CONF_API_PROVIDER,
    CONF_EMPTY_TEXT,
    DEFAULT_API_PROVIDER,
    DEFAULT_EMPTY_TEXT,
    DOMAIN,
    INTEGRATION_VERSION,
    PROVIDER_SVENSKA_DAGAR,
)
from .coordinator import (
    NamedayDataUpdateCoordinator,
    NamedayDayData,
    NamedaySnapshot,
)


@dataclass(frozen=True, slots=True)
class NamedaySensorSpec:
    """Specifikation som kopplar en SensorEntityDescription till rätt kalenderdygn."""

    description: SensorEntityDescription
    day_offset: int
    select_fn: Callable[[NamedaySnapshot], NamedayDayData]


SENSOR_SPECS: Final[tuple[NamedaySensorSpec, ...]] = (
    NamedaySensorSpec(
        description=SensorEntityDescription(
            key="today",
            translation_key="today",
            icon="mdi:calendar-star",
        ),
        day_offset=0,
        select_fn=lambda snapshot: snapshot.today,
    ),
    NamedaySensorSpec(
        description=SensorEntityDescription(
            key="tomorrow",
            translation_key="tomorrow",
            icon="mdi:calendar-arrow-right",
        ),
        day_offset=1,
        select_fn=lambda snapshot: snapshot.tomorrow,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NamedayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sätt upp sensorerna för dagens och morgondagens namnsdag.

    Args:
        hass: Home Assistant-kärninstansen.
        entry: Den aktiva konfigurationsposten med runtime_data.
        async_add_entities: Callback för att lägga till entiteter i Home Assistant.
    """
    _ = hass
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        NamedaySensor(
            coordinator=coordinator,
            entry=entry,
            spec=spec,
        )
        for spec in SENSOR_SPECS
    )


class NamedaySensor(
    CoordinatorEntity[NamedayDataUpdateCoordinator],
    RestoreSensor,
):
    """Sensor som visar namnsdagsbarn för ett specifikt relativt dygn."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: NamedayDataUpdateCoordinator,
        entry: NamedayConfigEntry,
        spec: NamedaySensorSpec,
    ) -> None:
        """Initiera namnsdagssensorn med koordinator, enhetsinfo och konfiguration.

        Args:
            coordinator: Namnsdagskoordinatorn som levererar snapshots.
            entry: Den aktiva konfigurationsposten.
            spec: Sensorspecifikation för idag eller imorgon.
        """
        super().__init__(coordinator)
        self.entity_description = spec.description
        self._spec = spec

        effective = get_effective_entry_config(entry)
        provider = str(effective.get(CONF_API_PROVIDER, DEFAULT_API_PROVIDER))
        self._provider = provider
        self._empty_text = str(effective.get(CONF_EMPTY_TEXT, DEFAULT_EMPTY_TEXT))

        self._attr_unique_id = f"{entry.entry_id}_{spec.description.key}"
        manufacturer = (
            "Svenska Dagar API"
            if provider == PROVIDER_SVENSKA_DAGAR
            else "Abalin Nameday API"
        )
        sw_version: str | None = INTEGRATION_VERSION
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer=manufacturer,
            model="Namnsdagstjänst",
            sw_version=sw_version,
        )

        # Cacha senaste giltiga dagsdata för datumkontrollerad motståndskraft vid avbrott
        self._cached_day_data: NamedayDayData | None = (
            spec.select_fn(coordinator.data) if coordinator.data is not None else None
        )

    def _target_date(self) -> date:
        """Beräkna det kalenderdatum i lokal HA-tid som sensorn representerar.

        Returns:
            Dagens datum (offset 0) eller morgondagens datum (offset 1).
        """
        return dt_util.now().date() + timedelta(days=self._spec.day_offset)

    @callback
    def _handle_coordinator_update(self) -> None:
        """Uppdatera den lokala datumcachen när koordinatorn levererar ny data."""
        if self.coordinator.data is not None:
            self._cached_day_data = self._spec.select_fn(self.coordinator.data)
        super()._handle_coordinator_update()

    async def async_added_to_hass(self) -> None:
        """Återställ sparat tillstånd vid uppstart om API:et är otillgängligt men datum matchar."""
        await super().async_added_to_hass()
        if self.coordinator.data is not None:
            return

        last_state = await self.async_get_last_state()
        if last_state is None or last_state.state in (
            STATE_UNAVAILABLE,
            STATE_UNKNOWN,
        ):
            return

        target = self._target_date()
        # Återställ ENDAST om det sparade tillståndet avser exakt samma kalenderdatum
        if last_state.attributes.get(ATTR_DATE) != target.isoformat():
            return

        raw_names = last_state.attributes.get(ATTR_NAMES)
        if isinstance(raw_names, list) and all(
            isinstance(item, str) for item in raw_names
        ):
            restored_names = tuple(item.strip() for item in raw_names if item.strip())
        elif last_state.state == self._empty_text:
            restored_names = ()
        else:
            restored_names = tuple(
                part.strip() for part in last_state.state.split(",") if part.strip()
            )

        raw_source = last_state.attributes.get(ATTR_SOURCE)
        source = (
            raw_source if isinstance(raw_source, str) and raw_source else self._provider
        )
        self._cached_day_data = NamedayDayData(
            date=target,
            names=restored_names,
            source=source,
        )

    def _resolve_day_data(self) -> NamedayDayData | None:
        """Hämta giltig namnsdagsdata som matchar sensorns aktuella måldatum.

        Returns:
            NamedayDayData om färsk eller datumgiltig cachad data finns, annars None.
        """
        target = self._target_date()
        if self.coordinator.last_update_success and self.coordinator.data is not None:
            live_data = self._spec.select_fn(self.coordinator.data)
            if live_data.date == target:
                return live_data

        if self._cached_day_data is not None and self._cached_day_data.date == target:
            return self._cached_day_data

        return None

    @property
    def available(self) -> bool:
        """Ange om sensorn har giltig namnsdagsdata för aktuellt måldatum."""
        return self._resolve_day_data() is not None

    @property
    def native_value(self) -> str | None:
        """Returnera kommaseparerade namnsdagsnamn eller konfigurerad tomtext."""
        day_data = self._resolve_day_data()
        if day_data is None:
            return None
        if not day_data.names:
            return self._empty_text
        return ", ".join(day_data.names)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Returnera rena namnsdagsattribut (datum, namnlista, flagga och källa)."""
        day_data = self._resolve_day_data()
        if day_data is None:
            return None
        return {
            ATTR_DATE: day_data.date.isoformat(),
            ATTR_NAMES: list(day_data.names),
            ATTR_HAS_NAMEDAY: bool(day_data.names),
            ATTR_SOURCE: day_data.source,
        }
