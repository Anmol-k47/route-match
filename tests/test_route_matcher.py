"""
Unit tests for route_matcher geometry helpers.

No HTTP calls — tests pure haversine math and polyline logic.
Run with: python manage.py test tests.test_route_matcher
"""

import math
from django.test import TestCase

from routing.services.route_matcher import (
    _haversine_miles,
    _cumulative_distances,
    _station_route_proximity,
    EARTH_RADIUS_MILES,
)


class HaversineTest(TestCase):
    """Validate haversine against known distances."""

    def test_zero_distance(self):
        self.assertAlmostEqual(_haversine_miles(40.0, -74.0, 40.0, -74.0), 0.0, places=5)

    def test_nyc_to_la(self):
        d = _haversine_miles(40.71, -74.00, 34.05, -118.24)
        self.assertAlmostEqual(d, 2446, delta=20)  # known great-circle ≈ 2,446 mi

    def test_one_degree_latitude(self):
        # One degree of latitude ≈ 69 miles
        d = _haversine_miles(40.0, -90.0, 41.0, -90.0)
        self.assertAlmostEqual(d, 69.1, delta=1.0)

    def test_symmetry(self):
        d1 = _haversine_miles(35.0, -100.0, 40.0, -80.0)
        d2 = _haversine_miles(40.0, -80.0, 35.0, -100.0)
        self.assertAlmostEqual(d1, d2, places=8)


class CumulativeDistancesTest(TestCase):

    def test_single_segment(self):
        coords = [[-74.0, 40.71], [-118.24, 34.05]]
        cum = _cumulative_distances(coords)
        self.assertEqual(cum[0], 0.0)
        self.assertAlmostEqual(cum[1], 2446, delta=20)

    def test_monotonically_increasing(self):
        coords = [[-74.0, 40.71], [-90.0, 38.0], [-118.24, 34.05]]
        cum = _cumulative_distances(coords)
        self.assertEqual(len(cum), 3)
        self.assertLess(cum[0], cum[1])
        self.assertLess(cum[1], cum[2])

    def test_three_segment_additivity(self):
        """Sum of segment lengths must equal total."""
        coords = [[-74.0, 40.71], [-90.0, 38.0], [-118.24, 34.05]]
        cum = _cumulative_distances(coords)
        seg1 = _haversine_miles(40.71, -74.0, 38.0, -90.0)
        seg2 = _haversine_miles(38.0, -90.0, 34.05, -118.24)
        self.assertAlmostEqual(cum[-1], seg1 + seg2, places=6)


class StationRouteProximityTest(TestCase):

    def _straight_route(self):
        """Simple horizontal route from lon=-100 to lon=-80 at lat=35."""
        return [[-100.0, 35.0], [-90.0, 35.0], [-80.0, 35.0]]

    def test_station_on_route_has_zero_distance(self):
        coords = self._straight_route()
        cum = _cumulative_distances(coords)
        # Station exactly on the midpoint of the route
        dist, pos = _station_route_proximity(35.0, -90.0, coords, cum)
        self.assertAlmostEqual(dist, 0.0, places=3)

    def test_station_perpendicular_to_route(self):
        coords = self._straight_route()
        cum = _cumulative_distances(coords)
        # Station 1 degree north of the route (≈69 miles)
        dist, pos = _station_route_proximity(36.0, -90.0, coords, cum)
        self.assertAlmostEqual(dist, 69.1, delta=2.0)

    def test_station_before_start_clamps_to_start(self):
        coords = self._straight_route()
        cum = _cumulative_distances(coords)
        # Station west of the start should project to position 0
        dist, pos = _station_route_proximity(35.0, -110.0, coords, cum)
        self.assertAlmostEqual(pos, 0.0, places=3)

    def test_station_after_end_clamps_to_end(self):
        coords = self._straight_route()
        cum = _cumulative_distances(coords)
        # Station east of the end clamps to total route length
        dist, pos = _station_route_proximity(35.0, -70.0, coords, cum)
        self.assertAlmostEqual(pos, cum[-1], places=3)

    def test_position_increases_along_route(self):
        coords = self._straight_route()
        cum = _cumulative_distances(coords)
        _, pos_west = _station_route_proximity(35.0, -95.0, coords, cum)
        _, pos_east = _station_route_proximity(35.0, -85.0, coords, cum)
        self.assertLess(pos_west, pos_east)
