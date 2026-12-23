from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.orm import Session

from decorators.database import INJECTED_SESSION, begin_session
from models.share_link import ShareLink

LAST_USED_DEBOUNCE = timedelta(minutes=5)


def _is_live() -> ColumnElement[bool]:
    return or_(
        ShareLink.expires_at.is_(None),
        ShareLink.expires_at > datetime.now(timezone.utc),
    )


@begin_session
def add_link(link: ShareLink, session: Session = INJECTED_SESSION) -> ShareLink:
    return session.merge(link)


@begin_session
def get_live_link_by_hash(
    hashed_token: str, session: Session = INJECTED_SESSION
) -> ShareLink | None:
    return session.scalar(
        select(ShareLink).where(ShareLink.hashed_token == hashed_token, _is_live())
    )


@begin_session
def get_live_links(
    rom_id: int, user_id: int, session: Session = INJECTED_SESSION
) -> Sequence[ShareLink]:
    """Return the user's unexpired links to one rom, newest first."""
    return session.scalars(
        select(ShareLink)
        .where(ShareLink.rom_id == rom_id, ShareLink.user_id == user_id, _is_live())
        .order_by(ShareLink.created_at.desc(), ShareLink.id.desc())
    ).all()


@begin_session
def count_live_links(
    rom_id: int, user_id: int, session: Session = INJECTED_SESSION
) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(ShareLink)
            .where(ShareLink.rom_id == rom_id, ShareLink.user_id == user_id, _is_live())
        )
        or 0
    )


@begin_session
def delete_link(
    link_id: int, user_id: int, session: Session = INJECTED_SESSION
) -> ShareLink | None:
    """Delete the user's link and return it, or None if they have no such link."""
    link = session.scalar(
        select(ShareLink).where(ShareLink.id == link_id, ShareLink.user_id == user_id)
    )
    if link is not None:
        session.delete(link)
    return link


@begin_session
def delete_expired_links(user_id: int, session: Session = INJECTED_SESSION) -> None:
    session.execute(
        delete(ShareLink)
        .where(
            ShareLink.user_id == user_id,
            ShareLink.expires_at <= datetime.now(timezone.utc),
        )
        .execution_options(synchronize_session=False)
    )


@begin_session
def update_last_used(link_id: int, session: Session = INJECTED_SESSION) -> None:
    """Record that a link was used, at most once per debounce window."""
    now = datetime.now(timezone.utc)
    session.execute(
        update(ShareLink)
        .where(
            ShareLink.id == link_id,
            or_(
                ShareLink.last_used_at.is_(None),
                ShareLink.last_used_at < now - LAST_USED_DEBOUNCE,
            ),
        )
        .values(last_used_at=now)
        .execution_options(synchronize_session=False)
    )
