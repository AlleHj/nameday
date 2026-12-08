# Version: 2026-12-08 - Tvåstegs ConfigFlow och OptionsFlow för Namnsdag
"""Konfigurations- och inställningsflöde för Namnsdag-integrationen."""

from __future__ import annotations

import logging
from typing import Any, Self
from urllib.parse import urlsplit

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .api import (
    NamedayApiClient,
    NamedayCannotConnectError,
    NamedayInvalidResponseError,
)
from .const import (
    API_PROVIDERS,
    CONF_API_PROVIDER,
    CONF_BASE_URL,
    CONF_COUNTRY,
    CONF_EMPTY_TEXT,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_API_PROVIDER,
    DEFAULT_COUNTRY,
    DEFAULT_EMPTY_TEXT,
    DEFAULT_NAME,
    DEFAULT_UPDATE_INTERVAL_HOURS,
    DEFAULT_URL_ABALIN,
    DEFAULT_URL_SVENSKA_DAGAR,
    DOMAIN,
    MAX_UPDATE_INTERVAL_HOURS,
    MIN_UPDATE_INTERVAL_HOURS,
    PROVIDER_ABALIN,
)

_LOGGER = logging.getLogger(__name__)


def _default_url_for_provider(provider: str) -> str:
    """Returnera förvald Bas-URL för angiven API-leverantör.

    Args:
        provider: Identifierare för vald API-leverantör.

    Returns:
        Standard-URL som förifylls i anslutningsformuläret.
    """
    if provider == PROVIDER_ABALIN:
        return DEFAULT_URL_ABALIN
    return DEFAULT_URL_SVENSKA_DAGAR


