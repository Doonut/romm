"""Creates public download links, and looks up what a link's token still opens."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from config import SHARE_LINKS_ENABLED
from handler.auth.constants import Scope
from handler.auth.permissions import resolve_permissions
from handler.database import db_rom_handler, db_share_link_handler, db_user_handler
from handler.database.share_links_handler import LAST_USED_DEBOUNCE
from models.rom import Rom
from models.share_link import ShareLink
from utils.datetime import older_than


class SharedRom(NamedTuple):
    link: ShareLink
    rom: Rom


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_share_link(
    rom_id: int, user_id: int, expires_in_days: int | None
) -> tuple[ShareLink, str]:
    """Create a link to a rom, and return it with its token, which is never stored."""
    token = secrets.token_urlsafe(32)
    link = db_share_link_handler.add_link(
        ShareLink(
            rom_id=rom_id,
            user_id=user_id,
            hashed_token=_hash_token(token),
            expires_at=(
                datetime.now(timezone.utc) + timedelta(days=expires_in_days)
                if expires_in_days is not None
                else None
            ),
        )
    )
    return link, token


def resolve_share_link(token: str) -> SharedRom | None:
    """Return a token's live link and rom, or None if its creator can't download the rom."""
    if not SHARE_LINKS_ENABLED:
        return None

    link = db_share_link_handler.get_live_link_by_hash(_hash_token(token))
    if link is None:
        return None

    creator = db_user_handler.get_user(link.user_id)
    if (
        creator is None
        or not creator.enabled
        or Scope.ROMS_READ not in creator.oauth_scopes
    ):
        return None

    rom = db_rom_handler.get_rom(link.rom_id)
    if (
        rom is None
        or not rom.has_file_on_disk
        or not rom.files
        or not resolve_permissions(creator).can_see_rom(rom)
    ):
        return None

    return SharedRom(link, rom)


def touch_share_link(link: ShareLink) -> None:
    """Record that a link was used, at most once per debounce window."""
    if older_than(link.last_used_at, LAST_USED_DEBOUNCE):
        db_share_link_handler.update_last_used(link.id)
