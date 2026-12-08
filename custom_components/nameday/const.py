# Version: 2026-12-08 - Domänkonstanter och standardvärden för Namnsdag
"""Konstanter och standardinställningar för Namnsdag-integrationen."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "nameday"
INTEGRATION_VERSION: Final = "0.1.0"

# Stödda API-leverantörer
PROVIDER_SVENSKA_DAGAR: Final = "svenska_dagar"
PROVIDER_ABALIN: Final = "abalin"
API_PROVIDERS: Final[list[str]] = [PROVIDER_SVENSKA_DAGAR, PROVIDER_ABALIN]

# Konfigurationsnycklar
CONF_API_PROVIDER: Final = "api_provider"
CONF_BASE_URL: Final = "base_url"
CONF_COUNTRY: Final = "country"
CONF_EMPTY_TEXT: Final = "empty_text"
CONF_UPDATE_INTERVAL_HOURS: Final = "update_interval_hours"

# Standardvärden för konfigurering och API-anrop
DEFAULT_NAME: Final = "Namnsdag"
DEFAULT_API_PROVIDER: Final = PROVIDER_SVENSKA_DAGAR
DEFAULT_URL_SVENSKA_DAGAR: Final = "https://sholiday.faboul.se/dagar/v2.1"
DEFAULT_URL_ABALIN: Final = "https://nameday.abalin.net/api/V2"
DEFAULT_COUNTRY: Final = "se"
DEFAULT_EMPTY_TEXT: Final = "(ingen namnsdag)"
DEFAULT_UPDATE_INTERVAL_HOURS: Final = 6
MIN_UPDATE_INTERVAL_HOURS: Final = 1
MAX_UPDATE_INTERVAL_HOURS: Final = 24
DEFAULT_TIMEOUT_SECONDS: Final = 15

# Extra tillståndsattribut på sensorerna
ATTR_DATE: Final = "date"
ATTR_NAMES: Final = "names"
ATTR_HAS_NAMEDAY: Final = "has_nameday"
ATTR_SOURCE: Final = "source"
