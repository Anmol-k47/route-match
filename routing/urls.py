from django.urls import path
from .views import PlanRouteView, RouteMapView

app_name = "routing"

urlpatterns = [
    path("route/", PlanRouteView.as_view(), name="plan-route"),
    path("route/<uuid:route_id>/map/", RouteMapView.as_view(), name="route-map"),
]
