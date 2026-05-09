import logging

from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """
    Wrap DRF's default handler, then add a consistent error shape for
    application-level exceptions (geocoding failures, OSRM errors, etc.).
    """
    response = exception_handler(exc, context)

    if response is not None:
        return response  # DRF already handled it (validation errors, 404s…)

    # Unhandled application exceptions → 502 or 500
    from routing.services.osrm import OSRMError
    from routing.services.geocoding import GeocodingError

    if isinstance(exc, GeocodingError):
        logger.warning("GeocodingError: %s", exc)
        return Response(
            {"error": "location_not_found", "detail": str(exc)},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    if isinstance(exc, OSRMError):
        logger.error("OSRMError: %s", exc)
        return Response(
            {"error": "routing_service_unavailable", "detail": str(exc)},
            status=status.HTTP_502_BAD_GATEWAY,
        )

    if isinstance(exc, ValueError):
        logger.warning("ValueError in view: %s", exc)
        return Response(
            {"error": "invalid_route", "detail": str(exc)},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    logger.exception("Unhandled exception in view: %s", exc)
    return Response(
        {"error": "internal_server_error", "detail": "An unexpected error occurred."},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
