import uuid
from django.db import models


class RouteResult(models.Model):
    """
    Cached result of a route-planning request.

    Caching strategy: exact match on normalised (start, end) strings.
    In production, consider fuzzy/coordinate-based cache keys.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # User-supplied locations (normalised to lower-case, stripped)
    start_location = models.CharField(max_length=300)
    end_location = models.CharField(max_length=300)

    # Resolved coordinates
    start_coords = models.JSONField()   # {"lat": float, "lon": float}
    end_coords = models.JSONField()

    # OSRM route data
    route_geometry = models.JSONField()  # GeoJSON LineString
    total_distance_miles = models.FloatField()
    total_duration_hours = models.FloatField()

    # Computed results
    fuel_stops = models.JSONField()      # List[FuelStopDict]
    total_fuel_cost = models.DecimalField(max_digits=10, decimal_places=2)
    total_gallons_purchased = models.FloatField()

    # Pre-rendered Folium map HTML (served via /map/ endpoint)
    map_html = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["start_location", "end_location"]),
        ]

    def __str__(self) -> str:
        return f"{self.start_location} → {self.end_location}"
