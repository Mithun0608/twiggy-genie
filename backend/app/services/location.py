from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from backend.app.core.config import Settings, get_settings


def readable_address(payload: dict[str, Any]) -> dict[str, str | None] | None:
    address = payload.get("address")
    if not isinstance(address, dict):
        return None
    area = next((address.get(key) for key in (
        "neighbourhood", "suburb", "quarter", "city_district", "village", "town", "city"
    ) if isinstance(address.get(key), str) and address.get(key).strip()), None)
    city = next((address.get(key) for key in ("city", "town", "village", "municipality", "county")
                 if isinstance(address.get(key), str) and address.get(key).strip()), None)
    state = address.get("state") if isinstance(address.get("state"), str) else None
    postal_code = address.get("postcode") if isinstance(address.get("postcode"), str) else None
    parts = [part for part in (area, city, state, postal_code) if part]
    if not parts:
        return None
    return {"label": ", ".join(dict.fromkeys(parts)), "area": area, "city": city,
            "state": state, "postal_code": postal_code}


async def reverse_geocode(latitude: Decimal, longitude: Decimal,
                          settings: Settings | None = None) -> dict[str, str | None] | None:
    settings = settings or get_settings()
    params: dict[str, str] = {
        "lat": str(latitude), "lon": str(longitude), "format": "jsonv2", "addressdetails": "1",
    }
    if settings.location_reverse_geocode_api_key:
        params[settings.location_reverse_geocode_key_param] = settings.location_reverse_geocode_api_key
    try:
        async with httpx.AsyncClient(timeout=8, headers={"User-Agent": "TwiggyGenie/1.0"}) as client:
            response = await client.get(settings.location_reverse_geocode_url, params=params)
            response.raise_for_status()
            payload = response.json()
        return readable_address(payload) if isinstance(payload, dict) else None
    except (httpx.HTTPError, ValueError):
        return None


async def forward_geocode(query: str, settings: Settings | None = None) -> dict[str, Any] | None:
    settings = settings or get_settings()
    params: dict[str, str] = {"q": query, "format": "jsonv2", "addressdetails": "1", "limit": "1"}
    if settings.location_reverse_geocode_api_key:
        params[settings.location_reverse_geocode_key_param] = settings.location_reverse_geocode_api_key
    try:
        async with httpx.AsyncClient(timeout=8, headers={"User-Agent": "TwiggyGenie/1.0"}) as client:
            response = await client.get(settings.location_forward_geocode_url, params=params)
            response.raise_for_status()
            results = response.json()
        if not isinstance(results, list) or not results:
            return None
        candidate = results[0]
        address = readable_address(candidate)
        latitude = Decimal(str(candidate["lat"]))
        longitude = Decimal(str(candidate["lon"]))
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return None
        return {"latitude": latitude, "longitude": longitude, "address": address}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None
