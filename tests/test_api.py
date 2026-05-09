"""
API integration tests for POST /api/v1/route/.

External services (Nominatim, OSRM, route_matcher) are fully mocked — no
network calls, no dependency on coordinate proximity geometry.

Run with: python manage.py test tests.test_api
"""

import uuid
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from routing.models import RouteResult
from routing.services.geocoding import GeocodingError
from routing.services.osrm import OSRMError


# ---------------------------------------------------------------------------
# Shared mock data
# ---------------------------------------------------------------------------

MOCK_GEOCODE_NYC = {"lat": 40.71, "lon": -74.00, "display_name": "New York, NY, USA"}
MOCK_GEOCODE_LA  = {"lat": 34.05, "lon": -118.24, "display_name": "Los Angeles, CA, USA"}

MOCK_ROUTE = {
    "distance_miles": 2800.0,
    "duration_hours": 40.0,
    "geometry": {
        "type": "LineString",
        "coordinates": [[-74.00, 40.71], [-100.00, 38.00], [-118.24, 34.05]],
    },
    "coordinates": [[-74.00, 40.71], [-100.00, 38.00], [-118.24, 34.05]],
}

# Stations injected directly into the optimiser — bypasses proximity geometry.
MOCK_STATIONS = [
    {
        "id": i, "opis_id": 1000 + i, "name": f"Station {i}",
        "address": "I-40", "city": "City", "state": "TX",
        "latitude": 37.0, "longitude": -80.0 - i,
        "retail_price": 3.00 + (i % 3) * 0.10,
        "position_miles": float(i * 200),
        "distance_to_route_miles": 1.0,
    }
    for i in range(1, 14)   # mile 200 … mile 2600
]

# Decorators applied to every test that goes through the full service stack.
_FULL_MOCK = lambda f: (
    patch("routing.views.generate_map_html", return_value="<html>map</html>")(
    patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)(
    patch("routing.views.get_route", return_value=MOCK_ROUTE)(
    patch("routing.views.geocode_location",
          side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])(f)
    )))
)


# ---------------------------------------------------------------------------
# Test classes
# ---------------------------------------------------------------------------

