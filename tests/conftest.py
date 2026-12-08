# Version: 2026-12-08 - Pytest-konfiguration med HA-stöd och nolltolerans mot deprecations
"""Gemensamma pytest-fixturer och loggkontroller för Namnsdag-integrationen."""

from __future__ import annotations

import importlib.util
import logging
from collections.abc import Generator
from typing import Any

import pytest

_HAS_CUSTOM_COMPONENT_PLUGIN = (
    importlib.util.find_spec("pytest_homeassistant_custom_component") is not None
)

# Ladda rätt Home Assistant pytest-plugin beroende på om testerna körs i HA Core eller CI
if _HAS_CUSTOM_COMPONENT_PLUGIN:
    pytest_plugins = ["pytest_homeassistant_custom_component"]
elif importlib.util.find_spec("pytest_homeassistant") is not None:
    pytest_plugins = ["pytest_homeassistant"]


def pytest_configure(config: pytest.Config) -> None:
    """Konfigurera riktade varningsfilter för externa tredjepartspaket vid behov.

    Args:
        config: Pytest-konfigurationsobjektet.
    """
    # Filtrera intern aiohttp-varning i HA Cores egen aiohttp_client-hjälpare
    # så att centralt styrda pytest.ini kan lämnas helt orörd.
    config.addinivalue_line(
        "filterwarnings",
        r"ignore:Setting custom ClientSession\.close attribute is discouraged"
        r":DeprecationWarning:homeassistant\.helpers\.aiohttp_client",
    )


if _HAS_CUSTOM_COMPONENT_PLUGIN:

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(enable_custom_integrations: Any) -> None:
        """Aktivera custom integrations automatiskt före hass-fixturen.

        Args:
            enable_custom_integrations: Pluginets fixtur som tillåter custom_components.
        """
        _ = enable_custom_integrations
else:

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(hass: Any) -> None:
        """Aktivera custom integrations i ren HA Core-testmiljö.

        Args:
            hass: Home Assistant-instansen vars custom_components-cache nollställs.
        """
        hass.data.pop("custom_components", None)


@pytest.fixture(name="expected_error_log_patterns")
def fixture_expected_error_log_patterns() -> list[str]:
    """Lista med förväntade felmeddelandedelar för negativa felhanteringstester.

    Returns:
        En tom lista som negativa tester kan fylla med exakta delsträngar.
    """
    return []


@pytest.fixture(autouse=True)
def verify_no_deprecations_or_unexpected_errors(
    caplog: pytest.LogCaptureFixture,
    expected_error_log_patterns: list[str],
) -> Generator[None]:
    """Kontrollera efter varje test att inga utfasningsvarningar eller oväntade fel loggats.

    Args:
        caplog: Pytests fixtur för infångade loggposter.
        expected_error_log_patterns: Tillåtna delsträngar i ERROR-loggar för negativa tester.

    Yields:
        Kontroll under testets körning innan efterkontrollen utförs.
    """
    yield

    for record in caplog.get_records("call"):
        message = record.getMessage()
        lower_msg = message.lower()

        # Nolltolerans mot utfasade anrop och Home Assistants custom integration-varningar
        assert "detected that custom integration" not in lower_msg, (
            f"Utfasningsvarning upptäckt i loggen: {message}"
        )
        assert "deprecated" not in lower_msg, (
            f"Deprecations-meddelande upptäckt i loggen: {message}"
        )

        # Kontrollera att inga oväntade ERROR-loggar har skrivits
        if record.levelno >= logging.ERROR and not any(
            pattern in message for pattern in expected_error_log_patterns
        ):
            pytest.fail(f"Oväntad ERROR-logg under test: {message}")
