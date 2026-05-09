"""
Routing API views.

POST /api/v1/route/
    Plan an optimal fuel route between two US locations.
    Returns route geometry, ordered fuel stops, and total cost.

GET /api/v1/route/{id}/map/
    Return the pre-rendered interactive Folium HTML map for a route result.
"""

import logging

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import RouteResult
from .serializers import RouteRequestSerializer
from .services.geocoding import geocode_location
from .services.map_generator import generate_map_html
from .services.optimizer import optimise_fuel_stops
from .services.osrm import get_route
from .services.route_matcher import find_stations_on_route

logger = logging.getLogger(__name__)


class PlanRouteView(APIView):
    """
    POST /api/v1/route/

    Body:
        {
            "start": "New York, NY",
            "end":   "Los Angeles, CA"
        }

    Response: RouteResultSerializer shape.
    """

    def post(self, request: Request) -> Response:
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        start_raw: str = serializer.validated_data["start"]
        end_raw: str = serializer.validated_data["end"]

        # Normalise cache key (case-insensitive, stripped).
        cache_key_start = start_raw.lower()
        cache_key_end = end_raw.lower()

        # --- Cache lookup ------------------------------------------------
        cached_result = (
            RouteResult.objects.filter(
                start_location=cache_key_start,
                end_location=cache_key_end,
            )
            .order_by("-created_at")
            .first()
        )

        if cached_result:
            logger.info("Cache hit: %s → %s", cache_key_start, cache_key_end)
            return Response(
                _build_response(cached_result, request, cached=True),
                status=status.HTTP_200_OK,
            )

        # --- Geocode start/end (2 Nominatim calls) -----------------------
        start_coords = geocode_location(start_raw)
        end_coords = geocode_location(end_raw)

        # --- Route from OSRM (1 call) ------------------------------------
        route_data = get_route(start_coords, end_coords)

        # --- Find qualifying fuel stations -------------------------------
        stations_on_route = find_stations_on_route(
            route_coords=route_data["coordinates"],
            total_distance_miles=route_data["distance_miles"],
        )

        if not stations_on_route:
            return Response(
                {
                    "error": "no_stations_found",
                    "detail": (
                        "No geocoded fuel stations were found along this route. "
                        "Run `python manage.py load_fuel_data --geocode` first."
                    ),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # --- Optimise fuel stops -----------------------------------------
        stops, total_cost, total_gallons = optimise_fuel_stops(
            stations=stations_on_route,
            total_distance_miles=route_data["distance_miles"],
        )

        # --- Build & save RouteResult ------------------------------------
        result = RouteResult(
            start_location=cache_key_start,
            end_location=cache_key_end,
            start_coords={"lat": start_coords["lat"], "lon": start_coords["lon"]},
            end_coords={"lat": end_coords["lat"], "lon": end_coords["lon"]},
            route_geometry=route_data["geometry"],
            total_distance_miles=route_data["distance_miles"],
            total_duration_hours=route_data["duration_hours"],
            fuel_stops=[s.to_dict() for s in stops],
            total_fuel_cost=total_cost,
            total_gallons_purchased=total_gallons,
        )

        # Generate map HTML and store it.
        result.map_html = generate_map_html(
            route_geometry=route_data["geometry"],
            fuel_stops=result.fuel_stops,
            start_coords=result.start_coords,
            end_coords=result.end_coords,
            start_label=start_raw,
            end_label=end_raw,
            total_cost=float(total_cost),
        )
        result.save()

        return Response(
            _build_response(result, request, cached=False),
            status=status.HTTP_200_OK,
        )


class RouteMapView(APIView):
    """
    GET /api/v1/route/{route_id}/map/

    Returns the pre-rendered Folium HTML map for a previously computed route.
    """

    def get(self, request: Request, route_id: str) -> HttpResponse:
        result = get_object_or_404(RouteResult, pk=route_id)
        return HttpResponse(result.map_html, content_type="text/html; charset=utf-8")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_response(result: RouteResult, request: Request, cached: bool) -> dict:
    """Assemble the JSON response dict from a RouteResult instance."""
    map_url = request.build_absolute_uri(f"/api/v1/route/{result.pk}/map/")

    stops_with_numbers = [
        {"stop_number": i + 1, **stop}
        for i, stop in enumerate(result.fuel_stops)
    ]

    return {
        "route_id": str(result.pk),
        "start": result.start_location,
        "end": result.end_location,
        "total_distance_miles": round(result.total_distance_miles, 1),
        "total_duration_hours": round(result.total_duration_hours, 1),
        "total_fuel_cost_usd": float(result.total_fuel_cost),
        "total_gallons_purchased": round(result.total_gallons_purchased, 2),
        "fuel_stops_count": len(result.fuel_stops),
        "fuel_stops": stops_with_numbers,
        "route_geometry": result.route_geometry,
        "map_url": map_url,
        "cached": cached,
    }
