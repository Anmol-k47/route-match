"""
Route matcher: find fuel stations that lie within ROUTE_BUFFER_MILES of a route polyline,
and compute each station's position (in miles from start) along that route.

Algorithm
---------
1. Bounding-box pre-filter  — cheap O(n) lat/lon range check cuts the candidate set
   from ~6,600 to typically 200–600 stations for a cross-country route.
2. Vectorised haversine     — NumPy operations to compute each candidate's distance
   to the nearest polyline segment.
3. Position projection      — for qualifying stations, compute cumulative miles from
   route start to the closest segment point. This feeds the optimiser.

Note: coordinates are city-centroid level, so the 5-mile buffer already accommodates
the geocoding imprecision.
"""

import logging
import math
from typing import Any

import numpy as np
from django.conf import settings

from stations.models import FuelStation

logger = logging.getLogger(__name__)

ROUTE_BUFFER_MILES: float = getattr(settings, "ROUTE_BUFFER_MILES", 5.0)
EARTH_RADIUS_MILES = 3958.8

# OSRM returns very detailed polylines; sample every Nth point for the proximity
# check to keep it fast. Position is recomputed precisely for qualifying stations.
POLYLINE_SAMPLE_STEP = 5


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def find_stations_on_route(
    route_coords: list[list[float]],
    total_distance_miles: float,
) -> list[dict[str, Any]]:
    """
    Return a list of station dicts that qualify (within ROUTE_BUFFER_MILES),
    each augmented with 'position_miles' (distance along route from start).

    Args:
        route_coords: [[lon, lat], ...] from OSRM GeoJSON geometry
        total_distance_miles: total route length in miles

    Returns:
        List of dicts ready for the optimiser, sorted by position_miles.
    """
    if not route_coords or len(route_coords) < 2:
        return []

    # 1. Bounding box + buffer (degrees)
    lons = [c[0] for c in route_coords]
    lats = [c[1] for c in route_coords]
    buffer_deg = ROUTE_BUFFER_MILES / 69.0  # rough deg/mile conversion

    min_lon, max_lon = min(lons) - buffer_deg, max(lons) + buffer_deg
    min_lat, max_lat = min(lats) - buffer_deg, max(lats) + buffer_deg

    candidates = list(
        FuelStation.objects.filter(
            geocoded=True,
            latitude__gte=min_lat,
            latitude__lte=max_lat,
            longitude__gte=min_lon,
            longitude__lte=max_lon,
        ).values(
            "id", "opis_id", "name", "address", "city", "state",
            "retail_price", "latitude", "longitude",
        )
    )

    if not candidates:
        logger.warning("No geocoded stations found in route bounding box.")
        return []

    logger.info(
        "Bounding-box candidates: %d of %d total geocoded stations",
        len(candidates),
        FuelStation.objects.filter(geocoded=True).count(),
    )

    # Pre-compute cumulative distances once for the full polyline.
    cum_distances = _cumulative_distances(route_coords)

    # Sample the polyline for the proximity sweep.
    sampled_coords = route_coords[::POLYLINE_SAMPLE_STEP]
    if route_coords[-1] not in sampled_coords:
        sampled_coords.append(route_coords[-1])

    # 2 & 3. Vectorised proximity check + position projection.
    results: list[dict[str, Any]] = []

    for station in candidates:
        slat, slon = station["latitude"], station["longitude"]
        dist_to_route, position_miles = _station_route_proximity(
            slat, slon, route_coords, cum_distances
        )

        if dist_to_route <= ROUTE_BUFFER_MILES:
            results.append(
                {
                    **station,
                    "retail_price": float(station["retail_price"]),
                    "position_miles": position_miles,
                    "distance_to_route_miles": round(dist_to_route, 2),
                }
            )

    results.sort(key=lambda s: s["position_miles"])
    logger.info("%d stations qualify within %.1f-mile buffer", len(results), ROUTE_BUFFER_MILES)
    return results


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def _haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Scalar haversine distance in miles."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(dlon / 2) ** 2
    )
    return EARTH_RADIUS_MILES * 2 * math.asin(math.sqrt(max(0.0, a)))


def _cumulative_distances(coords: list[list[float]]) -> list[float]:
    """
    Cumulative distances along polyline in miles.
    Returns list of length len(coords): [0.0, d01, d01+d12, ...].
    """
    cum = [0.0]
    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i]
        lon2, lat2 = coords[i + 1]
        cum.append(cum[-1] + _haversine_miles(lat1, lon1, lat2, lon2))
    return cum


def _station_route_proximity(
    slat: float,
    slon: float,
    coords: list[list[float]],
    cum_distances: list[float],
) -> tuple[float, float]:
    """
    Compute (min_distance_to_route_miles, position_along_route_miles) for a station.

    For each segment AB of the polyline, find the closest point on AB to the station
    using the parametric projection. Track the segment with minimum distance.
    """
    best_dist = math.inf
    best_position = 0.0

    for i in range(len(coords) - 1):
        lon_a, lat_a = coords[i]
        lon_b, lat_b = coords[i + 1]

        # Parametric t ∈ [0,1] of the projection of S onto segment AB.
        dlon = lon_b - lon_a
        dlat = lat_b - lat_a
        seg_len_sq = dlon * dlon + dlat * dlat

        if seg_len_sq < 1e-12:
            # Degenerate segment (duplicate points).
            t = 0.0
        else:
            t = ((slon - lon_a) * dlon + (slat - lat_a) * dlat) / seg_len_sq
            t = max(0.0, min(1.0, t))

        proj_lon = lon_a + t * dlon
        proj_lat = lat_a + t * dlat

        dist = _haversine_miles(slat, slon, proj_lat, proj_lon)
        if dist < best_dist:
            best_dist = dist
            seg_len_miles = cum_distances[i + 1] - cum_distances[i]
            best_position = cum_distances[i] + t * seg_len_miles

    return best_dist, best_position
