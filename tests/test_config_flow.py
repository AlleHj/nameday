# Version: 2026-12-08 - Enhetstester för NamedayConfigFlow och NamedayOptionsFlow
"""Enhetstester för tvåstegs ConfigFlow och OptionsFlow i config_flow.py."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.nameday.api import (
    NamedayCannotConnectError,
    NamedayInvalidResponseError,
)
from custom_components.nameday.config_flow import NamedayConfigFlow
from custom_components.nameday.const import (
    CONF_API_PROVIDER,
    CONF_BASE_URL,
    CONF_COUNTRY,
    CONF_EMPTY_TEXT,
    CONF_UPDATE_INTERVAL_HOURS,
    DEFAULT_COUNTRY,
    DEFAULT_EMPTY_TEXT,
    DEFAULT_URL_ABALIN,
    DEFAULT_URL_SVENSKA_DAGAR,
    DOMAIN,
    PROVIDER_ABALIN,
    PROVIDER_SVENSKA_DAGAR,
)
from tests.helpers import create_mock_entry


def test_config_flow_is_matching() -> None:
    """Verifiera att is_matching jämför aktiva flödens unique_id korrekt."""
    flow_a = NamedayConfigFlow()
    flow_b = NamedayConfigFlow()
    assert flow_a.is_matching(flow_b) is False

    flow_a.context = {"unique_id": "svenska_dagar:se:https://sholiday.faboul.se"}
    flow_b.context = {"unique_id": "svenska_dagar:se:https://sholiday.faboul.se"}
    assert flow_a.is_matching(flow_b) is True

    flow_b.context = {"unique_id": "abalin:se:https://nameday.abalin.net/api/v2"}
    assert flow_a.is_matching(flow_b) is False


async def test_config_flow_svenska_dagar_success(hass: HomeAssistant) -> None:
    """Verifiera hela tvåstegsflödet för Svenska Dagar med lyckad API-validering."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "  Svensk Namnsdag  ",
            CONF_API_PROVIDER: PROVIDER_SVENSKA_DAGAR,
        },
    )
    assert result2["type"] is FlowResultType.FORM
    assert result2["step_id"] == "connection"

    with (
        patch(
            "custom_components.nameday.config_flow.NamedayApiClient.async_get_nameday",
            new=AsyncMock(return_value=("Virginia",)),
        ) as mock_get,
        patch(
            "custom_components.nameday.async_setup_entry",
            return_value=True,
        ),
    ):
        result3 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_BASE_URL: f"{DEFAULT_URL_SVENSKA_DAGAR}/",
                CONF_COUNTRY: "SE",
                CONF_API_KEY: "",
                CONF_EMPTY_TEXT: "(ingen namnsdag)",
                CONF_UPDATE_INTERVAL_HOURS: 6,
            },
        )
        await hass.async_block_till_done()

    assert result3["type"] is FlowResultType.CREATE_ENTRY
    assert result3["title"] == "Svensk Namnsdag"
    assert result3["data"] == {
        CONF_NAME: "Svensk Namnsdag",
        CONF_API_PROVIDER: PROVIDER_SVENSKA_DAGAR,
        CONF_BASE_URL: DEFAULT_URL_SVENSKA_DAGAR,
        CONF_COUNTRY: "se",
        CONF_API_KEY: "",
        CONF_EMPTY_TEXT: "(ingen namnsdag)",
        CONF_UPDATE_INTERVAL_HOURS: 6,
    }
    assert (
        result3["result"].unique_id
        == f"svenska_dagar:se:{DEFAULT_URL_SVENSKA_DAGAR.lower()}"
    )
    assert mock_get.await_count == 1


