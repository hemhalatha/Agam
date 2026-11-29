from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from src.db import get_wishlist_session
from src.util.firebase_auth import get_current_firebase_user
from src.wishlist import repository
from src.wishlist.schemas import (
    WishlistItemCreate,
    WishlistItemEnvelope,
    WishlistItemResponse,
    WishlistPage,
)

router = APIRouter(prefix="/api/v1/wishlist/items", tags=["wishlist"])


@router.get("", response_model=WishlistPage)
def get_wishlist_items(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_wishlist_session),
):
    items, has_more = repository.list_items(
        session, firebase_user["uid"], limit, offset
    )
    return {
        "data": items,
        "meta": {"limit": limit, "offset": offset, "has_more": has_more},
    }


@router.post(
    "",
    response_model=WishlistItemEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def save_wishlist_item(
    item: WishlistItemCreate,
    response: Response,
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_wishlist_session),
):
    saved_item, created = repository.add_item(session, firebase_user["uid"], item)
    if not created:
        response.status_code = status.HTTP_200_OK
    return {"data": saved_item}


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_wishlist_item(
    item_id: UUID,
    firebase_user: dict = Depends(get_current_firebase_user),
    session: Session = Depends(get_wishlist_session),
):
    removed = repository.delete_item(session, firebase_user["uid"], item_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Saved property not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
