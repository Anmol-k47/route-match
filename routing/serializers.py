from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    """Validates the POST body for route planning requests."""

    start = serializers.CharField(
        max_length=300,
        help_text="Starting location within the USA (e.g. 'New York, NY').",
    )
    end = serializers.CharField(
        max_length=300,
        help_text="Destination within the USA (e.g. 'Los Angeles, CA').",
    )

    def validate_start(self, value: str) -> str:
        return value.strip()

    def validate_end(self, value: str) -> str:
        return value.strip()

    def validate(self, attrs):
        if attrs["start"].lower() == attrs["end"].lower():
            raise serializers.ValidationError(
                {"end": "Start and end locations must be different."}
            )
        return attrs


class FuelStopSerializer(serializers.Serializer):
    """Read-only representation of a single optimised fuel stop."""

    stop_number = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    position_miles = serializers.FloatField()
    price_per_gallon = serializers.FloatField()
    gallons_purchased = serializers.FloatField()
    cost_at_stop = serializers.FloatField()
    distance_to_route_miles = serializers.FloatField()


class RouteResultSerializer(serializers.Serializer):
    """Full API response for a planned route."""

    route_id = serializers.UUIDField()
    start = serializers.CharField()
    end = serializers.CharField()
    total_distance_miles = serializers.FloatField()
    total_duration_hours = serializers.FloatField()
    total_fuel_cost_usd = serializers.FloatField()
    total_gallons_purchased = serializers.FloatField()
    fuel_stops_count = serializers.IntegerField()
    fuel_stops = FuelStopSerializer(many=True)
    route_geometry = serializers.DictField(
        help_text="GeoJSON LineString of the full driving route."
    )
    map_url = serializers.URLField(help_text="Interactive HTML map of the route.")
    cached = serializers.BooleanField(
        help_text="True if this result was served from cache (no external API calls)."
    )
