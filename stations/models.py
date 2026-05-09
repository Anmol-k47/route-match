from django.db import models


US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
    "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
    "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
    "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
    "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
}


class FuelStation(models.Model):
    """
    Truck-stop fuel station sourced from the OPIS dataset.
    One row per unique OPIS ID (minimum retail price kept for duplicates).
    Coordinates are city-centroid level (Nominatim geocoding).
    """

    opis_id = models.IntegerField(unique=True, db_index=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=400)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=10, db_index=True)
    rack_id = models.IntegerField(null=True, blank=True)
    retail_price = models.DecimalField(max_digits=8, decimal_places=5)

    # Populated by `load_fuel_data` management command
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    geocoded = models.BooleanField(default=False, db_index=True)

    class Meta:
        indexes = [
            # Composite index used by bounding-box filter in route_matcher
            models.Index(fields=["latitude", "longitude"]),
            models.Index(fields=["geocoded", "state"]),
        ]
        ordering = ["retail_price"]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state}) — ${self.retail_price}"