def _is_valid_http_url(raw_url: str) -> bool:
    """Kontrollera att en sträng är en giltig HTTP- eller HTTPS-URL.

    Args:
        raw_url: URL-strängen som användaren har matat in.

    Returns:
        True om schemat är http/https och värdnamn finns, annars False.
    """
    parsed = urlsplit(raw_url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _build_unique_id(provider: str, country: str, base_url: str) -> str:
    """Skapa ett kanoniskt unique_id för dubblettskydd av en API-konfiguration.

    Args:
        provider: Vald API-leverantör.
        country: Normaliserad landskod.
        base_url: Normaliserad Bas-URL utan avslutande snedstreck.

    Returns:
        En unik identifierarsträng för konfigurationsposten.
    """
    return f"{provider}:{country}:{base_url.lower()}"


def _normalize_connection_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalisera inmatade anslutningsfält från formuläret.

    Args:
        user_input: Rådata från användarformuläret i steg 2.

    Returns:
        Ett uppslagsverk med trimmade och typkonverterade konfigurationsvärden.
    """
    base_url = str(user_input.get(CONF_BASE_URL, "")).strip().rstrip("/")
    country = str(user_input.get(CONF_COUNTRY, DEFAULT_COUNTRY)).strip().lower()
    api_key = str(user_input.get(CONF_API_KEY, "")).strip()
    empty_text = str(user_input.get(CONF_EMPTY_TEXT, "")).strip()
    interval = int(
        user_input.get(CONF_UPDATE_INTERVAL_HOURS, DEFAULT_UPDATE_INTERVAL_HOURS)
    )

    return {
        CONF_BASE_URL: base_url,
        CONF_COUNTRY: country or DEFAULT_COUNTRY,
        CONF_API_KEY: api_key,
        CONF_EMPTY_TEXT: empty_text or DEFAULT_EMPTY_TEXT,
        CONF_UPDATE_INTERVAL_HOURS: interval,
    }


def _build_connection_schema(defaults: dict[str, Any]) -> probatio.Schema:
    """Bygg Probatio-schema för steg 2 (API-anslutning och parametrar).

    Args:
        defaults: Förifyllda värden för formulärets fält.

    Returns:
        Ett kompilerat Probatio-schema med Home Assistant-selectors.
    """
    return probatio.Schema(
        {
            probatio.Required(
                CONF_BASE_URL,
                default=defaults[CONF_BASE_URL],
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
            probatio.Required(
                CONF_COUNTRY,
                default=defaults[CONF_COUNTRY],
            ): TextSelector(),
            probatio.Optional(
                CONF_API_KEY,
                default=defaults[CONF_API_KEY],
            ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            probatio.Required(
                CONF_EMPTY_TEXT,
                default=defaults[CONF_EMPTY_TEXT],
            ): TextSelector(),
            probatio.Required(
                CONF_UPDATE_INTERVAL_HOURS,
                default=defaults[CONF_UPDATE_INTERVAL_HOURS],
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_UPDATE_INTERVAL_HOURS,
                    max=MAX_UPDATE_INTERVAL_HOURS,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


async def _async_validate_api_connection(
    hass: HomeAssistant,
    provider: str,
    normalized: dict[str, Any],
) -> str | None:
    """Verifiera API-inställningarna genom ett skarpt testanrop för dagens datum.

    Args:
        hass: Home Assistant-kärninstansen.
        provider: Vald API-leverantör.
        normalized: Normaliserade anslutningsparametrar.

    Returns:
        None om anropet lyckas, annars felnyckeln för UI-formuläret.
    """
    client = NamedayApiClient(
        session=async_get_clientsession(hass),
        provider=provider,
        base_url=normalized[CONF_BASE_URL],
        country=normalized[CONF_COUNTRY],
        api_key=normalized[CONF_API_KEY],
    )
    try:
        await client.async_get_nameday(dt_util.now().date())
    except NamedayCannotConnectError:
        return "cannot_connect"
    except NamedayInvalidResponseError:
        return "invalid_response"
    except (RuntimeError, ValueError, TypeError, KeyError, OSError):
        _LOGGER.exception("Oväntat fel vid verifiering av namnsdags-API")
        return "unknown"
    return None


class NamedayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Hanterar nykonfiguration av Namnsdag-integrationen i två steg."""

    VERSION = 1

    def __init__(self) -> None:
        """Initiera tillståndsvariabler mellan steg 1 och steg 2."""
        super().__init__()
        self._name: str = DEFAULT_NAME
        self._api_provider: str = DEFAULT_API_PROVIDER

    def is_matching(self, other_flow: Self) -> bool:
        """Kontrollera om ett annat pågående flöde avser samma konfiguration.

        Args:
            other_flow: Ett annat aktivt NamedayConfigFlow som ska jämföras.

        Returns:
            True om båda flödena har samma unika ID satt, annars False.
        """
        return bool(
            self.unique_id is not None and self.unique_id == other_flow.unique_id
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> NamedayOptionsFlow:
        """Skapa OptionsFlow-hanterare för en befintlig konfigurationspost.

        Args:
            config_entry: Den aktiva konfigurationsposten (hanteras av basklassen).

        Returns:
            En instans av NamedayOptionsFlow utan utfasade konstruktorargument.
        """
        _ = config_entry
        return NamedayOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 1: Låt användaren välja namn och API-leverantör.

        Args:
            user_input: Inmatade värden från steg 1 eller None vid första visning.

        Returns:
            Formulär för steg 1 eller vidarebefordran till steg 2 (connection).
        """
        if user_input is not None:
            raw_name = str(user_input.get(CONF_NAME, DEFAULT_NAME)).strip()
            self._name = raw_name or DEFAULT_NAME
            self._api_provider = str(
                user_input.get(CONF_API_PROVIDER, DEFAULT_API_PROVIDER)
            )
            return await self.async_step_connection()

        schema = probatio.Schema(
            {
                probatio.Required(CONF_NAME, default=self._name): TextSelector(),
                probatio.Required(
                    CONF_API_PROVIDER,
                    default=self._api_provider,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=API_PROVIDERS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="api_provider",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 2: Konfigurera och verifiera Bas-URL, landskod och parametrar.

        Args:
            user_input: Inmatade anslutningsinställningar eller None vid första visning.

        Returns:
            Skapad ConfigEntry vid lyckad validering, annars formulär med felkod.
        """
        errors: dict[str, str] = {}
        defaults: dict[str, Any] = {
            CONF_BASE_URL: _default_url_for_provider(self._api_provider),
            CONF_COUNTRY: DEFAULT_COUNTRY,
            CONF_API_KEY: "",
            CONF_EMPTY_TEXT: DEFAULT_EMPTY_TEXT,
            CONF_UPDATE_INTERVAL_HOURS: DEFAULT_UPDATE_INTERVAL_HOURS,
        }

        if user_input is not None:
            raw_url = str(user_input.get(CONF_BASE_URL, ""))
            normalized = _normalize_connection_input(user_input)
            defaults.update(normalized)
            defaults[CONF_BASE_URL] = raw_url.strip()

            if not _is_valid_http_url(raw_url):
                errors["base"] = "invalid_url"
            else:
                unique_id = _build_unique_id(
                    self._api_provider,
                    normalized[CONF_COUNTRY],
                    normalized[CONF_BASE_URL],
                )
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                error_key = await _async_validate_api_connection(
                    self.hass,
                    self._api_provider,
                    normalized,
                )
                if error_key is not None:
                    errors["base"] = error_key
                else:
                    entry_data = {
                        CONF_NAME: self._name,
                        CONF_API_PROVIDER: self._api_provider,
                        **normalized,
                    }
                    return self.async_create_entry(title=self._name, data=entry_data)

        return self.async_show_form(
            step_id="connection",
            data_schema=_build_connection_schema(defaults),
            errors=errors,
        )


class NamedayOptionsFlow(OptionsFlow):
    """Hanterar ändring av API-inställningar i två steg efter installation."""

    _selected_provider: str | None = None

    def _effective_config(self) -> dict[str, Any]:
        """Slå samman grunddata och sparade alternativ för konfigurationsposten.

        Returns:
            Ett uppslagsverk med postens nuvarande effektiva konfiguration.
        """
        return {**self.config_entry.data, **self.config_entry.options}

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 1 i OptionsFlow: Välj API-leverantör.

        Args:
            user_input: Inmatat val av leverantör eller None vid första visning.

        Returns:
            Formulär för val av leverantör eller vidarebefordran till steg 2.
        """
        effective = self._effective_config()
        current_provider = str(effective.get(CONF_API_PROVIDER, DEFAULT_API_PROVIDER))

        if user_input is not None:
            self._selected_provider = str(
                user_input.get(CONF_API_PROVIDER, current_provider)
            )
            return await self.async_step_connection()

        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_API_PROVIDER,
                    default=current_provider,
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=API_PROVIDERS,
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="api_provider",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

    async def async_step_connection(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Steg 2 i OptionsFlow: Uppdatera och verifiera anslutningsparametrar.

        Args:
            user_input: Uppdaterade anslutningsparametrar eller None vid första visning.

        Returns:
            Uppdaterade options vid lyckat testanrop, annars formulär med felkod.
        """
        effective = self._effective_config()
        current_provider = str(effective.get(CONF_API_PROVIDER, DEFAULT_API_PROVIDER))
        provider = self._selected_provider or current_provider

        # Om användaren har bytt leverantör i steg 1 föreslås den nya leverantörens standard-URL
        if provider == current_provider:
            initial_url = str(
                effective.get(CONF_BASE_URL, _default_url_for_provider(provider))
            )
        else:
            initial_url = _default_url_for_provider(provider)

        defaults: dict[str, Any] = {
            CONF_BASE_URL: initial_url,
            CONF_COUNTRY: str(effective.get(CONF_COUNTRY, DEFAULT_COUNTRY)),
            CONF_API_KEY: str(effective.get(CONF_API_KEY, "")),
            CONF_EMPTY_TEXT: str(effective.get(CONF_EMPTY_TEXT, DEFAULT_EMPTY_TEXT)),
            CONF_UPDATE_INTERVAL_HOURS: int(
                effective.get(CONF_UPDATE_INTERVAL_HOURS, DEFAULT_UPDATE_INTERVAL_HOURS)
            ),
        }
        errors: dict[str, str] = {}

        if user_input is not None:
            raw_url = str(user_input.get(CONF_BASE_URL, ""))
            normalized = _normalize_connection_input(user_input)
            defaults.update(normalized)
            defaults[CONF_BASE_URL] = raw_url.strip()

            if not _is_valid_http_url(raw_url):
                errors["base"] = "invalid_url"
            else:
                new_unique_id = _build_unique_id(
                    provider,
                    normalized[CONF_COUNTRY],
                    normalized[CONF_BASE_URL],
                )
                # Kontrollera att ingen annan post redan äger denna kombination
                collision = any(
                    other.entry_id != self.config_entry.entry_id
                    and other.unique_id == new_unique_id
                    for other in self.hass.config_entries.async_entries(DOMAIN)
                )
                if collision:
                    errors["base"] = "already_configured"
                else:
                    error_key = await _async_validate_api_connection(
                        self.hass,
                        provider,
                        normalized,
                    )
                    if error_key is not None:
                        errors["base"] = error_key
                    else:
                        if new_unique_id != self.config_entry.unique_id:
                            self.hass.config_entries.async_update_entry(
                                self.config_entry,
                                unique_id=new_unique_id,
                            )
                        return self.async_create_entry(
                            title="",
                            data={
                                CONF_API_PROVIDER: provider,
                                **normalized,
                            },
                        )

        return self.async_show_form(
            step_id="connection",
            data_schema=_build_connection_schema(defaults),
            errors=errors,
        )
