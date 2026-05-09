"""
Fuel stop optimiser.

Problem
-------
Given a list of fuel stations along a route (each with a position in miles and a
retail price), determine which stations to stop at and how many gallons to purchase
at each, such that:
  - The vehicle never runs out of fuel  (tank range = 500 miles)
  - Total fuel cost is minimised

Algorithm (greedy, O(n))
------------------------
The vehicle starts at mile 0 with a full tank.

At every decision point:
  1. Among all reachable stations, travel to the CHEAPEST one.
  2. At that station, decide how much to buy:
       a. If a CHEAPER station exists within the remaining tank range → buy only
          enough to reach it (avoid overpaying here).
       b. Otherwise → fill the tank completely (this is the cheapest fuel we'll
          see for the next 500 miles).

This greedy is near-optimal for the continuous version of the problem. It can
under-buy at step 2a if there are complex price oscillations, but it is a well-
studied heuristic that performs very well in practice and runs in linear time.

Fuel accounting
---------------
The car starts with a full tank (50 gal at 10 mpg = 500-mile range). That initial
fuel has no cost attributed to this trip. We report only the fuel PURCHASED at
stops during the trip.
"""

import logging
from dataclasses import dataclass, asdict
from typing import Any

logger = logging.getLogger(__name__)

TANK_RANGE_MILES = 500.0
MPG = 10.0


@dataclass
class FuelStop:
    # Station identity
    station_id: int
    opis_id: int
    name: str
    address: str
    city: str
    state: str
    latitude: float
    longitude: float

    # Position along route
    position_miles: float

    # Pricing & purchase
    price_per_gallon: float
    gallons_purchased: float
    cost_at_stop: float

    # Informational
    distance_to_route_miles: float

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["cost_at_stop"] = round(d["cost_at_stop"], 2)
        d["gallons_purchased"] = round(d["gallons_purchased"], 3)
        d["position_miles"] = round(d["position_miles"], 1)
        d["price_per_gallon"] = round(d["price_per_gallon"], 5)
        return d


