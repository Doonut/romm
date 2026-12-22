"""The public side of share links: whoever holds a link's token downloads its rom."""

from typing import Annotated, Any, Final

from fastapi import HTTPException
from fastapi import Path as PathVar
from fastapi import Request, Response, status

from endpoints.roms import head_rom_files, serve_rom_files
from handler.audit_handler import AuditTarget, record_download
from handler.auth.dependencies import assert_rom_visible
from handler.share_links import SharedRom, resolve_share_link, touch_share_link
from logger.formatter import highlight as hl
from logger.logger import log
from models.rom import RomFile
from utils.router import APIRouter

router = APIRouter(prefix="/share", tags=["share"])

NOT_FOUND_DETAIL: Final = "Share link not found"

SHARE_RESPONSES: Final[dict[int | str, dict[str, Any]]] = {
    status.HTTP_404_NOT_FOUND: {
        "description": "The link is unknown, expired or revoked, its rom can no longer be downloaded, or share links are disabled on this server."
    },
}

ShareTokenPath = Annotated[str, PathVar(description="The share link's token.")]


def _shared_rom_or_404(request: Request, token: str) -> SharedRom:
    """Return what a token opens, or the same 404 for every token that opens nothing."""
    shared = resolve_share_link(token)
    if shared is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL
        )
    # A link replaces signing in, but never shows a signed-in user a rom hidden from them.
    if request.user.is_authenticated and not request.user.is_kiosk_guest:
        assert_rom_visible(request, shared.rom, not_found_detail=NOT_FOUND_DETAIL)
    return shared


def _sorted_files(shared: SharedRom) -> list[RomFile]:
    return sorted(shared.rom.files, key=lambda f: f.file_name)


def _uncached(response: Response) -> Response:
    # A shared cache could keep serving its copy after the link is revoked.
    response.headers["Cache-Control"] = "private, no-store"
    return response


@router.head("/{token}", responses=SHARE_RESPONSES)
async def head_shared_rom(request: Request, token: ShareTokenPath) -> Response:
    """Retrieve head information for a share link's download."""
    shared = _shared_rom_or_404(request, token)
    return _uncached(
        await head_rom_files(shared.rom, _sorted_files(shared), shared.rom.fs_name)
    )


@router.get("/{token}", responses=SHARE_RESPONSES)
async def download_shared_rom(request: Request, token: ShareTokenPath) -> Response:
    """Download the rom a share link points to, without signing in.

    A rom with one file is served as that file, and one with several as a zip.
    """
    shared = _shared_rom_or_404(request, token)
    link, rom = shared
    files = _sorted_files(shared)
    response = await serve_rom_files(request, rom, files, rom.fs_name)

    log.info(f"Share link {link.id} is downloading {hl(rom.fs_name)}")
    touch_share_link(link)
    record_download(
        request,
        AuditTarget.of_rom(rom),
        f"share:{link.id}",
        {
            "file_name": (
                files[0].file_name if len(files) == 1 else f"{rom.fs_name}.zip"
            ),
            "share_link_id": link.id,
            "size_bytes": sum(f.file_size_bytes for f in files),
        },
    )
    return _uncached(response)
