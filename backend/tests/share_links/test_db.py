from datetime import datetime, timedelta, timezone

import pytest
from share_links import db
from share_links.links import create_share_link

from models.rom import Rom
from models.share_link import ShareLink
from models.user import User
from utils.datetime import to_utc


def _link(rom: Rom, user: User, **fields: datetime | None) -> ShareLink:
    return db.add_link(
        ShareLink(rom_id=rom.id, user_id=user.id, hashed_token="0" * 64, **fields)
    )


def test_expired_links_are_purged_for_their_owner_only(
    rom: Rom, admin_user: User, viewer_user: User
):
    past = datetime.now(timezone.utc) - timedelta(days=1)
    mine, _ = create_share_link(rom.id, admin_user.id, None)
    theirs = _link(rom, viewer_user, expires_at=past)

    db.delete_expired_links(admin_user.id)

    assert db.delete_link(mine.id, admin_user.id)
    assert db.delete_link(theirs.id, viewer_user.id)


@pytest.mark.parametrize("minutes_ago, bumped", [(1, False), (10, True)])
def test_last_use_is_debounced(
    rom: Rom, admin_user: User, minutes_ago: int, bumped: bool
):
    used = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    link = _link(rom, admin_user, last_used_at=used)

    db.update_last_used(link.id)

    [refreshed] = db.get_live_links(rom.id, admin_user.id)
    assert refreshed.last_used_at is not None
    assert (to_utc(refreshed.last_used_at) - used > timedelta(seconds=1)) is bumped
