from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

from sqlalchemy import ColumnElement, delete, func, or_, select, update
from sqlalchemy.orm import Session

from decorators.database import INJECTED_SESSION, begin_session
from models.share_link import ShareLink

from .base_handler import DBBaseHandler, affected_rows

LAST_USED_DEBOUNCE = timedelta(minutes=5)


def _is_live() -> ColumnElement[bool]:
    return or_(
        ShareLink.expires_at.is_(None),
        ShareLink.expires_at > datetime.now(timezone.utc),
    )


class DBShareLinksHandler(DBBaseHandler):
    @begin_session
    def add_link(
        self, link: ShareLink, session: Session = INJECTED_SESSION
    ) -> ShareLink:
        return session.merge(link)

    @begin_session
    def get_live_link_by_hash(
        self, hashed_token: str, session: Session = INJECTED_SESSION
    ) -> ShareLink | None:
        return session.scalar(
            select(ShareLink).where(ShareLink.hashed_token == hashed_token, _is_live())
        )

    @begin_session
    def get_live_links(
        self, rom_id: int, user_id: int, session: Session = INJECTED_SESSION
    ) -> Sequence[ShareLink]:
        """Return the user's unexpired links to one rom, newest first."""
        return session.scalars(
            select(ShareLink)
            .where(ShareLink.rom_id == rom_id, ShareLink.user_id == user_id, _is_live())
            .order_by(ShareLink.created_at.desc(), ShareLink.id.desc())
        ).all()

    @begin_session
    def count_live_links(
        self, rom_id: int, user_id: int, session: Session = INJECTED_SESSION
    ) -> int:
        return (
            session.scalar(
                select(func.count())
                .select_from(ShareLink)
                .where(
                    ShareLink.rom_id == rom_id, ShareLink.user_id == user_id, _is_live()
                )
            )
            or 0
        )

    @begin_session
    def delete_link(
        self,
        link_id: int,
        rom_id: int,
        user_id: int,
        session: Session = INJECTED_SESSION,
    ) -> bool:
        """Delete the user's link to this rom, and return False if they have no such link."""
        result = session.execute(
            delete(ShareLink)
            .where(
                ShareLink.id == link_id,
                ShareLink.rom_id == rom_id,
                ShareLink.user_id == user_id,
            )
            .execution_options(synchronize_session=False)
        )
        return affected_rows(result) > 0

    @begin_session
    def delete_expired_links(
        self, user_id: int, session: Session = INJECTED_SESSION
    ) -> None:
        session.execute(
            delete(ShareLink)
            .where(
                ShareLink.user_id == user_id,
                ShareLink.expires_at <= datetime.now(timezone.utc),
            )
            .execution_options(synchronize_session=False)
        )

    @begin_session
    def update_last_used(
        self, link_id: int, session: Session = INJECTED_SESSION
    ) -> None:
        now = datetime.now(timezone.utc)
        # The WHERE clause debounces, so concurrent downloads can't race on an earlier read.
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
