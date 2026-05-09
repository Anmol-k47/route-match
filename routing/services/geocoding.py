"""
Geocoding service for user-supplied start/end location strings.

Used at request time to resolve "New York, NY" → (lat, lon).
This is NOT the bulk-station geocoder (that lives in the management command).
"""

import logging
from typing import TypedDict

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
TIMEOUT = 10


class Coordinates(TypedDict):
    lat: float
    lon: float
    display_name: str


class GeocodingError(Exception):
    pass


def geocode_location(query: str) -> Coordinates:
    """
    Resolve a free-text US location string to coordinates.

    Raises GeocodingError if the location cannot be resolved within the USA.
    """
    headers = {"User-Agent": settings.NOMINATIM_USER_AGENT}
    params = {
        "q": query,
        "format": "json",
        "countrycodes": "us",
        "limit": 1,
        "addressdetails": 0,
    }

    try:
        resp = requests.get(NOMINATIM_URL, params=params, headers=headers, timeout=TIMEOUT)
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as exc:
        raise GeocodingError(f"Geocoding request failed: {exc}") from exc

    if not results:
        raise GeocodingError(
            f"Could not geocode '{query}'. "
            "Ensure the location is within the USA and spelled correctly."
        )

    best = results[0]
    return Coordinates(
        lat=float(best["lat"]),
        lon=float(best["lon"]),
        display_name=best.get("display_name", query),
    )