class PlanRouteViewTest(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.url = reverse("routing:plan-route")

    # -- Happy path ----------------------------------------------------------

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_successful_route_returns_200(self, *_mocks):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        data = resp.json()
        self.assertIn("route_id", data)
        self.assertIn("fuel_stops", data)
        self.assertIn("total_fuel_cost_usd", data)
        self.assertIn("route_geometry", data)
        self.assertIn("map_url", data)
        self.assertFalse(data["cached"])

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_result_saved_to_db(self, *_mocks):
        self.assertEqual(RouteResult.objects.count(), 0)
        self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(RouteResult.objects.count(), 1)
        result = RouteResult.objects.first()
        self.assertEqual(result.start_location, "new york, ny")
        self.assertEqual(result.end_location, "los angeles, ca")

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_fuel_cost_is_positive_for_long_route(self, *_mocks):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        data = resp.json()
        self.assertGreater(data["total_fuel_cost_usd"], 0)
        self.assertGreater(data["total_gallons_purchased"], 0)

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_route_geometry_is_geojson_linestring(self, *_mocks):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        geom = resp.json()["route_geometry"]
        self.assertEqual(geom["type"], "LineString")
        self.assertIsInstance(geom["coordinates"], list)
        self.assertGreaterEqual(len(geom["coordinates"]), 2)

    # -- Caching -------------------------------------------------------------

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_second_request_served_from_cache(self, mock_geo, mock_osrm, *_rest):
        # First request — hits all mocks.
        self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        # Second request — cache hit; geocode/osrm must NOT be called again.
        resp2 = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertTrue(resp2.json()["cached"])
        self.assertEqual(mock_osrm.call_count, 1)  # OSRM called only once
        self.assertEqual(mock_geo.call_count, 2)    # geocode called only for first request

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_cache_is_case_insensitive(self, *_mocks):
        """'New York, NY' and 'new york, ny' must hit the same cache entry."""
        self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        resp2 = self.client.post(self.url, {"start": "new york, ny", "end": "los angeles, ca"}, format="json")
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertTrue(resp2.json()["cached"])

    # -- Validation errors ---------------------------------------------------

    def test_missing_start_returns_400(self):
        resp = self.client.post(self.url, {"end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_missing_end_returns_400(self):
        resp = self.client.post(self.url, {"start": "New York, NY"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_same_start_and_end_returns_400(self):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "new york, ny"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_empty_body_returns_400(self):
        resp = self.client.post(self.url, {}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    # -- Upstream errors propagate cleanly -----------------------------------

    @patch("routing.views.geocode_location", side_effect=GeocodingError("Cannot resolve 'Narnia'"))
    def test_geocoding_failure_returns_422(self, _):
        resp = self.client.post(self.url, {"start": "Narnia", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(resp.json()["error"], "location_not_found")

    @patch("routing.views.get_route", side_effect=OSRMError("OSRM timeout"))
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_osrm_failure_returns_502(self, *_):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(resp.json()["error"], "routing_service_unavailable")

    @patch("routing.views.find_stations_on_route", return_value=[])
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_no_stations_returns_422(self, *_):
        resp = self.client.post(self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json")
        self.assertEqual(resp.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(resp.json()["error"], "no_stations_found")

    # -- Map endpoint --------------------------------------------------------

    def test_map_endpoint_returns_html(self):
        result = RouteResult.objects.create(
            start_location="austin, tx",
            end_location="dallas, tx",
            start_coords={"lat": 30.27, "lon": -97.74},
            end_coords={"lat": 32.78, "lon": -96.80},
            route_geometry={"type": "LineString", "coordinates": [[-97.74, 30.27], [-96.80, 32.78]]},
            total_distance_miles=195.0,
            total_duration_hours=3.0,
            fuel_stops=[],
            total_fuel_cost=Decimal("0.00"),
            total_gallons_purchased=0.0,
            map_html="<html><body><h1>Test Map</h1></body></html>",
        )
        url = reverse("routing:route-map", kwargs={"route_id": result.pk})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn("text/html", resp["Content-Type"])
        self.assertIn(b"Test Map", resp.content)

    def test_map_endpoint_404_for_unknown_id(self):
        url = reverse("routing:route-map", kwargs={"route_id": uuid.uuid4()})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class FuelStopResponseShapeTest(TestCase):
    """Verify every fuel stop in the response has all required fields."""

    REQUIRED_STOP_FIELDS = {
        "stop_number", "name", "address", "city", "state",
        "latitude", "longitude", "position_miles",
        "price_per_gallon", "gallons_purchased", "cost_at_stop",
        "distance_to_route_miles",
    }

    def setUp(self):
        self.client = APIClient()
        self.url = reverse("routing:plan-route")

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_fuel_stop_fields_present(self, *_mocks):
        resp = self.client.post(
            self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json"
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        for stop in resp.json().get("fuel_stops", []):
            for field in self.REQUIRED_STOP_FIELDS:
                self.assertIn(field, stop, msg=f"Missing field '{field}' in stop: {stop}")

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_stop_numbers_are_sequential(self, *_mocks):
        resp = self.client.post(
            self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json"
        )
        stops = resp.json().get("fuel_stops", [])
        if stops:
            self.assertEqual([s["stop_number"] for s in stops], list(range(1, len(stops) + 1)))

    @patch("routing.views.generate_map_html", return_value="<html>map</html>")
    @patch("routing.views.find_stations_on_route", return_value=MOCK_STATIONS)
    @patch("routing.views.get_route", return_value=MOCK_ROUTE)
    @patch("routing.views.geocode_location", side_effect=[MOCK_GEOCODE_NYC, MOCK_GEOCODE_LA])
    def test_fuel_stops_ordered_by_position(self, *_mocks):
        resp = self.client.post(
            self.url, {"start": "New York, NY", "end": "Los Angeles, CA"}, format="json"
        )
        positions = [s["position_miles"] for s in resp.json().get("fuel_stops", [])]
        self.assertEqual(positions, sorted(positions))
