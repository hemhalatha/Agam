from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.wishlist.models import WishlistItem
from src.wishlist.schemas import WishlistItemCreate


def list_items(session: Session, user_id: str, limit: int, offset: int) -> tuple[list[WishlistItem], bool]:
    rows = session.scalars(
        select(WishlistItem)
        .where(WishlistItem.user_id == user_id)
        .order_by(WishlistItem.saved_at.desc(), WishlistItem.id.desc())
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return rows[:limit], len(rows) > limit


def add_item(
    session: Session, user_id: str, item: WishlistItemCreate
) -> tuple[WishlistItem, bool]:
    canonical_url = item.url
    existing = session.scalar(
        select(WishlistItem).where(
            WishlistItem.user_id == user_id,
            WishlistItem.canonical_url == canonical_url,
        )
    )
    if existing is not None:
        if item.details is not None:
            existing.details = item.details.model_dump(mode="json")
            session.commit()
            session.refresh(existing)
        return existing, False

    saved_item = WishlistItem(
        user_id=user_id,
        canonical_url=canonical_url,
        url=item.url,
        title=item.title,
        summary=item.summary,
        details=item.details.model_dump(mode="json") if item.details else None,
    )
    session.add(saved_item)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(WishlistItem).where(
                WishlistItem.user_id == user_id,
                WishlistItem.canonical_url == canonical_url,
            )
        )
        if existing is not None:
            return existing, False
        raise
    session.refresh(saved_item)
    return saved_item, True


def delete_item(session: Session, user_id: str, item_id: UUID) -> bool:
    item = session.scalar(
        select(WishlistItem).where(
            WishlistItem.id == item_id,
            WishlistItem.user_id == user_id,
        )
    )
    if item is None:
        return False
    session.delete(item)
    session.commit()
    return True
