from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from backend.app.models import Cart, CartItem, Dish, User
from backend.app.schemas.cart import CartItemRead, CartRead
from backend.app.schemas.catalog import DishRead

MAX_CART_ITEM_QUANTITY = 99
UNKNOWN_ALLERGEN_MARKERS = (
    "unknown",
    "uncertain",
    "unspecified",
    "not provided",
    "not available",
    "may contain",
    "cross contact",
    "cross contamination",
    "cross-contamination",
    "n/a",
    "n a",
    "none",
)


class CartPolicyViolation(Exception):
    pass


def _active_cart_statement(user_id: UUID):
    return (
        select(Cart)
        .options(selectinload(Cart.items).joinedload(CartItem.dish).joinedload(Dish.restaurant))
        .where(Cart.user_id == user_id, Cart.status == "active")
        .with_for_update()
    )


def load_active_cart(session: Session, user_id: UUID) -> Cart | None:
    return session.scalar(_active_cart_statement(user_id))


def _advance_cart_version(session: Session, cart: Cart) -> None:
    result = session.execute(
        update(Cart)
        .where(
            Cart.id == cart.id,
            Cart.status == "active",
            Cart.version == cart.version,
        )
        .values(version=Cart.version + 1)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        session.rollback()
        raise CartPolicyViolation("Cart changed concurrently; reload it and retry")
    cart.version += 1


def get_or_create_active_cart(session: Session, user_id: UUID) -> Cart:
    statement = _active_cart_statement(user_id)
    cart = session.scalar(statement)
    if cart is not None:
        return cart

    cart = Cart(user_id=user_id)
    session.add(cart)
    try:
        session.flush()
        session.commit()
    except IntegrityError:
        session.rollback()
        cart = session.scalar(statement)
        if cart is None:
            raise
    return cart


def _load_dish(session: Session, dish_id: UUID) -> Dish | None:
    return session.scalar(
        select(Dish)
        .options(joinedload(Dish.restaurant))
        .where(Dish.id == dish_id)
    )


def _normalize_allergen(value: str) -> str:
    normalized = " ".join(
        value.strip().casefold().replace("_", " ").replace("-", " ").split()
    )
    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "soya": "soy",
        "eggs": "egg",
        "dairy": "milk",
    }
    return aliases.get(normalized, normalized)


def validate_dish_for_user(user: User, dish: Dish) -> None:
    if not dish.is_available:
        raise CartPolicyViolation("Dish is not currently available")
    if not dish.restaurant.is_open or not dish.restaurant.delivery_available:
        raise CartPolicyViolation("Restaurant is not currently accepting orders")

    profile = user.profile
    diet = profile.diet if profile is not None else "veg"
    classification = dish.dietary_classification
    if classification not in {"vegetarian", "eggetarian", "non_vegetarian"}:
        raise CartPolicyViolation("Dish dietary classification is unavailable")
    if diet == "veg" and classification != "vegetarian":
        raise CartPolicyViolation("Dish does not meet the vegetarian preference")
    if diet == "jain" and (
        classification != "vegetarian" or not dish.jain_friendly
    ):
        raise CartPolicyViolation("Dish is not explicitly marked Jain-friendly")
    if diet == "eggetarian" and classification not in {"vegetarian", "eggetarian"}:
        raise CartPolicyViolation(
            "Dish is not classified as vegetarian or egg-only and is not suitable for an eggetarian profile"
        )
    if diet not in {"veg", "nonveg", "jain", "eggetarian"}:
        raise CartPolicyViolation("User dietary preference is unavailable")

    user_allergens = profile.allergens if profile is not None else []
    if user_allergens is None:
        raise CartPolicyViolation("Allergen preferences are unavailable")
    if not user_allergens:
        return
    if not dish.allergen_information_complete or not isinstance(dish.allergens, list):
        raise CartPolicyViolation(
            "Dish allergen information is missing or incomplete"
        )

    normalized_user_allergens: set[str] = set()
    for allergen in user_allergens:
        if not isinstance(allergen, str) or not allergen.strip():
            raise CartPolicyViolation("User allergen preferences are invalid")
        normalized_user_allergens.add(_normalize_allergen(allergen))

    dish_allergens: set[str] = set()
    for allergen in dish.allergens:
        if not isinstance(allergen, str) or not allergen.strip():
            raise CartPolicyViolation("Dish allergen information is uncertain")
        normalized = _normalize_allergen(allergen)
        if any(marker in normalized for marker in UNKNOWN_ALLERGEN_MARKERS):
            raise CartPolicyViolation("Dish allergen information is uncertain")
        dish_allergens.add(normalized)
    if dish.egg_classification == "contains_egg" and "egg" not in dish_allergens:
        raise CartPolicyViolation("Dish allergen data conflicts with its egg classification")
    if dish.egg_classification == "egg_free" and "egg" in dish_allergens:
        raise CartPolicyViolation("Dish allergen data conflicts with its egg classification")
    if normalized_user_allergens.intersection(dish_allergens):
        raise CartPolicyViolation("Dish contains an allergen in the user profile")


