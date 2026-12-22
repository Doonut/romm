from typing import Annotated

from fastapi import HTTPException
from fastapi import Path as PathVar
from fastapi import Request, status
from pydantic import Field

from config import SHARE_LINKS_ENABLED
from decorators.auth import protected_route
from endpoints.responses.base import BaseModel
from endpoints.responses.share_link import ShareLinkCreateSchema, ShareLinkSchema
from exceptions.endpoint_exceptions import ShareLinksDisabledException
from handler.audit_handler import AuditTarget, record
from handler.auth.constants import Scope
from handler.auth.dependencies import visible_rom_or_404
from handler.database import db_rom_handler, db_share_link_handler
from handler.share_links import create_share_link
from logger.formatter import BLUE
from logger.formatter import highlight as hl
from logger.logger import log
from models.audit_event import AuditAction
from models.share_link import MAX_SHARE_LINKS_PER_ROM, SHARE_LINK_MAX_EXPIRY_DAYS
from utils.auth import require_unbound_token
from utils.datetime import to_utc
from utils.router import APIRouter, RomIdPath

router = APIRouter()


class ShareLinkCreatePayload(BaseModel):
    expires_in_days: int | None = Field(
        default=None, ge=1, le=SHARE_LINK_MAX_EXPIRY_DAYS
    )
    """How many days the link works for. It never expires when this is null."""


@protected_route(
    router.post,
    "/{id}/share-links",
    [Scope.ROMS_READ, Scope.ROMS_USER_WRITE],
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "description": "The rom has no file to download, or the caller already has the maximum number of links to it."
        },
        status.HTTP_403_FORBIDDEN: {
            "description": "The caller uses a device-bound token."
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Share links are disabled on this server, or no rom the caller can see has this ID."
        },
    },
)
def add_share_link(
    request: Request,
    id: RomIdPath,
    payload: ShareLinkCreatePayload | None = None,
) -> ShareLinkCreateSchema:
    """Create a public link that downloads a rom without signing in. The response contains the link's token, which cannot be retrieved again."""
    if not SHARE_LINKS_ENABLED:
        raise ShareLinksDisabledException()

    require_unbound_token(request, "create share links")
    rom = visible_rom_or_404(request, db_rom_handler.get_rom(id), id)

    if not rom.has_file_on_disk or not rom.files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ROM {id} has no file to download",
        )

    user = request.user
    db_share_link_handler.delete_expired_links(user.id)
    if (
        db_share_link_handler.count_live_links(rom.id, user.id)
        >= MAX_SHARE_LINKS_PER_ROM
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum of {MAX_SHARE_LINKS_PER_ROM} share links per game reached",
        )

    link, token = create_share_link(
        rom.id, user.id, payload.expires_in_days if payload else None
    )
    log.info(
        f"User {hl(user.username, color=BLUE)} created share link {link.id} for {hl(rom.fs_name)}"
    )
    record(
        AuditAction.SHARE_LINK_CREATE,
        request,
        AuditTarget.of_rom(rom),
        {
            "share_link_id": link.id,
            "expires_at": (
                to_utc(link.expires_at).isoformat() if link.expires_at else None
            ),
        },
    )
    return ShareLinkCreateSchema.from_link(link, token)


@protected_route(
    router.get,
    "/{id}/share-links",
    [Scope.ROMS_READ, Scope.ROMS_USER_READ],
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Share links are disabled on this server, or no rom the caller can see has this ID."
        },
    },
)
def get_share_links(request: Request, id: RomIdPath) -> list[ShareLinkSchema]:
    """List the caller's own working share links to a rom, newest first. Expired and revoked links are left out."""
    if not SHARE_LINKS_ENABLED:
        raise ShareLinksDisabledException()

    visible_rom_or_404(request, db_rom_handler.get_rom_visibility(id), id)

    return [
        ShareLinkSchema.model_validate(link)
        for link in db_share_link_handler.get_live_links(id, request.user.id)
    ]


@protected_route(
    router.delete,
    "/{id}/share-links/{share_link_id}",
    [Scope.ROMS_READ, Scope.ROMS_USER_WRITE],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Share links are disabled on this server, no rom the caller can see has this ID, or the caller has no link to it with this link ID."
        },
    },
)
def revoke_share_link(
    request: Request,
    id: RomIdPath,
    share_link_id: Annotated[int, PathVar(description="The ID of the share link.")],
) -> None:
    """Revoke one of the caller's share links. Its URL stops working immediately."""
    if not SHARE_LINKS_ENABLED:
        raise ShareLinksDisabledException()

    rom = visible_rom_or_404(request, db_rom_handler.get_rom_visibility_label(id), id)

    if not db_share_link_handler.delete_link(share_link_id, rom.id, request.user.id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Share link not found",
        )

    log.info(
        f"User {hl(request.user.username, color=BLUE)} revoked share link {share_link_id} for {hl(rom.fs_name)}"
    )
    record(
        AuditAction.SHARE_LINK_REVOKE,
        request,
        AuditTarget.of_rom(rom),
        {"share_link_id": share_link_id},
    )