async def test_config_flow_abalin_and_duplicate_abort(hass: HomeAssistant) -> None:
    """Verifiera Abalin-flöde samt att dubblettkonfiguration avvisas."""
    existing = create_mock_entry(
        title="Abalin FI",
        provider=PROVIDER_ABALIN,
        base_url=DEFAULT_URL_ABALIN,
        country="fi",
        api_key="nyckel",
    )
    existing.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result2 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "Dubblett", CONF_API_PROVIDER: PROVIDER_ABALIN},
    )
    assert result2["step_id"] == "connection"

    result3 = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_BASE_URL: DEFAULT_URL_ABALIN,
            CONF_COUNTRY: "FI",
            CONF_API_KEY: "nyckel",
            CONF_EMPTY_TEXT: DEFAULT_EMPTY_TEXT,
            CONF_UPDATE_INTERVAL_HOURS: 8,
        },
    )
    assert result3["type"] is FlowResultType.ABORT
    assert result3["reason"] == "already_configured"


async def test_config_flow_error_handling_and_recovery(
    hass: HomeAssistant,
    expected_error_log_patterns: list[str],
) -> None:
    """Verifiera hantering av ogiltig URL, nätverksfel, ogiltigt svar och oväntat fel."""
    expected_error_log_patterns.append("Oväntat fel vid verifiering av namnsdags-API")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_NAME: "   ", CONF_API_PROVIDER: PROVIDER_SVENSKA_DAGAR},
    )

    # 1. Ogiltig URL (inget schema/värdnamn)
    res_bad_url = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_BASE_URL: "inte-en-url",
            CONF_COUNTRY: DEFAULT_COUNTRY,
            CONF_API_KEY: "",
            CONF_EMPTY_TEXT: "   ",
            CONF_UPDATE_INTERVAL_HOURS: 6,
        },
    )
    assert res_bad_url["type"] is FlowResultType.FORM
    assert res_bad_url["errors"] == {"base": "invalid_url"}

    base_input = {
        CONF_BASE_URL: DEFAULT_URL_SVENSKA_DAGAR,
        CONF_COUNTRY: DEFAULT_COUNTRY,
        CONF_API_KEY: "",
        CONF_EMPTY_TEXT: DEFAULT_EMPTY_TEXT,
        CONF_UPDATE_INTERVAL_HOURS: 6,
    }

    # 2. Anslutningsfel, ogiltigt API-svar och oväntat undantag
    for err_exc, expected_key in (
        (NamedayCannotConnectError("Nere"), "cannot_connect"),
        (NamedayInvalidResponseError("Fel JSON"), "invalid_response"),
        (RuntimeError("Oväntad krasch"), "unknown"),
    ):
        with patch(
            "custom_components.nameday.config_flow.NamedayApiClient.async_get_nameday",
            new=AsyncMock(side_effect=err_exc),
        ):
            res_err = await hass.config_entries.flow.async_configure(
                result["flow_id"], base_input
            )
        assert res_err["errors"] == {"base": expected_key}

    # 3. Återhämtning vid nästa försök (kontrollerar även fallback på tomt namn/empty_text)
    with (
        patch(
            "custom_components.nameday.config_flow.NamedayApiClient.async_get_nameday",
            new=AsyncMock(return_value=("Virginia",)),
        ),
        patch(
            "custom_components.nameday.async_setup_entry",
            return_value=True,
        ),
    ):
        res_ok = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_BASE_URL: DEFAULT_URL_SVENSKA_DAGAR,
                CONF_COUNTRY: "  ",
                CONF_API_KEY: "",
                CONF_EMPTY_TEXT: "  ",
                CONF_UPDATE_INTERVAL_HOURS: 12,
            },
        )
    assert res_ok["type"] is FlowResultType.CREATE_ENTRY
    assert res_ok["title"] == "Namnsdag"
    assert res_ok["data"][CONF_EMPTY_TEXT] == DEFAULT_EMPTY_TEXT
    assert res_ok["data"][CONF_COUNTRY] == DEFAULT_COUNTRY


