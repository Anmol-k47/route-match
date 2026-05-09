from django.contrib import admin
from .models import RouteResult


@admin.register(RouteResult)
class RouteResultAdmin(admin.ModelAdmin):
    list_display = (
        "id", "start_location", "end_location",
        "total_distance_miles", "total_fuel_cost", "created_at",
    )
    readonly_fields = (
        "id", "start_coords", "end_coords", "route_geometry",
        "fuel_stops", "map_html", "created_at",
    )
    list_filter = ("created_at",)
    search_fields = ("start_location", "end_location")
    ordering = ("-created_at",)
