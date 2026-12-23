"""Managing share links while signed in, and downloading with one without signing in."""

from typing import Annotated, Any, Final

from fastapi import HTTPException
from fastapi import Path as PathVar
from fastapi import Request, Response, status
from pydantic import Field
from share_links import db
from share_links.links import (
    MAX_EXPIRY_DAYS,
    MAX_LINKS_PER_ROM,
    SharedRom,
    create_share_link,
    resolve_share_link,
)
from share_links.responses import ShareLinkCreateSchema, ShareLinkSchema
from starlette.authentication import AuthCredentials, UnauthenticatedUser

from decorators.auth import protected_route
from endpoints.responses.base import BaseModel
from endpoints.roms import get_rom_content, head_rom_content
from handler.audit_handler import AuditTarget, record
from handler.auth.constants import Scope
from handler.auth.dependencies import assert_rom_visible, visible_rom_or_404
from handler.database import db_rom_handler
from logger.formatter import BLUE
from logger.formatter import highlight as hl
from logger.logger import log
from models.audit_event import AuditAction
from utils.auth import require_unbound_token
from utils.datetime import to_utc
from utils.router import APIRouter, RomIdQuery

router = APIRouter(tags=["share-links"])

NOT_FOUND_DETAIL: Final = "Share link not found"

DOWNLOAD_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_404_NOT_FOUND: {
        "description": "The link is unknown, expired or revoked, or its rom can no longer be downloaded."
    },
}

ShareTokenPath = Annotated[str, PathVar(description="The share link's token.")]


class ShareLinkCreatePayload(BaseModel):
    rom_id: int = Field(ge=1)
    """The ID of the rom to share."""
    expires_in_days: int | None = Field(default=None, ge=1, le=MAX_EXPIRY_DAYS)
    """How many days the link works for. It never expires when this is null."""


@protected_route(
    router.post,
    "/share-links",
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
            "description": "No rom the caller can see has this ID."
        },
    },
)
def add_share_link(
    request: Request, payload: ShareLinkCreatePayload
) -> ShareLinkCreateSchema:
    """Create a public link that downloads a rom without signing in. The response contains the link's token, which cannot be retrieved again."""
    require_unbound_token(request, "create share links")
    rom = visible_rom_or_404(
        request, db_rom_handler.get_rom(payload.rom_id), payload.rom_id
    )

    if not rom.has_file_on_disk or not rom.files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ROM {rom.id} has no file to download",
        )

    user = request.user
    db.delete_expired_links(user.id)
    if db.count_live_links(rom.id, user.id) >= MAX_LINKS_PER_ROM:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum of {MAX_LINKS_PER_ROM} share links per game reached",
        )

    link, token = create_share_link(rom.id, user.id, payload.expires_in_days)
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
    "/share-links",
    [Scope.ROMS_READ, Scope.ROMS_USER_READ],
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "No rom the caller can see has this ID."
        },
    },
)
def get_share_links(request: Request, rom_id: RomIdQuery) -> list[ShareLinkSchema]:
    """List the caller's own working share links to a rom, newest first. Expired and revoked links are left out."""
    visible_rom_or_404(request, db_rom_handler.get_rom_visibility(rom_id), rom_id)

    return [
        ShareLinkSchema.model_validate(link)
        for link in db.get_live_links(rom_id, request.user.id)
    ]


@protected_route(
    router.delete,
    "/share-links/{id}",
    [Scope.ROMS_USER_WRITE],
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "The caller has no such link."},
    },
)
def revoke_share_link(
    request: Request,
    id: Annotated[int, PathVar(description="The ID of the share link.", ge=1)],
) -> None:
    """Revoke one of the caller's share links. Its URL stops working immediately."""
    link = db.delete_link(id, request.user.id)
    if link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL
        )

    log.info(
        f"User {hl(request.user.username, color=BLUE)} revoked share link {link.id}"
    )
    rom = db_rom_handler.get_rom_visibility_label(link.rom_id)
    record(
        AuditAction.SHARE_LINK_REVOKE,
        request,
        AuditTarget.of_rom(rom) if rom else None,
        {"share_link_id": link.id},
    )


def _is_signed_in(request: Request) -> bool:
    return request.user.is_authenticated and not request.user.is_kiosk_guest


def _shared_rom_or_404(request: Request, token: str) -> SharedRom:
    """Return what a token opens, or the same 404 for every token that opens nothing."""
    shared = resolve_share_link(token)
    if shared is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL
        )
    # A link replaces signing in, but never shows a signed-in user a rom hidden from them.
    if _is_signed_in(request):
        assert_rom_visible(request, shared.rom, not_found_detail=NOT_FOUND_DETAIL)
    return shared


def _allowed_to_download(request: Request) -> Request:
    """Return the request with the one scope RomM's own download routes ask for.

    Call this only once the link is checked: those routes don't limit which roms a visitor
    who isn't signed in can download.
    """
    scope = {**request.scope, "auth": AuthCredentials([Scope.ROMS_READ])}
    if not _is_signed_in(request):
        scope["user"] = UnauthenticatedUser()
    return Request(scope, request.receive)


def _uncached(response: Response) -> Response:
    # A shared cache could keep serving its copy after the link is revoked.
    response.headers["Cache-Control"] = "private, no-store"
    return response


@router.head("/share/{token}", responses=DOWNLOAD_RESPONSES)
async def head_shared_rom(request: Request, token: ShareTokenPath) -> Response:
    """Retrieve head information for a share link's download."""
    _, rom = _shared_rom_or_404(request, token)
    request = _allowed_to_download(request)
    # route-errors: raises 404, as its other errors need a `format` and we pass none.
    return _uncached(await head_rom_content(request, rom.id, rom.fs_name))


@router.get("/share/{token}", responses=DOWNLOAD_RESPONSES)
async def download_shared_rom(request: Request, token: ShareTokenPath) -> Response:
    """Download the rom a share link points to, without signing in.

    A rom with one file is served as that file, and one with several as a zip.
    """
    link, rom = _shared_rom_or_404(request, token)
    request = _allowed_to_download(request)
    # route-errors: raises 404, as its other errors need a `format` and we pass none.
    response = await get_rom_content(request, rom.id, rom.fs_name)
    log.info(f"Share link {link.id} is downloading {hl(rom.fs_name)}")
    db.update_last_used(link.id)
    return _uncached(response)
