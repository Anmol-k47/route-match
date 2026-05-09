"""
OSRM routing service wrapper.

Makes exactly ONE HTTP call per unique start/end pair.
Converts OSRM's metric units → miles/hours for the rest of the app.
"""

import logging
from typing import TypedDict

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

OSRM_BASE = getattr(settings, "OSRM_BASE_URL", "http://router.project-osrm.org")
TIMEOUT = 30  # seconds


class Coordinates(TypedDict):
    lat: float
    lon: float


class RouteData(TypedDict):
    distance_miles: float
    duration_hours: float
    geometry: dict          # GeoJSON LineString {"type": "LineString", "coordinates": [[lon, lat], ...]}
    coordinates: list       # shortcut to geometry["coordinates"]


class OSRMError(Exception):
    pass


def get_route(start: Coordinates, end: Coordinates) -> RouteData:
    """
    Fetch driving route between two coordinates from the OSRM demo server.

    Returns the route as a GeoJSON LineString geometry plus summary stats.

    Raises OSRMError on any failure so callers can surface a clean 502.
    """
    url = (
        f"{OSRM_BASE}/route/v1/driving/"
        f"{start['lon']},{start['lat']};{end['lon']},{end['lat']}"
    )
    params = {
        "overview": "full",       # full detailed polyline
        "geometries": "geojson",  # GeoJSON rather than encoded polyline
        "steps": "false",
    }

    try:
        resp = requests.get(url, params=params, timeout=TIMEOUT)
        resp.raise_for_status()
    except requests.Timeout:
        raise OSRMError("OSRM request timed out — server may be overloaded.")
    except requests.RequestException as exc:
        raise OSRMError(f"OSRM request failed: {exc}") from exc

    data = resp.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise OSRMError(
            f"OSRM returned no route. Code: {data.get('code')}, "
            f"Message: {data.get('message', 'unknown')}"
        )

    route = data["routes"][0]
    geometry = route["geometry"]  # GeoJSON LineString

    return RouteData(
        distance_miles=_meters_to_miles(route["distance"]),
        duration_hours=route["duration"] / 3600,
        geometry=geometry,
        coordinates=geometry["coordinates"],  # [[lon, lat], ...]
    )


def _meters_to_miles(meters: float) -> float:
    return meters / 1609.344
