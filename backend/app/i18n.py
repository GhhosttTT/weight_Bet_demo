"""Language negotiation shared by web, mobile and API clients.

The edge proxy should pass a country header such as CF-IPCountry. The header
is only used for presentation language, never for authorization, pricing or
payment rules. A user/device override always wins over IP detection.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Request

SUPPORTED_LANGUAGES = ("zh-CN", "en-US")
CHINESE_COUNTRIES = {"CN", "TW", "HK", "MO"}


def normalize_language(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    value = value.strip().replace("_", "-").lower()
    if value in {"zh", "zh-cn", "zh-tw", "zh-hk", "zh-mo"}:
        return "zh-CN"
    if value == "en" or value.startswith("en-"):
        return "en-US"
    return None


def language_from_accept_language(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    # RFC 9110 quality values are enough here; select the first supported
    # language in client preference order, ignoring q=0 entries.
    candidates = []
    for index, raw in enumerate(value.split(",")):
        parts = raw.strip().split(";")
        language = normalize_language(parts[0])
        quality = 1.0
        for part in parts[1:]:
            if part.strip().startswith("q="):
                try:
                    quality = float(part.strip()[2:])
                except ValueError:
                    quality = 0.0
        if language and quality > 0:
            candidates.append((-quality, index, language))
    return sorted(candidates)[0][2] if candidates else None


def resolve_language(request: Request, explicit: Optional[str] = None) -> tuple[str, str, Optional[str]]:
    """Return (language, source, country) with deterministic precedence."""
    country = (
        request.headers.get("cf-ipcountry")
        or request.headers.get("x-country-code")
        or request.headers.get("x-geo-country")
    )
    country = country.strip().upper() if country else None

    for value, source in (
        (explicit, "query"),
        (request.headers.get("x-app-language"), "user_override"),
    ):
        language = normalize_language(value)
        if language:
            return language, source, country

    if country and country not in {"XX", "T1"}:
        return ("zh-CN" if country in CHINESE_COUNTRIES else "en-US"), "ip_country", country

    language = language_from_accept_language(request.headers.get("accept-language"))
    if language:
        return language, "accept_language", country
    return "zh-CN", "default", country
