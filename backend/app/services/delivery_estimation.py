import math
from decimal import Decimal

from backend.app.models import Restaurant
from backend.app.schemas.catalog import DeliveryEstimate

EARTH_RADIUS_KM = 6371.0088
ESTIMATED_DELIVERY_SPEED_KMH = 25
ESTIMATE_METHOD = (
    "Estimated from Haversine straight-line distance at 25 km/h plus dish preparation time; not live GPS"
)


def estimate_delivery_distance_km(
    origin_latitude: Decimal,
    origin_longitude: Decimal,
    destination_latitude: Decimal,
    destination_longitude: Decimal,
) -> float:
    latitude_delta = math.radians(float(destination_latitude - origin_latitude))
    longitude_delta = math.radians(float(destination_longitude - origin_longitude))
    origin_latitude_radians = math.radians(float(origin_latitude))
    destination_latitude_radians = math.radians(float(destination_latitude))

    haversine_value = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(origin_latitude_radians)
        * math.cos(destination_latitude_radians)
        * math.sin(longitude_delta / 2) ** 2
    )
    central_angle = 2 * math.asin(math.sqrt(min(1.0, haversine_value)))
    return EARTH_RADIUS_KM * central_angle


def estimate_delivery(
    restaurant: Restaurant,
    preparation_time_minutes: int,
    destination_latitude: Decimal,
    destination_longitude: Decimal,
) -> DeliveryEstimate:
    distance_km = estimate_delivery_distance_km(
        restaurant.latitude,
        restaurant.longitude,
        destination_latitude,
        destination_longitude,
    )
    travel_time_minutes = math.ceil(
        distance_km / ESTIMATED_DELIVERY_SPEED_KMH * 60
    )
    return DeliveryEstimate(
        distance_km=distance_km,
        preparation_time_minutes=preparation_time_minutes,
        travel_time_minutes=travel_time_minutes,
        total_eta_minutes=preparation_time_minutes + travel_time_minutes,
        is_estimate=True,
        method=ESTIMATE_METHOD,
    )