async def test_options_flow_switch_provider_and_collision_guard(
    hass: HomeAssistant,
) -> None:
    """Verifiera OptionsFlow vid byte av leverantör, valideringsfel och dubblettkrock."""
    entry1 = create_mock_entry(title="Primär")
    entry2 = create_mock_entry(
        title="Annan post",
        provider=PROVIDER_ABALIN,
        base_url=DEFAULT_URL_ABALIN,
        country="dk",
    )
    entry1.add_to_hass(hass)
    entry2.add_to_hass(hass)

    init_res = await hass.config_entries.options.async_init(entry1.entry_id)
    assert init_res["type"] is FlowResultType.FORM
    assert init_res["step_id"] == "init"

    step2_res = await hass.config_entries.options.async_configure(
        init_res["flow_id"],
        {CONF_API_PROVIDER: PROVIDER_ABALIN},
    )
    assert step2_res["type"] is FlowResultType.FORM
    assert step2_res["step_id"] == "connection"

    bad_url_res = await hass.config_entries.options.async_configure(
        init_res["flow_id"],
        {
            CONF_BASE_URL: "ftp://fel.se",
            CONF_COUNTRY: "se",
            CONF_API_KEY: "",
            CONF_EMPTY_TEXT: "Ingen",
            CONF_UPDATE_INTERVAL_HOURS: 4,
        },
    )
    assert bad_url_res["errors"] == {"base": "invalid_url"}

    collision_res = await hass.config_entries.options.async_configure(
        init_res["flow_id"],
        {
            CONF_BASE_URL: DEFAULT_URL_ABALIN,
            CONF_COUNTRY: "dk",
            CONF_API_KEY: "",
            CONF_EMPTY_TEXT: "Ingen",
            CONF_UPDATE_INTERVAL_HOURS: 4,
        },
    )
    assert collision_res["errors"] == {"base": "already_configured"}

    with patch(
        "custom_components.nameday.config_flow.NamedayApiClient.async_get_nameday",
        new=AsyncMock(side_effect=NamedayCannotConnectError("Nere")),
    ):
        err_res = await hass.config_entries.options.async_configure(
            init_res["flow_id"],
            {
                CONF_BASE_URL: DEFAULT_URL_ABALIN,
                CONF_COUNTRY: "se",
                CONF_API_KEY: "token",
                CONF_EMPTY_TEXT: "Ingen",
                CONF_UPDATE_INTERVAL_HOURS: 4,
            },
        )
    assert err_res["errors"] == {"base": "cannot_connect"}

    with patch(
        "custom_components.nameday.config_flow.NamedayApiClient.async_get_nameday",
        new=AsyncMock(return_value=("Virginia",)),
    ):
        ok_res = await hass.config_entries.options.async_configure(
            init_res["flow_id"],
            {
                CONF_BASE_URL: DEFAULT_URL_ABALIN,
                CONF_COUNTRY: "se",
                CONF_API_KEY: "token",
                CONF_EMPTY_TEXT: "Ingen namnsdag idag",
                CONF_UPDATE_INTERVAL_HOURS: 4,
            },
        )

    assert ok_res["type"] is FlowResultType.CREATE_ENTRY
    assert entry1.unique_id == f"abalin:se:{DEFAULT_URL_ABALIN.lower()}"
    assert entry1.options == {
        CONF_API_PROVIDER: PROVIDER_ABALIN,
        CONF_BASE_URL: DEFAULT_URL_ABALIN,
        CONF_COUNTRY: "se",
        CONF_API_KEY: "token",
        CONF_EMPTY_TEXT: "Ingen namnsdag idag",
        CONF_UPDATE_INTERVAL_HOURS: 4,
    }

    init_res2 = await hass.config_entries.options.async_init(entry1.entry_id)
    step2_same = await hass.config_entries.options.async_configure(
        init_res2["flow_id"],
        {CONF_API_PROVIDER: PROVIDER_ABALIN},
    )
    assert step2_same["step_id"] == "connection"
