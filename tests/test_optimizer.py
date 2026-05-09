"""
Unit tests for the fuel stop optimiser.

These tests are pure Python — no Django DB, no HTTP calls.
Run with: python manage.py test tests.test_optimizer
"""

from django.test import SimpleTestCase
from routing.services.optimizer import optimise_fuel_stops, FuelStop


def _make_station(opis_id: int, pos: float, price: float) -> dict:
    """Factory for minimal station dicts accepted by the optimiser."""
    return {
        "id": opis_id,
        "opis_id": opis_id,
        "name": f"Station {opis_id}",
        "address": "I-XX, EXIT YY",
        "city": "Testville",
        "state": "TX",
        "latitude": 30.0,
        "longitude": -100.0,
        "retail_price": price,
        "position_miles": pos,
        "distance_to_route_miles": 0.5,
    }


class OptimizerBasicTest(SimpleTestCase):
    """Correctness tests for optimise_fuel_stops."""

    def test_single_stop_when_one_station_on_route(self):
        """Car starts full, drives 600 miles. One station at mile 400."""
        stations = [_make_station(1, 400.0, 3.00)]
        stops, cost, gallons = optimise_fuel_stops(stations, total_distance_miles=600)

        self.assertEqual(len(stops), 1)
        self.assertAlmostEqual(stops[0].position_miles, 400.0)
        # Car has 100mi of fuel left at mile 400; needs 200mi more → buy 10gal = $30
        self.assertAlmostEqual(cost, 30.0, places=1)
        self.assertAlmostEqual(gallons, 10.0, places=1)

    def test_prefers_cheaper_station(self):
        """Two stations in range; should stop at cheaper one."""
        stations = [
            _make_station(1, 200.0, 3.50),  # expensive
            _make_station(2, 300.0, 2.80),  # cheaper
        ]
        stops, cost, gallons = optimise_fuel_stops(stations, total_distance_miles=600)

        # Should visit station 2 (cheaper), not 1
        self.assertTrue(any(s.opis_id == 2 for s in stops))
        # Station 1 might still be visited if needed for fuel, but station 2 is cheaper
        cheap_stop = next(s for s in stops if s.opis_id == 2)
        self.assertAlmostEqual(cheap_stop.price_per_gallon, 2.80)

    def test_fills_up_at_cheapest_when_only_expensive_ahead(self):
        """At cheapest station, should fill up completely (not just enough to reach next)."""
        stations = [
            _make_station(1, 200.0, 2.50),   # cheapest
            _make_station(2, 600.0, 3.50),   # expensive, must stop here
        ]
        # Total distance 900, tank 500
        stops, cost, gallons = optimise_fuel_stops(stations, total_distance_miles=900)

        stop1 = next((s for s in stops if s.opis_id == 1), None)
        self.assertIsNotNone(stop1, "Should stop at cheap station")
        # At mile 200 with 300 miles of fuel remaining — should fill up to 500 miles worth
        # (since no cheaper station ahead within range)
        # So buys (500 - 300) / 10 = 20 gal
        self.assertAlmostEqual(stop1.gallons_purchased, 20.0, places=0)

    def test_no_stops_needed_when_destination_within_tank(self):
        """Route shorter than full tank → no stops required."""
        stations = [_make_station(1, 200.0, 3.00)]
        stops, cost, gallons = optimise_fuel_stops(stations, total_distance_miles=400)

        self.assertEqual(len(stops), 0)
        self.assertEqual(cost, 0.0)
        self.assertEqual(gallons, 0.0)

    def test_multiple_stops_long_route(self):
        """Cross-country scenario: 2,800 miles with stations every ~100 miles."""
        import random
        random.seed(42)

        stations = [
            _make_station(i, i * 100.0, round(2.80 + random.uniform(-0.30, 0.50), 3))
            for i in range(1, 28)  # mile 100 … mile 2700
        ]
        stops, cost, gallons = optimise_fuel_stops(stations, total_distance_miles=2800)

        # Must never be zero stops on a 2,800-mile trip with 500-mile tank
        self.assertGreater(len(stops), 0)
        # Total gallons ≤ total needed (280 gal): we started with full tank
        total_needed = 2800 / 10
        self.assertLessEqual(gallons, total_needed)
        # Cost is positive
        self.assertGreater(cost, 0)

    def test_infeasible_route_raises(self):
        """Gap of 600 miles with 500-mile tank → ValueError."""
        stations = [_make_station(1, 700.0, 3.00)]
        with self.assertRaises(ValueError) as ctx:
            optimise_fuel_stops(stations, total_distance_miles=1000)
        self.assertIn("infeasible", str(ctx.exception).lower())

    def test_total_cost_matches_stop_sum(self):
        """total_cost returned == sum of individual stop costs."""
        stations = [
            _make_station(1, 300.0, 3.10),
            _make_station(2, 700.0, 2.90),
            _make_station(3, 1100.0, 3.30),
        ]
        stops, total_cost, _ = optimise_fuel_stops(stations, total_distance_miles=1400)
        computed_sum = sum(s.cost_at_stop for s in stops)
        self.assertAlmostEqual(total_cost, computed_sum, places=1)

    def test_stations_past_destination_ignored(self):
        """Stations at or beyond total_distance_miles are silently excluded."""
        stations = [
            _make_station(1, 300.0, 3.00),
            _make_station(2, 900.0, 2.50),  # past destination
        ]
        stops, _, _ = optimise_fuel_stops(stations, total_distance_miles=700)
        opis_ids = [s.opis_id for s in stops]
        self.assertNotIn(2, opis_ids)

    def test_custom_tank_and_mpg(self):
        """Optimizer respects custom tank_range_miles and mpg parameters."""
        stations = [_make_station(1, 150.0, 3.00)]  # at mile 150
        # 300-mile route, 200-mile tank:
        #   Start full (200mi). Drive 150mi → 50mi left.
        #   Need 150mi more to dest → buy 150mi worth = 150/20 = 7.5 gal → cost $22.50
        stops, cost, gallons = optimise_fuel_stops(
            stations, total_distance_miles=300,
            tank_range_miles=200, mpg=20,
        )
        # Car has 50mi residual (200-150). Needs 150 more miles to dest.
        # Buy (150-50)/20 = 5 gal @ $3.00 = $15.00
        self.assertEqual(len(stops), 1)
        self.assertAlmostEqual(gallons, 5.0, places=1)
        self.assertAlmostEqual(cost, 15.0, places=1)
