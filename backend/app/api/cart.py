from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.api.auth import get_current_user
from backend.app.core.database import get_db
from backend.app.models import User
from backend.app.schemas.cart import (
    CartItemAdd,
    CartItemQuantityUpdate,
    CartItemRead,
    CartRead,
)
from backend.app.services.cart import (
    CartPolicyViolation,
    add_cart_item,
    cart_item_read,
    cart_read,
    clear_active_cart,
    delete_cart_item,
    update_cart_item,
)

router = APIRouter(prefix="/api/cart", tags=["cart"])


@router.post(
    "/items",
    response_model=CartItemRead,
    status_code=status.HTTP_201_CREATED,
)
def add_item(
    request: CartItemAdd,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartItemRead:
    try:
        item = add_cart_item(session, user, request.dish_id, request.quantity)
    except CartPolicyViolation as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dish not found")
    return cart_item_read(user, item)


@router.get("", response_model=CartRead)
def get_cart(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartRead:
    try:
        return cart_read(session, user)
    except CartPolicyViolation as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error


@router.put("/items/{item_id}", response_model=CartItemRead)
def update_item(
    item_id: UUID,
    request: CartItemQuantityUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> CartItemRead:
    try:
        item = update_cart_item(session, user, item_id, request.quantity)
    except CartPolicyViolation as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")
    return cart_item_read(user, item)


@router.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_item(
    item_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    if not delete_cart_item(session, user.id, item_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cart item not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_cart(
    user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> Response:
    clear_active_cart(session, user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