def optimise_fuel_stops(
    stations: list[dict[str, Any]],
    total_distance_miles: float,
    tank_range_miles: float = TANK_RANGE_MILES,
    mpg: float = MPG,
) -> tuple[list[FuelStop], float, float]:
    """
    Compute the optimal sequence of fuel stops.

    Args:
        stations: list of station dicts (from route_matcher), each must have:
                  position_miles, retail_price, and station identity fields.
        total_distance_miles: route length.
        tank_range_miles: max distance on a full tank.
        mpg: fuel efficiency.

    Returns:
        (stops, total_cost, total_gallons_purchased)

    Raises:
        ValueError: if the route is infeasible (gap > tank range between stations).
    """
    if total_distance_miles <= 0:
        raise ValueError("total_distance_miles must be positive.")

    tank_size_gallons = tank_range_miles / mpg

    # Sort by position ascending; discard stations at or past the destination.
    sorted_stations = sorted(
        (s for s in stations if s["position_miles"] < total_distance_miles),
        key=lambda s: s["position_miles"],
    )

    _check_route_feasibility(sorted_stations, total_distance_miles, tank_range_miles)

    stops: list[FuelStop] = []
    total_cost = 0.0
    total_gallons = 0.0

    current_pos = 0.0
    current_fuel_miles = tank_range_miles  # start full

    while current_pos + current_fuel_miles < total_distance_miles:
        max_reach = current_pos + current_fuel_miles
        reachable = [
            s for s in sorted_stations
            if current_pos < s["position_miles"] <= max_reach
        ]

        if not reachable:
            raise ValueError(
                f"No reachable fuel station from mile {current_pos:.0f} "
                f"(max reach: {max_reach:.0f} miles). "
                "The route may pass through an area with no truck stops."
            )

        # Step 1: Travel to cheapest reachable station.
        best = min(reachable, key=lambda s: s["retail_price"])
        distance_driven = best["position_miles"] - current_pos
        current_fuel_miles -= distance_driven
        current_pos = best["position_miles"]

        # Step 2: Decide how many gallons to buy.
        gallons_to_buy = _gallons_to_purchase(
            best,
            current_fuel_miles,
            sorted_stations,
            current_pos,
            total_distance_miles,
            tank_range_miles,
            tank_size_gallons,
            mpg,
        )

        if gallons_to_buy > 0.001:
            cost = gallons_to_buy * best["retail_price"]
            total_cost += cost
            total_gallons += gallons_to_buy
            current_fuel_miles += gallons_to_buy * mpg

            stops.append(
                FuelStop(
                    station_id=best["id"],
                    opis_id=best["opis_id"],
                    name=best["name"],
                    address=best["address"],
                    city=best["city"],
                    state=best["state"],
                    latitude=best["latitude"],
                    longitude=best["longitude"],
                    position_miles=best["position_miles"],
                    price_per_gallon=best["retail_price"],
                    gallons_purchased=gallons_to_buy,
                    cost_at_stop=cost,
                    distance_to_route_miles=best.get("distance_to_route_miles", 0.0),
                )
            )

    logger.info(
        "Optimiser: %d stops, $%.2f total, %.1f gallons",
        len(stops), total_cost, total_gallons,
    )
    return stops, round(total_cost, 2), round(total_gallons, 3)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _gallons_to_purchase(
    current_station: dict,
    current_fuel_miles: float,
    all_stations: list[dict],
    current_pos: float,
    total_distance_miles: float,
    tank_range_miles: float,
    tank_size_gallons: float,
    mpg: float,
) -> float:
    """
    Determine how many gallons to buy at current_station.

    Logic:
    - Find the first (nearest) cheaper-or-equal station within tank range ahead.
    - If found: buy just enough to reach it with a hair of margin (0.5-mile buffer).
    - If not found (we're at the cheapest for next 500 miles): fill up completely,
      but cap at what's needed to reach the destination.
    """
    remaining_to_destination = total_distance_miles - current_pos

    # Look for a cheaper-or-equal station ahead within full-tank range.
    cheaper_ahead = [
        s for s in all_stations
        if s["position_miles"] > current_pos
        and s["position_miles"] <= current_pos + tank_range_miles
        and s["retail_price"] <= current_station["retail_price"]
    ]

    if cheaper_ahead:
        # Target: nearest cheaper station (greedy safety — reach it first).
        target = min(cheaper_ahead, key=lambda s: s["position_miles"])
        miles_to_target = target["position_miles"] - current_pos
        # Buy just enough, with a tiny buffer to avoid arriving on fumes.
        deficit_miles = max(0.0, miles_to_target - current_fuel_miles + 0.5)
        gallons_to_buy = deficit_miles / mpg
    else:
        # Cheapest for next 500 miles — fill up, but no more than needed for trip.
        max_useful_miles = min(tank_range_miles, remaining_to_destination)
        gallons_to_buy = max(0.0, (max_useful_miles - current_fuel_miles) / mpg)

    # Clamp to tank capacity.
    return min(gallons_to_buy, tank_size_gallons - current_fuel_miles / mpg)


def _check_route_feasibility(
    sorted_stations: list[dict],
    total_distance_miles: float,
    tank_range_miles: float,
) -> None:
    """
    Validate there are no gaps > tank_range_miles between consecutive reachable points.
    Raises ValueError with a descriptive message if infeasible.
    """
    positions = [0.0] + [s["position_miles"] for s in sorted_stations] + [total_distance_miles]
    for i in range(len(positions) - 1):
        gap = positions[i + 1] - positions[i]
        if gap > tank_range_miles:
            raise ValueError(
                f"Route is infeasible: {gap:.0f}-mile gap between "
                f"mile {positions[i]:.0f} and mile {positions[i+1]:.0f} — "
                f"exceeds tank range of {tank_range_miles:.0f} miles. "
                "Try a route with more fuel stations, or increase tank range."
            )
