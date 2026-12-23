from pydantic import ConfigDict

from endpoints.responses.base import BaseModel, UTCDatetime
from models.share_link import ShareLink
from utils.urls import get_public_base_url


class ShareLinkSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rom_id: int
    created_at: UTCDatetime
    expires_at: UTCDatetime | None
    """When the link stops working, or null when it never expires."""
    last_used_at: UTCDatetime | None
    """When the link was last used to download the rom, updated at most every 5 minutes."""


class ShareLinkCreateSchema(ShareLinkSchema):
    token: str
    """The link's secret, which is only returned here. Anyone can download the rom from `/api/share/{token}`."""
    url: str | None = None
    """The full public URL, or null when `ROMM_BASE_URL` is not an address other people can reach."""

    @classmethod
    def from_link(cls, link: ShareLink, token: str) -> "ShareLinkCreateSchema":
        base_url = get_public_base_url()
        return cls(
            **ShareLinkSchema.model_validate(link).model_dump(),
            token=token,
            url=f"{base_url}/api/share/{token}" if base_url else None,
        )
