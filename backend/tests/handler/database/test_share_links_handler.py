from datetime import datetime, timedelta, timezone

import pytest

from handler.database import db_share_link_handler
from handler.share_links import create_share_link, touch_share_link
from models.rom import Rom
from models.share_link import ShareLink
from models.user import User
from utils.datetime import to_utc


def _link(rom: Rom, user: User, **fields: datetime | None) -> ShareLink:
    return db_share_link_handler.add_link(
        ShareLink(rom_id=rom.id, user_id=user.id, hashed_token="0" * 64, **fields)
    )


def _last_used_at(rom: Rom, user: User) -> datetime | None:
    [link] = db_share_link_handler.get_live_links(rom.id, user.id)
    return link.last_used_at


def test_expired_links_are_purged_for_their_owner_only(
    rom: Rom, admin_user: User, viewer_user: User
):
    past = datetime.now(timezone.utc) - timedelta(days=1)
    mine, _ = create_share_link(rom.id, admin_user.id, None)
    theirs = _link(rom, viewer_user, expires_at=past)

    db_share_link_handler.delete_expired_links(admin_user.id)

    assert db_share_link_handler.delete_link(mine.id, rom.id, admin_user.id)
    assert db_share_link_handler.delete_link(theirs.id, rom.id, viewer_user.id)


@pytest.mark.parametrize("minutes_ago, bumped", [(1, False), (10, True)])
def test_last_use_is_debounced(
    rom: Rom, admin_user: User, minutes_ago: int, bumped: bool
):
    used = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    link = _link(rom, admin_user, last_used_at=used)

    db_share_link_handler.update_last_used(link.id)

    refreshed = _last_used_at(rom, admin_user)
    assert refreshed is not None
    assert (to_utc(refreshed) - used > timedelta(seconds=1)) is bumped


def test_a_recent_use_costs_no_write(
    rom: Rom, admin_user: User, executed_statements: list[str]
):
    link = _link(rom, admin_user, last_used_at=datetime.now(timezone.utc))
    executed_statements.clear()

    touch_share_link(link)

    assert executed_statements == []
