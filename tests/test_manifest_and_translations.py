# Version: 2026-12-08 - Tester för manifest, konstanter och synkroniserade språkfiler
"""Enhetstester för Task 1: manifest.json, const.py och språkfiler."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from custom_components.nameday import const

COMPONENT_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "nameday"


def _collect_key_paths(data: dict[str, Any], prefix: str = "") -> set[str]:
    """Samla rekursivt in alla bladnyckelvägar i en JSON-struktur.

    Args:
        data: JSON-uppslagsverket som ska genomsökas.
        prefix: Aktuellt nyckelprefix under traverseringen.

    Returns:
        En mängd med punktseparerade nyckelvägar.
    """
    paths: set[str] = set()
    for key, value in data.items():
        current = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            paths.update(_collect_key_paths(value, current))
        else:
            assert isinstance(value, str) and value.strip(), (
                f"Tom eller ogiltig översättningssträng vid {current}"
            )
            paths.add(current)
    return paths


def test_constants_match_specification() -> None:
    """Verifiera att alla domänkonstanter och standardvärden följer specifikationen."""
    assert const.DOMAIN == "nameday"
    assert const.INTEGRATION_VERSION == "0.1.0"
    assert const.API_PROVIDERS == ["svenska_dagar", "abalin"]
    assert const.DEFAULT_API_PROVIDER == const.PROVIDER_SVENSKA_DAGAR
    assert const.DEFAULT_URL_SVENSKA_DAGAR == "https://sholiday.faboul.se/dagar/v2.1"
    assert const.DEFAULT_URL_ABALIN == "https://nameday.abalin.net/api/V2"
    assert const.DEFAULT_COUNTRY == "se"
    assert const.DEFAULT_EMPTY_TEXT == "(ingen namnsdag)"
    assert const.DEFAULT_UPDATE_INTERVAL_HOURS == 6
    assert const.MIN_UPDATE_INTERVAL_HOURS == 1
    assert const.MAX_UPDATE_INTERVAL_HOURS == 24


def test_manifest_is_hassfest_compliant() -> None:
    """Verifiera manifest.json, nyckelordning och frånvaro av förbjudna nycklar."""
    manifest_path = COMPONENT_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    keys = list(manifest.keys())
    assert keys[0] == "domain"
    assert keys[1] == "name"
    # Resterande nycklar måste ligga i strikt alfabetisk ordning enligt Hassfest
    assert keys[2:] == sorted(keys[2:])
    assert "categories" not in manifest

    assert manifest["domain"] == "nameday"
    assert manifest["name"] == "Namnsdag"
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "service"
    assert manifest["iot_class"] == "cloud_polling"
    assert manifest["requirements"] == []
    assert manifest["version"] == const.INTEGRATION_VERSION


def test_translation_files_are_synchronized() -> None:
    """Verifiera att strings.json, en.json och sv.json har identiska nyckelträd."""
    strings = json.loads((COMPONENT_DIR / "strings.json").read_text(encoding="utf-8"))
    en = json.loads(
        (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    sv = json.loads(
        (COMPONENT_DIR / "translations" / "sv.json").read_text(encoding="utf-8")
    )

    assert strings == en
    strings_paths = _collect_key_paths(strings)
    sv_paths = _collect_key_paths(sv)
    assert strings_paths == sv_paths

    # Kontrollera att sensorernas translation_keys finns i både engelska och svenska
    assert sv["entity"]["sensor"]["today"]["name"] == "Dagens namnsdag"
    assert sv["entity"]["sensor"]["tomorrow"]["name"] == "Morgondagens namnsdag"
