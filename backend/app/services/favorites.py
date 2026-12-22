from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.models import (
    Dish,
    Restaurant,
    UserFavoriteDish,
    UserFavoriteRestaurant,
)


class FavoriteTargetNotFound(Exception):
    """Raised when the catalog item to favourite no longer exists."""


def add_dish_favorite(session: Session, user_id: UUID, dish_id: UUID) -> UserFavoriteDish:
    if session.get(Dish, dish_id) is None:
        raise FavoriteTargetNotFound
    existing = session.scalar(
        select(UserFavoriteDish).where(
            UserFavoriteDish.user_id == user_id,
            UserFavoriteDish.dish_id == dish_id,
        )
    )
    if existing is not None:
        return existing

    favorite = UserFavoriteDish(user_id=user_id, dish_id=dish_id)
    try:
        # The savepoint allows a concurrent duplicate PUT to lose the unique
        # constraint race without invalidating the request's outer transaction.
        with session.begin_nested():
            session.add(favorite)
            session.flush()
    except IntegrityError:
        existing = session.scalar(
            select(UserFavoriteDish).where(
                UserFavoriteDish.user_id == user_id,
                UserFavoriteDish.dish_id == dish_id,
            )
        )
        if existing is None:
            raise
        favorite = existing
    session.commit()
    return favorite


def remove_dish_favorite(session: Session, user_id: UUID, dish_id: UUID) -> None:
    favorite = session.scalar(
        select(UserFavoriteDish).where(
            UserFavoriteDish.user_id == user_id,
            UserFavoriteDish.dish_id == dish_id,
        )
    )
    if favorite is not None:
        session.delete(favorite)
        session.commit()


def add_restaurant_favorite(
    session: Session, user_id: UUID, restaurant_id: UUID
) -> UserFavoriteRestaurant:
    if session.get(Restaurant, restaurant_id) is None:
        raise FavoriteTargetNotFound
    existing = session.scalar(
        select(UserFavoriteRestaurant).where(
            UserFavoriteRestaurant.user_id == user_id,
            UserFavoriteRestaurant.restaurant_id == restaurant_id,
        )
    )
    if existing is not None:
        return existing

    favorite = UserFavoriteRestaurant(user_id=user_id, restaurant_id=restaurant_id)
    try:
        with session.begin_nested():
            session.add(favorite)
            session.flush()
    except IntegrityError:
        existing = session.scalar(
            select(UserFavoriteRestaurant).where(
                UserFavoriteRestaurant.user_id == user_id,
                UserFavoriteRestaurant.restaurant_id == restaurant_id,
            )
        )
        if existing is None:
            raise
        favorite = existing
    session.commit()
    return favorite


def remove_restaurant_favorite(
    session: Session, user_id: UUID, restaurant_id: UUID
) -> None:
    favorite = session.scalar(
        select(UserFavoriteRestaurant).where(
            UserFavoriteRestaurant.user_id == user_id,
            UserFavoriteRestaurant.restaurant_id == restaurant_id,
        )
    )
    if favorite is not None:
        session.delete(favorite)
        session.commit()


def list_favorites(
    session: Session, user_id: UUID
) -> tuple[list[UserFavoriteDish], list[UserFavoriteRestaurant]]:
    dishes = session.scalars(
        select(UserFavoriteDish)
        .where(UserFavoriteDish.user_id == user_id)
        .options(selectinload(UserFavoriteDish.dish).selectinload(Dish.restaurant))
        .order_by(UserFavoriteDish.created_at.desc(), UserFavoriteDish.id)
    ).all()
    restaurants = session.scalars(
        select(UserFavoriteRestaurant)
        .where(UserFavoriteRestaurant.user_id == user_id)
        .options(selectinload(UserFavoriteRestaurant.restaurant))
        .order_by(UserFavoriteRestaurant.created_at.desc(), UserFavoriteRestaurant.id)
    ).all()
    return list(dishes), list(restaurants)

