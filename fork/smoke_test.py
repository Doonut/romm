"""Shares two games on a freshly started server, and downloads them the way a visitor does.

Runs inside the `smoke-tests` image, so that every request goes through its own nginx:

    docker exec <container> python3 /smoke/smoke_test.py

Leaves the games and RomM's end-to-end test users in place, for the browser tests.
"""

import base64
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from email.message import Message
from pathlib import Path
from typing import Any, NamedTuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SERVER = "http://127.0.0.1:8080"
LIBRARY = Path("/romm/library/roms")
SCRIPTS = Path(__file__).parent
PASSWORD = os.environ["E2E_PASSWORD"]

# Big enough that a wrong range or a cut-off download can't pass.
GAME = "Smoke Test.nes"
GAME_BYTES = os.urandom(300_000)
DISCS = {"Disc 1.bin": os.urandom(200_000), "Disc 2.bin": os.urandom(100_000)}
DISC_GAME = "Smoke Test Discs"


class Answer(NamedTuple):
    status: int
    headers: Message
    body: bytes


def call(
    path: str, method: str = "GET", *, payload: Any = None, **headers: str
) -> Answer:
    body = None if payload is None else json.dumps(payload).encode()
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(SERVER + path, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=60) as response:
            return Answer(response.status, response.headers, response.read())
    except HTTPError as error:
        return Answer(error.code, error.headers, error.read())


def signed_in(path: str, method: str = "GET", payload: Any = None) -> Answer:
    login = base64.b64encode(f"e2e_viewer:{PASSWORD}".encode()).decode()
    return call(path, method, payload=payload, Authorization=f"Basic {login}")


def check(what: str, passed: bool, detail: object = "") -> None:
    print(f"{'ok  ' if passed else 'FAIL'} {what}")
    if not passed:
        sys.exit(f"{what}: {detail}")


def wait_for_server() -> None:
    for _ in range(180):
        try:
            if call("/api/heartbeat").status == 200:
                return
        except (URLError, ConnectionError):
            pass
        time.sleep(1)
    sys.exit("the server did not start within 3 minutes")


def seed() -> None:
    discs = LIBRARY / "psx" / DISC_GAME
    for folder in (LIBRARY / "nes", discs):
        folder.mkdir(parents=True, exist_ok=True)
    (LIBRARY / "nes" / GAME).write_bytes(GAME_BYTES)
    for name, content in DISCS.items():
        (discs / name).write_bytes(content)

    for script in ("seed_e2e_library.py", "seed_e2e_users.py"):
        subprocess.run([sys.executable, SCRIPTS / script], check=True)


def share(rom_id: int) -> tuple[int, str]:
    created = signed_in("/api/share-links", "POST", {"rom_id": rom_id})
    check("a viewer can create a link", created.status == 201, created)
    link = json.loads(created.body)
    return link["id"], f"/api/share/{link['token']}"


def main() -> None:
    wait_for_server()
    seed()

    roms = json.loads(signed_in("/api/roms?limit=50").body)["items"]
    ids = {rom["fs_name"]: rom["id"] for rom in roms}
    check("both games were scanned", {GAME, DISC_GAME} <= ids.keys(), ids)

    link_id, url = share(ids[GAME])
    full = call(url)
    check("a visitor gets the whole game", full.body == GAME_BYTES, full.status)
    check(
        "under its own name",
        GAME.replace(" ", "%20") in (full.headers["Content-Disposition"] or ""),
        full.headers,
    )
    check(
        "and no cache keeps a copy",
        full.headers["Cache-Control"] == "private, no-store",
        full.headers,
    )
    head = call(url, "HEAD")
    check(
        "HEAD gives the size",
        head.headers["Content-Length"] == str(len(GAME_BYTES)),
        head,
    )
    part = call(url, Range="bytes=1000-1999")
    check(
        "a download can resume",
        (part.status, part.body) == (206, GAME_BYTES[1000:2000]),
        part.status,
    )

    _, discs_url = share(ids[DISC_GAME])
    archive = zipfile.ZipFile(io.BytesIO(call(discs_url).body))
    contents = {Path(name).name: archive.read(name) for name in archive.namelist()}
    check(
        "a game with several files comes as one zip",
        DISCS.items() <= contents.items(),
        list(contents),
    )

    revoked = signed_in(f"/api/share-links/{link_id}", "DELETE")
    check("a link can be revoked", revoked.status == 204, revoked)
    gone, unknown = call(url), call("/api/share/" + "A" * 43)
    check(
        "and then looks like one that never existed",
        (gone.status, gone.body) == (unknown.status, unknown.body) == (404, gone.body),
        (gone, unknown),
    )


if __name__ == "__main__":
    main()
