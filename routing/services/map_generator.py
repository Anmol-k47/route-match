"""
Map generator: produces a Folium-based interactive HTML map of the route.

The HTML is stored in RouteResult.map_html and served at GET /api/v1/route/{id}/map/.
"""

import folium
from folium.plugins import MarkerCluster


def generate_map_html(
    route_geometry: dict,
    fuel_stops: list[dict],
    start_coords: dict,
    end_coords: dict,
    start_label: str = "Start",
    end_label: str = "End",
    total_cost: float = 0.0,
) -> str:
    """
    Build a Folium map and return it as an HTML string.

    Args:
        route_geometry: GeoJSON LineString from OSRM (coordinates = [[lon, lat], ...])
        fuel_stops: list of FuelStop.to_dict() results
        start_coords / end_coords: {"lat": float, "lon": float}
        start_label / end_label: display names for endpoints
        total_cost: total fuel spend for the info panel

    Returns:
        Full HTML string (self-contained, ready to serve).
    """
    coords = route_geometry["coordinates"]  # [[lon, lat], ...]

    # Centre map on route midpoint.
    mid = coords[len(coords) // 2]
    m = folium.Map(
        location=[mid[1], mid[0]],
        zoom_start=5,
        tiles="OpenStreetMap",
    )

    # --- Route polyline ---
    route_latlng = [[c[1], c[0]] for c in coords]
    folium.PolyLine(
        route_latlng,
        color="#2563EB",
        weight=4,
        opacity=0.8,
        tooltip="Route",
    ).add_to(m)

    # --- Start marker ---
    folium.Marker(
        location=[start_coords["lat"], start_coords["lon"]],
        popup=folium.Popup(f"<b>🟢 Start</b><br>{start_label}", max_width=200),
        icon=folium.Icon(color="green", icon="play", prefix="fa"),
    ).add_to(m)

    # --- End marker ---
    folium.Marker(
        location=[end_coords["lat"], end_coords["lon"]],
        popup=folium.Popup(f"<b>🔴 End</b><br>{end_label}", max_width=200),
        icon=folium.Icon(color="red", icon="flag", prefix="fa"),
    ).add_to(m)

    # --- Fuel stop markers ---
    for i, stop in enumerate(fuel_stops, start=1):
        popup_html = (
            f"<b>⛽ Stop {i}: {stop['name']}</b><br>"
            f"{stop['address']}<br>"
            f"{stop['city']}, {stop['state']}<br>"
            f"<hr style='margin:4px 0'>"
            f"Price: <b>${stop['price_per_gallon']:.3f}/gal</b><br>"
            f"Purchase: {stop['gallons_purchased']:.1f} gal "
            f"= <b>${stop['cost_at_stop']:.2f}</b><br>"
            f"At mile {stop['position_miles']:.0f} of route"
        )
        folium.Marker(
            location=[stop["latitude"], stop["longitude"]],
            popup=folium.Popup(popup_html, max_width=280),
            tooltip=f"Stop {i}: ${stop['price_per_gallon']:.3f}/gal",
            icon=folium.Icon(color="orange", icon="tint", prefix="fa"),
        ).add_to(m)

    # --- Info panel (floating HTML overlay) ---
    panel_html = (
        '<div style="'
        "position:fixed;bottom:30px;left:30px;z-index:1000;"
        "background:white;padding:12px 16px;border-radius:8px;"
        "box-shadow:0 2px 8px rgba(0,0,0,0.3);font-family:sans-serif;"
        "font-size:13px;max-width:220px;"
        '">'
        f"<b>Fuel Plan Summary</b><br>"
        f"Stops: {len(fuel_stops)}<br>"
        f"<b>Total cost: ${total_cost:.2f}</b>"
        "</div>"
    )
    m.get_root().html.add_child(folium.Element(panel_html))

    return m._repr_html_()
