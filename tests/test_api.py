# Version: 2026-12-08 - Enhetstester för NamedayApiClient (Svenska Dagar och Abalin)
"""Enhetstester för den asynkrona API-klienten i api.py."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import pytest

from custom_components.nameday.api import (
    NamedayApiClient,
    NamedayCannotConnectError,
    NamedayInvalidResponseError,
)
from custom_components.nameday.const import (
    DEFAULT_URL_ABALIN,
    DEFAULT_URL_SVENSKA_DAGAR,
    PROVIDER_ABALIN,
    PROVIDER_SVENSKA_DAGAR,
)


def _make_mock_session(
    *,
    status: int = 200,
    json_data: Any = None,
    json_error: Exception | None = None,
    request_error: Exception | None = None,
) -> MagicMock:
    """Skapa en mockad aiohttp.ClientSession med styrbart svar eller fel.

    Args:
        status: HTTP-statuskod som svaret ska returnera.
        json_data: JSON-data som response.json() ska returnera.
        json_error: Undantag som response.json() ska kasta vid anrop.
        request_error: Undantag som själva session.get() ska kasta.

    Returns:
        En mockad aiohttp.ClientSession.
    """
    session = MagicMock(spec=aiohttp.ClientSession)
    if request_error is not None:
        session.get.side_effect = request_error
        return session

    response = MagicMock()
    response.status = status
    if json_error is not None:
        response.json = AsyncMock(side_effect=json_error)
    else:
        response.json = AsyncMock(return_value=json_data)

    context_manager = MagicMock()
    context_manager.__aenter__ = AsyncMock(return_value=response)
    context_manager.__aexit__ = AsyncMock(return_value=False)
    session.get.return_value = context_manager
    return session


async def test_svenska_dagar_returns_names_and_formats_url() -> None:
    """Verifiera att Svenska Dagar-klienten anropar rätt datum-URL och tolkar namn."""
    payload = {
        "dagar": [
            {
                "datum": "2026-01-06",
                "namnsdag": ["Kasper", " Melker ", "Baltzar"],
            }
        ]
    }
    session = _make_mock_session(json_data=payload)
    client = NamedayApiClient(
        session=session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=f"{DEFAULT_URL_SVENSKA_DAGAR}/",
    )

    assert client.provider == PROVIDER_SVENSKA_DAGAR
    result = await client.async_get_nameday(date(2026, 1, 6))
    assert result == ("Kasper", "Melker", "Baltzar")

    call_args = session.get.call_args
    assert call_args.args[0] == "https://sholiday.faboul.se/dagar/v2.1/2026/01/06"
    assert call_args.kwargs["params"] is None
    assert call_args.kwargs["headers"] == {"Accept": "application/json"}


async def test_svenska_dagar_empty_day_and_single_fallback() -> None:
    """Verifiera tom namnlista på namnsdagsfria dagar samt fallback utan datumfält."""
    empty_session = _make_mock_session(
        json_data={"dagar": [{"datum": "2026-01-01", "namnsdag": []}]}
    )
    client = NamedayApiClient(
        session=empty_session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    assert await client.async_get_nameday(date(2026, 1, 1)) == ()

    fallback_session = _make_mock_session(json_data={"dagar": [{"namnsdag": ["Svea"]}]})
    fallback_client = NamedayApiClient(
        session=fallback_session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    assert await fallback_client.async_get_nameday(date(2026, 1, 2)) == ("Svea",)


@pytest.mark.parametrize(
    "bad_payload",
    [
        ["ej ett objekt"],
        {},
        {"dagar": []},
        {"dagar": ["ej dict"]},
        {"dagar": [{"datum": "2026-12-09", "namnsdag": ["Anna"]}]},
        {"dagar": [{"datum": "2026-12-08"}]},
        {"dagar": [{"datum": "2026-12-08", "namnsdag": "Virginia"}]},
        {"dagar": [{"datum": "2026-12-08", "namnsdag": [123]}]},
    ],
)
async def test_svenska_dagar_invalid_payloads(bad_payload: Any) -> None:
    """Verifiera att felaktiga JSON-strukturer i Svenska Dagar ger InvalidResponse."""
    session = _make_mock_session(json_data=bad_payload)
    client = NamedayApiClient(
        session=session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    with pytest.raises(NamedayInvalidResponseError):
        await client.async_get_nameday(date(2026, 12, 8))


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"namedays": {"se": "Alfred, Alfrida"}}, ("Alfred", "Alfrida")),
        ({"nameday": {"se": "Virginia"}}, ("Virginia",)),
        ({"data": {"namedays": {"se": "Anna"}}}, ("Anna",)),
        ({"data": {"se": ["Malin", "Malena"]}}, ("Malin", "Malena")),
        ({"day": 8, "month": 12, "se": "Virginia"}, ("Virginia",)),
        ({"namedays": {"se": "n/a"}}, ()),
        ({"namedays": {"se": "-"}}, ()),
        ({"namedays": {"se": ""}}, ()),
        ({"namedays": {"se": ["none", ""]}}, ()),
    ],
)
async def test_abalin_parses_all_supported_variants_and_auth_header(
    payload: dict[str, Any],
    expected: tuple[str, ...],
) -> None:
    """Verifiera Abalins svarsvarianter, query-parametrar och Bearer-token."""
    session = _make_mock_session(json_data=payload)
    client = NamedayApiClient(
        session=session,
        provider=PROVIDER_ABALIN,
        base_url=DEFAULT_URL_ABALIN,
        country="SE",
        api_key="  min-token-123  ",
    )

    result = await client.async_get_nameday(date(2026, 12, 8))
    assert result == expected

    call_args = session.get.call_args
    assert call_args.args[0] == "https://nameday.abalin.net/api/V2/date"
    assert call_args.kwargs["params"] == {"day": 8, "month": 12}
    assert call_args.kwargs["headers"] == {
        "Accept": "application/json",
        "Authorization": "Bearer min-token-123",
    }


@pytest.mark.parametrize(
    "bad_payload",
    [
        ["ej dict"],
        {"namedays": {"fi": "Jean"}},
        {"namedays": {"se": 42}},
        {"namedays": {"se": [42]}},
    ],
)
async def test_abalin_invalid_payloads(bad_payload: Any) -> None:
    """Verifiera att Abalin kastar NamedayInvalidResponseError vid ogiltigt svar."""
    session = _make_mock_session(json_data=bad_payload)
    client = NamedayApiClient(
        session=session,
        provider=PROVIDER_ABALIN,
        base_url=DEFAULT_URL_ABALIN,
        country="se",
    )
    with pytest.raises(NamedayInvalidResponseError):
        await client.async_get_nameday(date(2026, 12, 8))


async def test_network_http_json_and_unknown_provider_errors() -> None:
    """Verifiera felmappning vid HTTP-fel, nätverksavbrott, trasig JSON och okänd typ."""
    http_500_session = _make_mock_session(status=500, json_data={})
    client_500 = NamedayApiClient(
        session=http_500_session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    with pytest.raises(NamedayCannotConnectError):
        await client_500.async_get_nameday(date(2026, 12, 8))

    timeout_session = _make_mock_session(request_error=TimeoutError("Timeout"))
    client_timeout = NamedayApiClient(
        session=timeout_session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    with pytest.raises(NamedayCannotConnectError):
        await client_timeout.async_get_nameday(date(2026, 12, 8))

    bad_json_session = _make_mock_session(json_error=ValueError("Not JSON"))
    client_bad_json = NamedayApiClient(
        session=bad_json_session,
        provider=PROVIDER_SVENSKA_DAGAR,
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    with pytest.raises(NamedayInvalidResponseError):
        await client_bad_json.async_get_nameday(date(2026, 12, 8))

    unknown_client = NamedayApiClient(
        session=_make_mock_session(json_data={}),
        provider="okand_api",
        base_url=DEFAULT_URL_SVENSKA_DAGAR,
    )
    with pytest.raises(NamedayInvalidResponseError):
        await unknown_client.async_get_nameday(date(2026, 12, 8))


def test_no_hardcoded_nameday_tables_in_component() -> None:
    """Verifiera AC-2: inga hårdkodade namnsdagslistor finns i custom_components."""
    component_dir = (
        Path(__file__).resolve().parents[1] / "custom_components" / "nameday"
    )
    forbidden_sample_names = ("Frideborg", "Tiburtius", "Petronella", "Bartolomeus")
    for py_file in component_dir.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        for sample in forbidden_sample_names:
            assert sample not in source, (
                f"Hårdkodat namnsdagsnamn '{sample}' hittades i {py_file.name}"
            )
