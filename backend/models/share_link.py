from __future__ import annotations

from datetime import datetime
from typing import Final

from sqlalchemy import TIMESTAMP, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import BaseModel

# The most unexpired links one user can have to one rom.
MAX_SHARE_LINKS_PER_ROM: Final = 25
SHARE_LINK_MAX_EXPIRY_DAYS: Final = 365


class ShareLink(BaseModel):
    """A public download link to one rom, valid while its creator can download the rom."""

    __tablename__ = "share_links"
    __table_args__ = (
        # Leads with `rom_id`, so it also backs that foreign key.
        Index("ix_share_links_rom_user", "rom_id", "user_id"),
        {"extend_existing": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    rom_id: Mapped[int] = mapped_column(ForeignKey("roms.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    hashed_token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True))
