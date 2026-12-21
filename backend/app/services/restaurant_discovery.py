from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from backend.app.models import Restaurant
from backend.app.repositories.catalog import (
    get_restaurant,
    list_dishes,
    search_restaurant_candidates,
)
from backend.app.schemas.catalog import (
    DeliveryEstimate,
    DishRead,
    MenuDishRead,
    RestaurantAvailabilityRead,
    RestaurantMenuRead,
    RestaurantRead,
)
from backend.app.services.delivery_estimation import estimate_delivery


def discover_restaurants(
    session: Session,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    dietary_classification: str | None = None,
    maximum_dish_price: Decimal | None = None,
    minimum_rating: Decimal | None = None,
    maximum_delivery_eta_minutes: int | None = None,
    is_open: bool | None = None,
    jain_friendly: bool | None = None,
    destination_latitude: Decimal | None = None,
    destination_longitude: Decimal | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[tuple[Restaurant, DeliveryEstimate | None, bool]]:
    has_destination = (
        destination_latitude is not None and destination_longitude is not None
    )
    candidates = search_restaurant_candidates(
        session,
        city=city,
        cuisine=cuisine,
        dietary_classification=dietary_classification,
        maximum_dish_price=maximum_dish_price,
        minimum_rating=minimum_rating,
        is_open=is_open,
        jain_friendly=jain_friendly,
        limit=None if maximum_delivery_eta_minutes is not None else limit,
        offset=0 if maximum_delivery_eta_minutes is not None else offset,
    )

    matches: list[tuple[Restaurant, DeliveryEstimate | None, bool]] = []
    for restaurant, minimum_preparation in candidates:
        estimate = None
        if has_destination and minimum_preparation is not None:
            estimate = estimate_delivery(
                restaurant,
                minimum_preparation,
                destination_latitude,
                destination_longitude,
            )

        within_delivery_radius = (
            estimate is None
            or estimate.distance_km <= float(restaurant.delivery_radius_km)
        )
        can_accept_orders = (
            restaurant.is_open
            and restaurant.delivery_available
            and minimum_preparation is not None
            and within_delivery_radius
        )
        if maximum_delivery_eta_minutes is not None:
            if estimate is None or estimate.total_eta_minutes > maximum_delivery_eta_minutes:
                continue
            if not within_delivery_radius or not restaurant.delivery_available:
                continue
        matches.append((restaurant, estimate, can_accept_orders))

    if maximum_delivery_eta_minutes is not None:
        return matches[offset : offset + limit]
    return matches


def build_restaurant_availability(
    restaurant: RestaurantRead,
    *,
    has_available_dishes: bool,
    estimated_delivery: DeliveryEstimate | None = None,
) -> RestaurantAvailabilityRead:
    within_delivery_radius = (
        estimated_delivery is None
        or estimated_delivery.distance_km <= float(restaurant.delivery_radius_km)
    )
    return RestaurantAvailabilityRead(
        **restaurant.model_dump(),
        can_accept_orders=(
            restaurant.is_open
            and restaurant.delivery_available
            and has_available_dishes
            and within_delivery_radius
        ),
    )


def get_restaurant_menu(
    session: Session,
    restaurant_id: UUID,
    *,
    destination_latitude: Decimal | None = None,
    destination_longitude: Decimal | None = None,
) -> RestaurantMenuRead | None:
    restaurant = get_restaurant(session, restaurant_id)
    if restaurant is None:
        return None

    available_dishes = list_dishes(
        session,
        restaurant_id=restaurant.id,
        is_available=True,
        limit=None,
    )
    restaurant_read = RestaurantRead.model_validate(restaurant)
    menu_dishes: list[MenuDishRead] = []
    menu_estimate = None
    for dish in available_dishes:
        estimate = None
        if destination_latitude is not None and destination_longitude is not None:
            estimate = estimate_delivery(
                restaurant,
                dish.preparation_time_minutes,
                destination_latitude,
                destination_longitude,
            )
        if menu_estimate is None or (
            estimate is not None
            and estimate.total_eta_minutes < menu_estimate.total_eta_minutes
        ):
            menu_estimate = estimate
        can_order_dish = restaurant.is_open and restaurant.delivery_available
        if estimate is not None:
            can_order_dish = can_order_dish and (
                estimate.distance_km <= float(restaurant.delivery_radius_km)
            )
        menu_dishes.append(
            MenuDishRead(
                **DishRead.model_validate(dish).model_dump(),
                estimated_delivery=estimate,
                orderable=can_order_dish,
            )
        )

    availability = build_restaurant_availability(
        restaurant_read,
        has_available_dishes=bool(available_dishes),
        estimated_delivery=menu_estimate,
    )
    return RestaurantMenuRead(restaurant=availability, dishes=menu_dishes)
