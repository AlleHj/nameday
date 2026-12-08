# Version: 2026-12-08 - Asynkron HTTP-klient för Svenska Dagar API och Abalin Nameday API
"""Asynkron API-klient för hämtning av namnsdagar utan hårdkodade namnlistor."""

from __future__ import annotations

from datetime import date
from typing import Any, Final

import aiohttp

from .const import (
    DEFAULT_COUNTRY,
    DEFAULT_TIMEOUT_SECONDS,
    PROVIDER_ABALIN,
    PROVIDER_SVENSKA_DAGAR,
)

# Markörer som i externa API:er indikerar att datumet saknar namnsdag
_EMPTY_NAME_PLACEHOLDERS: Final[frozenset[str]] = frozenset(
    {"", "n/a", "na", "none", "-"}
)


class NamedayApiError(Exception):
    """Basundantag för alla fel som uppstår vid kommunikation med namnsdags-API:er."""


class NamedayCannotConnectError(NamedayApiError):
    """Undantag när API:et inte kan nås eller svarar med en felaktig HTTP-statuskod."""


class NamedayInvalidResponseError(NamedayApiError):
    """Undantag när API-svaret inte är giltig JSON eller saknar förväntat format."""


class NamedayApiClient:
    """Asynkron HTTP-klient för att hämta namnsdagar för specifika datum."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        provider: str,
        base_url: str,
        country: str = DEFAULT_COUNTRY,
        api_key: str = "",
    ) -> None:
        """Initiera API-klienten med anslutningsinställningar.

        Args:
            session: Delad aiohttp-klientsession från Home Assistant.
            provider: Vald API-leverantör ('svenska_dagar' eller 'abalin').
            base_url: Bas-URL till API-tjänsten.
            country: Tvåbokstavig landskod (används främst av Abalin).
            api_key: Valfri Bearer-token för autentisering mot egen proxy/endpoint.
        """
        self._session = session
        self._provider = provider.strip().lower()
        self._base_url = base_url.strip().rstrip("/")
        self._country = country.strip().lower() or DEFAULT_COUNTRY
        self._api_key = api_key.strip()

    @property
    def provider(self) -> str:
        """Returnera aktiv API-leverantör."""
        return self._provider

    def _build_headers(self) -> dict[str, str]:
        """Bygg HTTP-headers för utgående API-anrop.

        Returns:
            Ett uppslagsverk med Accept-header och eventuell Authorization-header.
        """
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    async def _async_request_json(
        self,
        url: str,
        params: dict[str, int | str] | None = None,
    ) -> Any:
        """Utför ett asynkront HTTP GET-anrop och avkoda JSON-svaret.

        Args:
            url: Fullständig endpoint-URL att anropa.
            params: Valfria query-parametrar för anropet.

        Returns:
            Avkodad JSON-struktur från API:et.

        Raises:
            NamedayCannotConnectError: Vid nätverksfel, timeout eller HTTP-status != 200.
            NamedayInvalidResponseError: Om svaret inte kan tolkas som giltig JSON.
        """
        timeout = aiohttp.ClientTimeout(total=DEFAULT_TIMEOUT_SECONDS)
        try:
            async with self._session.get(
                url,
                params=params,
                headers=self._build_headers(),
                timeout=timeout,
            ) as response:
                if response.status != 200:
                    raise NamedayCannotConnectError(
                        f"API svarade med HTTP-status {response.status} för {url}"
                    )
                try:
                    # content_type=None tillåter giltig JSON även om servern skickar text/plain
                    return await response.json(content_type=None)
                except (ValueError, TypeError) as err:
                    raise NamedayInvalidResponseError(
                        "API-svaret kunde inte tolkas som giltig JSON"
                    ) from err
        except (TimeoutError, aiohttp.ClientError) as err:
            raise NamedayCannotConnectError(
                f"Kunde inte ansluta till namnsdags-API ({url}): {err}"
            ) from err

    async def async_get_nameday(self, target_date: date) -> tuple[str, ...]:
        """Hämta namnsdagsnamn för ett specifikt datum från vald API-leverantör.

        Args:
            target_date: Datumet som namnsdagar ska hämtas för.

        Returns:
            En tupel med dagens namn (tom tupel på namnsdagsfria dagar).

        Raises:
            NamedayCannotConnectError: Om anslutningen misslyckas.
            NamedayInvalidResponseError: Om svaret eller leverantören är ogiltig.
        """
        if self._provider == PROVIDER_SVENSKA_DAGAR:
            url = (
                f"{self._base_url}/"
                f"{target_date.year:04d}/{target_date.month:02d}/{target_date.day:02d}"
            )
            payload = await self._async_request_json(url)
            return self._parse_svenska_dagar(payload, target_date)

        if self._provider == PROVIDER_ABALIN:
            url = f"{self._base_url}/date"
            payload = await self._async_request_json(
                url,
                params={"day": target_date.day, "month": target_date.month},
            )
            return self._parse_abalin(payload)

        raise NamedayInvalidResponseError(
            f"Okänd eller ej stödd API-leverantör: {self._provider}"
        )

    def _parse_svenska_dagar(self, payload: Any, target_date: date) -> tuple[str, ...]:
        """Tolka JSON-svar från Svenska Dagar API (v2.1).

        Args:
            payload: Avkodat JSON-svar från API:et.
            target_date: Det efterfrågade datumet för matchning mot 'datum'-fältet.

        Returns:
            En tupel av trimmade namnsdagsnamn (tom tupel om dagen saknar namnsdag).

        Raises:
            NamedayInvalidResponseError: Om fältet 'dagar' eller 'namnsdag' har fel struktur.
        """
        if not isinstance(payload, dict):
            raise NamedayInvalidResponseError(
                "Svenska Dagar-svar måste vara ett objekt"
            )

        days = payload.get("dagar")
        if not isinstance(days, list) or not days:
            raise NamedayInvalidResponseError(
                "Svenska Dagar-svar saknar en giltig 'dagar'-lista"
            )

        target_iso = target_date.isoformat()
        selected_day: dict[str, Any] | None = None

        # Matcha i första hand det objekt som har exakt begärt ISO-datum
        for item in days:
            if not isinstance(item, dict):
                raise NamedayInvalidResponseError(
                    "Element i 'dagar' måste vara ett JSON-objekt"
                )
            if item.get("datum") == target_iso:
                selected_day = item
                break

        # Tillåt ensamt dagsobjekt utan avvikande datum som reserv
        if selected_day is None and len(days) == 1 and isinstance(days[0], dict):
            only_datum = days[0].get("datum")
            if only_datum in (None, "", target_iso):
                selected_day = days[0]

        if selected_day is None or "namnsdag" not in selected_day:
            raise NamedayInvalidResponseError(
                f"Kunde inte hitta namnsdagsfält för datum {target_iso}"
            )

        raw_names = selected_day["namnsdag"]
        if not isinstance(raw_names, list) or not all(
            isinstance(name, str) for name in raw_names
        ):
            raise NamedayInvalidResponseError(
                "Fältet 'namnsdag' måste vara en lista av strängar"
            )

        return tuple(name.strip() for name in raw_names if name.strip())

    def _parse_abalin(self, payload: Any) -> tuple[str, ...]:
        """Tolka JSON-svar från Abalin Nameday API (V2 samt nästlade varianter).

        Args:
            payload: Avkodat JSON-svar från Abalin API.

        Returns:
            En tupel av trimmade namnsdagsnamn för konfigurerad landskod.

        Raises:
            NamedayInvalidResponseError: Om landskoden saknas eller formatet är ogiltigt.
        """
        if not isinstance(payload, dict):
            raise NamedayInvalidResponseError("Abalin-svar måste vara ett JSON-objekt")

        raw_value = self._extract_abalin_country_value(payload)
        return self._normalize_abalin_names(raw_value)

    def _extract_abalin_country_value(self, payload: dict[str, Any]) -> Any:
        """Leta upp råvärdet för konfigurerad landskod i Abalins svarsstrukturer.

        Args:
            payload: Rotobjektet i JSON-svaret.

        Returns:
            Det råa namnsdagsvärdet (sträng eller lista) för landskoden.

        Raises:
            NamedayInvalidResponseError: Om landskoden inte återfinns i svaret.
        """
        country = self._country

        # 1. Kontrollera 'namedays' och 'nameday' på toppnivå
        for container_key in ("namedays", "nameday"):
            container = payload.get(container_key)
            if isinstance(container, dict) and country in container:
                return container[country]

        # 2. Kontrollera eventuell nästlad 'data'-container
        data_section = payload.get("data")
        if isinstance(data_section, dict):
            for container_key in ("namedays", "nameday"):
                nested = data_section.get(container_key)
                if isinstance(nested, dict) and country in nested:
                    return nested[country]
            if country in data_section and isinstance(
                data_section[country], (str, list)
            ):
                return data_section[country]

        # 3. Kontrollera direkt landskod på toppnivå (Abalin V2 /date-format)
        if country in payload and isinstance(payload[country], (str, list)):
            return payload[country]

        raise NamedayInvalidResponseError(
            f"Landskoden '{country}' saknas i svaret från Abalin API"
        )

    @staticmethod
    def _normalize_abalin_names(raw_value: Any) -> tuple[str, ...]:
        """Normalisera Abalins råvärde till en ren tupel av namn.

        Args:
            raw_value: Sträng (kommaseparerad) eller lista av strängar från Abalin.

        Returns:
            En tupel med namn, eller tom tupel om dagen är namnsdagsfri.

        Raises:
            NamedayInvalidResponseError: Om råvärdet varken är sträng eller stränglista.
        """
        if isinstance(raw_value, str):
            if raw_value.strip().lower() in _EMPTY_NAME_PLACEHOLDERS:
                return ()
            return tuple(
                part.strip()
                for part in raw_value.split(",")
                if part.strip().lower() not in _EMPTY_NAME_PLACEHOLDERS
            )

        if isinstance(raw_value, list) and all(
            isinstance(item, str) for item in raw_value
        ):
            return tuple(
                item.strip()
                for item in raw_value
                if item.strip().lower() not in _EMPTY_NAME_PLACEHOLDERS
            )

        raise NamedayInvalidResponseError(
            "Namnsdagsvärdet i Abalin-svaret har en ogiltig datatyp"
        )