def add_cart_item(
    session: Session,
    user: User,
    dish_id: UUID,
    quantity: int,
) -> CartItem | None:
    dish = _load_dish(session, dish_id)
    if dish is None:
        return None
    validate_dish_for_user(user, dish)

    cart = get_or_create_active_cart(session, user.id)
    if any(item.dish.restaurant_id != dish.restaurant_id for item in cart.items):
        raise CartPolicyViolation("A cart can contain dishes from only one restaurant")

    item = next((item for item in cart.items if item.dish_id == dish.id), None)
    if item is not None:
        if item.quantity + quantity > MAX_CART_ITEM_QUANTITY:
            raise CartPolicyViolation(
                f"Cart item quantity cannot exceed {MAX_CART_ITEM_QUANTITY}"
            )
        item.quantity += quantity
        item.unit_price = dish.price
    else:
        item = CartItem(
            dish=dish,
            quantity=quantity,
            unit_price=dish.price,
        )
        cart.items.append(item)
    _advance_cart_version(session, cart)
    session.commit()
    return item


def update_cart_item(
    session: Session,
    user: User,
    item_id: UUID,
    quantity: int,
) -> CartItem | None:
    cart = session.scalar(_active_cart_statement(user.id))
    if cart is None:
        return None
    item = next((cart_item for cart_item in cart.items if cart_item.id == item_id), None)
    if item is None:
        return None
    validate_dish_for_user(user, item.dish)
    item.quantity = quantity
    item.unit_price = item.dish.price
    _advance_cart_version(session, cart)
    session.commit()
    return item


def delete_cart_item(session: Session, user_id: UUID, item_id: UUID) -> bool:
    cart = session.scalar(_active_cart_statement(user_id))
    if cart is None:
        return False
    item = next((cart_item for cart_item in cart.items if cart_item.id == item_id), None)
    if item is None:
        return False
    cart.items.remove(item)
    _advance_cart_version(session, cart)
    session.commit()
    return True


def clear_active_cart(session: Session, user_id: UUID) -> None:
    cart = session.scalar(_active_cart_statement(user_id))
    if cart is None or not cart.items:
        return
    cart.items.clear()
    _advance_cart_version(session, cart)
    session.commit()


def _is_orderable_for_user(user: User, item: CartItem) -> bool:
    try:
        validate_dish_for_user(user, item.dish)
    except CartPolicyViolation:
        return False
    return True


def cart_item_read(user: User, item: CartItem) -> CartItemRead:
    subtotal = item.unit_price * item.quantity
    return CartItemRead(
        id=item.id,
        dish=DishRead.model_validate(item.dish),
        quantity=item.quantity,
        unit_price=item.unit_price,
        subtotal=subtotal,
        orderable=_is_orderable_for_user(user, item),
    )


def build_cart_read(user: User, cart: Cart) -> CartRead:
    if len({item.dish.restaurant_id for item in cart.items}) > 1:
        raise CartPolicyViolation("Cart contains dishes from multiple restaurants")

    ordered_cart_items = sorted(cart.items, key=lambda item: str(item.id))
    items = [cart_item_read(user, item) for item in ordered_cart_items]
    subtotal = sum((item.subtotal for item in items), Decimal("0.00"))
    restaurant = (
        ordered_cart_items[0].dish.restaurant if ordered_cart_items else None
    )
    delivery_fee = restaurant.delivery_fee if restaurant is not None else Decimal("0.00")
    return CartRead(
        id=cart.id,
        status="active",
        version=cart.version,
        restaurant_id=restaurant.id if restaurant is not None else None,
        items=items,
        subtotal=subtotal,
        delivery_fee=delivery_fee,
        total=subtotal + delivery_fee,
    )


def cart_read(session: Session, user: User) -> CartRead:
    return build_cart_read(user, get_or_create_active_cart(session, user.id))
