"""Creating, listing and revoking share links, and downloading with their tokens."""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest
from fastapi import status
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx2 import Response
from pytest_mock import MockerFixture
from share_links import db
from share_links.endpoints import router
from share_links.links import MAX_EXPIRY_DAYS, MAX_LINKS_PER_ROM
from sqlalchemy import select, update
from tests.audit_events import recorded_events
from tests.auth_helpers import bearer, hide, user_headers
from tests.factories import make_device_token, make_physical_rom

import endpoints.roms
from handler.auth.constants import Scope
from handler.database import db_device_handler, db_rom_handler, db_user_handler
from handler.database.base_handler import sync_session
from models.audit_event import AuditActorKind
from models.device import Device
from models.permission import PermEntity
from models.platform import Platform
from models.rom import Rom, RomFile
from models.share_link import ShareLink
from models.user import User

CONTENT = b"0123456789"
UNKNOWN_TOKEN = "A" * 43


def _create(
    client: TestClient, rom: Rom, user: User, expires_in_days: int | None = None
) -> dict[str, Any]:
    response = client.post(
        "/api/share-links",
        headers=user_headers(user),
        json={"rom_id": rom.id, "expires_in_days": expires_in_days},
    )
    assert response.status_code == status.HTTP_201_CREATED, response.text
    body: dict[str, Any] = response.json()
    return body


def _open(
    client: TestClient,
    token: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
) -> Response:
    return client.request(
        method, f"/api/share/{token}", headers=headers, follow_redirects=False
    )


def _assert_closed(client: TestClient, token: str) -> None:
    """A dead link answers GET and HEAD exactly like a token that never existed."""
    unknown = _open(client, UNKNOWN_TOKEN)
    assert unknown.status_code == status.HTTP_404_NOT_FOUND

    response = _open(client, token)
    assert (response.status_code, response.text) == (unknown.status_code, unknown.text)
    assert "X-Accel-Redirect" not in response.headers
    assert _open(client, token, method="HEAD").status_code == status.HTTP_404_NOT_FOUND


def _stored_links() -> list[ShareLink]:
    with sync_session.begin() as session:
        return list(session.scalars(select(ShareLink)).all())


def _expire(link_id: int) -> None:
    with sync_session.begin() as session:
        session.execute(
            update(ShareLink)
            .where(ShareLink.id == link_id)
            .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        )


@pytest.fixture
def shared(client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User):
    """The create response of the admin's link to the single-file `rom`."""
    return _create(client, rom, admin_user)


@pytest.fixture
def file_on_disk(rom_file: RomFile, tmp_path: Path, mocker: MockerFixture) -> Path:
    """`rom_file` with real bytes, served by the app itself rather than nginx."""
    mocker.patch.object(endpoints.roms, "DEV_MODE", True)
    mocker.patch.object(endpoints.roms, "LIBRARY_BASE_PATH", str(tmp_path))
    db_rom_handler.update_rom_file(rom_file.id, {"file_size_bytes": len(CONTENT)})
    path = tmp_path / rom_file.full_path
    path.parent.mkdir(parents=True)
    path.write_bytes(CONTENT)
    return path


class TestCreate:
    def test_returns_a_token_that_works_at_once(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        body = _create(client, rom, admin_user)

        assert body["rom_id"] == rom.id
        assert body["expires_at"] is None
        assert body["last_used_at"] is None
        assert _open(client, body["token"]).status_code == status.HTTP_200_OK

    def test_a_viewer_can_share_a_rom_they_can_see(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        token = _create(client, rom, viewer_user)["token"]

        assert _open(client, token).status_code == status.HTTP_200_OK

    def test_only_a_hash_of_the_token_is_stored(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        tokens = {_create(client, rom, admin_user)["token"] for _ in range(3)}

        assert len(tokens) == 3
        # 32 random bytes, URL-safe.
        assert all(re.fullmatch(r"[\w-]{43}", token) for token in tokens)
        assert {link.hashed_token for link in _stored_links()} == {
            hashlib.sha256(token.encode()).hexdigest() for token in tokens
        }

    def test_the_url_is_absolute_when_the_base_url_is_shareable(
        self,
        client: TestClient,
        rom: Rom,
        rom_file: RomFile,
        admin_user: User,
        mocker: MockerFixture,
    ):
        mocker.patch("utils.urls.config.ROMM_BASE_URL", "https://romm.example.com/")
        body = _create(client, rom, admin_user)
        assert body["url"] == f"https://romm.example.com/api/share/{body['token']}"

        mocker.patch("utils.urls.config.ROMM_BASE_URL", "http://localhost")
        assert _create(client, rom, admin_user)["url"] is None

    def test_expiry_is_stored(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        body = _create(client, rom, admin_user, expires_in_days=7)

        lifetime = datetime.fromisoformat(body["expires_at"]) - datetime.now(
            timezone.utc
        )
        assert timedelta(days=6, hours=23) < lifetime <= timedelta(days=7)

    @pytest.mark.parametrize("days", [0, -1, MAX_EXPIRY_DAYS + 1])
    def test_rejects_an_expiry_out_of_range(
        self,
        client: TestClient,
        rom: Rom,
        rom_file: RomFile,
        admin_user: User,
        days: int,
    ):
        response = client.post(
            "/api/share-links",
            headers=user_headers(admin_user),
            json={"rom_id": rom.id, "expires_in_days": days},
        )

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert _stored_links() == []

    def test_a_rom_with_no_file_cannot_be_shared(
        self, client: TestClient, platform: Platform, admin_user: User
    ):
        physical = make_physical_rom(platform, admin_user)

        response = client.post(
            "/api/share-links",
            headers=user_headers(admin_user),
            json={"rom_id": physical.id},
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert _stored_links() == []

    def test_live_links_per_rom_are_capped(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        links = [_create(client, rom, admin_user) for _ in range(MAX_LINKS_PER_ROM)]

        response = client.post(
            "/api/share-links",
            headers=user_headers(admin_user),
            json={"rom_id": rom.id},
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

        # An expired link stops counting towards the limit, and its row is deleted.
        _expire(links[0]["id"])
        _create(client, rom, admin_user)
        assert links[0]["id"] not in {link.id for link in _stored_links()}


class TestCreateIsRefused:
    def _post(self, client: TestClient, rom: Rom, headers: dict[str, str]) -> Response:
        response = client.post(
            "/api/share-links", headers=headers, json={"rom_id": rom.id}
        )
        assert _stored_links() == []
        return response

    def test_without_signing_in(self, client: TestClient, rom: Rom, rom_file: RomFile):
        response = self._post(client, rom, {})
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    @pytest.mark.parametrize("missing", [Scope.ROMS_READ, Scope.ROMS_USER_WRITE])
    def test_without_a_required_scope(
        self,
        client: TestClient,
        rom: Rom,
        rom_file: RomFile,
        admin_user: User,
        missing: Scope,
    ):
        scopes = [scope for scope in admin_user.oauth_scopes if scope != missing]

        response = self._post(client, rom, user_headers(admin_user, scopes))
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_for_the_kiosk_guest(
        self, client: TestClient, rom: Rom, rom_file: RomFile, mocker: MockerFixture
    ):
        mocker.patch("handler.auth.hybrid_auth.KIOSK_MODE", True)
        mocker.patch("handler.auth.permissions.KIOSK_MODE", True)

        response = self._post(client, rom, {})
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_for_a_device_bound_token(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        device = db_device_handler.add_device(
            Device(id="handheld", user_id=admin_user.id)
        )
        _, raw_token = make_device_token(
            admin_user, device.id, scopes="roms.read roms.user.write"
        )

        response = self._post(client, rom, bearer(raw_token))
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_for_a_hidden_rom(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        hide(PermEntity.ROMS, rom.id, user_id=viewer_user.id)

        response = self._post(client, rom, user_headers(viewer_user))
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestDownload:
    def test_serves_a_single_file_rom_as_its_file(
        self, client: TestClient, rom_file: RomFile, shared: dict[str, Any]
    ):
        response = _open(client, shared["token"])

        assert response.status_code == status.HTTP_200_OK
        assert (
            unquote(response.headers["X-Accel-Redirect"])
            == f"/library/{rom_file.full_path}"
        )
        assert rom_file.file_name in response.headers["Content-Disposition"]
        assert response.headers["Content-Disposition"].startswith("attachment")
        assert response.headers["Cache-Control"] == "private, no-store"

    def test_serves_a_multi_file_rom_as_a_zip(
        self, client: TestClient, multi_file_rom: Rom, admin_user: User
    ):
        token = _create(client, multi_file_rom, admin_user)["token"]

        shared = _open(client, token)
        signed_in = client.get(
            f"/api/roms/{multi_file_rom.id}/content/{multi_file_rom.fs_name}",
            headers=user_headers(admin_user),
        )

        assert shared.status_code == status.HTTP_200_OK
        assert shared.headers["X-Archive-Files"] == "zip"
        assert shared.text == signed_in.text
        assert (
            shared.headers["Content-Disposition"]
            == signed_in.headers["Content-Disposition"]
        )
        assert f"{multi_file_rom.fs_name}.zip" in shared.headers["Content-Disposition"]

    def test_a_range_of_a_multi_file_rom_comes_from_the_cached_zip(
        self,
        client: TestClient,
        multi_file_rom: Rom,
        admin_user: User,
        mocker: MockerFixture,
    ):
        token = _create(client, multi_file_rom, admin_user)["token"]
        cached = Path("/library-zip-cache/game.zip")
        mocker.patch.object(
            endpoints.roms, "resolve_cached_zip", mocker.AsyncMock(return_value=cached)
        )

        response = _open(client, token, headers={"Range": "bytes=0-9"})

        assert response.status_code == status.HTTP_200_OK
        assert response.headers["X-Accel-Redirect"] == str(cached)
        assert (
            f"{multi_file_rom.fs_name}.zip" in response.headers["Content-Disposition"]
        )

    @pytest.mark.parametrize("name", ["rom", "multi_file_rom"])
    def test_head_names_the_same_download(
        self,
        client: TestClient,
        rom_file: RomFile,
        admin_user: User,
        name: str,
        request: pytest.FixtureRequest,
    ):
        token = _create(client, request.getfixturevalue(name), admin_user)["token"]

        head = _open(client, token, method="HEAD")

        assert head.status_code == status.HTTP_200_OK
        assert head.content == b""
        assert (
            head.headers["Content-Disposition"]
            == _open(client, token).headers["Content-Disposition"]
        )

    def test_the_bytes_length_and_ranges_reach_an_anonymous_visitor(
        self, client: TestClient, file_on_disk: Path, shared: dict[str, Any]
    ):
        token = shared["token"]

        full = _open(client, token)
        assert (full.status_code, full.content) == (status.HTTP_200_OK, CONTENT)

        head = _open(client, token, method="HEAD")
        assert (head.status_code, head.content) == (status.HTTP_200_OK, b"")
        assert head.headers["Content-Length"] == str(len(CONTENT))
        assert head.headers["Accept-Ranges"] == "bytes"

        partial = _open(client, token, headers={"Range": "bytes=2-5"})
        assert partial.status_code == status.HTTP_206_PARTIAL_CONTENT
        assert partial.content == CONTENT[2:6]
        assert partial.headers["Content-Range"] == f"bytes 2-5/{len(CONTENT)}"

    def test_a_download_is_marked_on_the_link(
        self, client: TestClient, rom: Rom, admin_user: User, shared: dict[str, Any]
    ):
        _open(client, shared["token"], method="HEAD")
        [link] = db.get_live_links(rom.id, admin_user.id)
        assert link.last_used_at is None

        _open(client, shared["token"])
        [link] = db.get_live_links(rom.id, admin_user.id)
        assert link.last_used_at is not None


class TestScopeIsolation:
    def test_a_token_opens_only_its_own_rom(
        self,
        client: TestClient,
        rom: Rom,
        rom_file: RomFile,
        second_rom: Rom,
        shared: dict[str, Any],
    ):
        db_rom_handler.add_rom_file(
            RomFile(
                rom_id=second_rom.id,
                file_name="other.zip",
                file_path=second_rom.fs_path,
                file_size_bytes=1,
            )
        )

        response = client.get(
            f"/api/share/{shared['token']}",
            params={
                "id": second_rom.id,
                "rom_id": second_rom.id,
                "file_ids": "1,2,3",
                "format": "iso",
            },
        )

        assert response.status_code == status.HTTP_200_OK
        assert (
            unquote(response.headers["X-Accel-Redirect"])
            == f"/library/{rom_file.full_path}"
        )

    @pytest.mark.parametrize(
        "path", ["/api/roms", "/api/roms/{id}", "/api/roms/{id}/content/x"]
    )
    def test_a_token_is_not_a_credential(
        self, client: TestClient, rom: Rom, shared: dict[str, Any], path: str
    ):
        response = client.get(path.format(id=rom.id), headers=bearer(shared["token"]))

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_the_stored_hash_opens_nothing(
        self, client: TestClient, shared: dict[str, Any]
    ):
        [link] = _stored_links()

        _assert_closed(client, link.hashed_token)


class TestLinksThatStopWorking:
    def test_when_expired(self, client: TestClient, shared: dict[str, Any]):
        _expire(shared["id"])

        _assert_closed(client, shared["token"])

    def test_when_the_rom_is_hidden_from_the_creator(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        token = _create(client, rom, viewer_user)["token"]
        hide(PermEntity.ROMS, rom.id, user_id=viewer_user.id)

        _assert_closed(client, token)

    def test_when_the_platform_is_hidden_from_the_creator(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        token = _create(client, rom, viewer_user)["token"]
        hide(PermEntity.PLATFORMS, rom.platform_id, user_id=viewer_user.id)

        _assert_closed(client, token)

    def test_when_the_creator_is_disabled(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        token = _create(client, rom, viewer_user)["token"]
        db_user_handler.update_user(viewer_user.id, {"enabled": False})

        _assert_closed(client, token)

    def test_when_the_creator_is_deleted(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        token = _create(client, rom, viewer_user)["token"]
        db_user_handler.delete_user(viewer_user.id)

        _assert_closed(client, token)
        assert _stored_links() == []

    def test_when_the_creator_can_no_longer_read_roms(
        self,
        client: TestClient,
        shared: dict[str, Any],
        mocker: MockerFixture,
    ):
        mocker.patch.object(
            User,
            "oauth_scopes",
            new_callable=mocker.PropertyMock,
            return_value=[Scope.ME_READ],
        )

        _assert_closed(client, shared["token"])

    def test_when_the_file_is_missing(
        self, client: TestClient, rom: Rom, shared: dict[str, Any]
    ):
        db_rom_handler.update_rom(rom.id, {"missing_from_fs": True})

        _assert_closed(client, shared["token"])

    def test_when_the_rom_is_deleted(
        self, client: TestClient, rom: Rom, shared: dict[str, Any]
    ):
        db_rom_handler.delete_rom(rom.id)

        _assert_closed(client, shared["token"])
        assert _stored_links() == []

    def test_for_a_signed_in_user_the_rom_is_hidden_from(
        self, client: TestClient, rom: Rom, shared: dict[str, Any], viewer_user: User
    ):
        hide(PermEntity.ROMS, rom.id, user_id=viewer_user.id)

        response = _open(client, shared["token"], headers=user_headers(viewer_user))
        unknown = _open(client, UNKNOWN_TOKEN, headers=user_headers(viewer_user))

        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.text == unknown.text
        assert _open(client, shared["token"]).status_code == status.HTTP_200_OK

    def test_a_kiosk_guest_opens_a_link_like_any_other_visitor(
        self,
        client: TestClient,
        rom: Rom,
        shared: dict[str, Any],
        viewer_user: User,
        mocker: MockerFixture,
    ):
        mocker.patch("handler.auth.hybrid_auth.KIOSK_MODE", True)
        mocker.patch("handler.auth.permissions.KIOSK_MODE", True)
        # The guest falls back to the viewers' group, which can't see this rom.
        hide(PermEntity.ROMS, rom.id, group_id=viewer_user.permission_group_id)
        assert client.get(f"/api/roms/{rom.id}").status_code == (
            status.HTTP_404_NOT_FOUND
        )

        assert _open(client, shared["token"]).status_code == status.HTTP_200_OK


class TestList:
    def test_shows_the_callers_live_links_to_this_rom_only(
        self,
        client: TestClient,
        multi_file_rom: Rom,
        rom: Rom,
        rom_file: RomFile,
        admin_user: User,
        viewer_user: User,
    ):
        first = _create(client, rom, admin_user)
        latest = _create(client, rom, admin_user, expires_in_days=1)
        expired = _create(client, rom, admin_user)
        _expire(expired["id"])
        _create(client, rom, viewer_user)
        _create(client, multi_file_rom, admin_user)

        response = client.get(
            "/api/share-links",
            params={"rom_id": rom.id},
            headers=user_headers(admin_user),
        )

        assert response.status_code == status.HTTP_200_OK
        assert [link["id"] for link in response.json()] == [latest["id"], first["id"]]
        assert all(
            link.keys() == {"id", "rom_id", "created_at", "expires_at", "last_used_at"}
            for link in response.json()
        )

    def test_requires_signing_in(self, client: TestClient, rom: Rom):
        response = client.get("/api/share-links", params={"rom_id": rom.id})

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_a_hidden_rom_answers_like_a_missing_one(
        self, client: TestClient, rom: Rom, viewer_user: User
    ):
        hide(PermEntity.ROMS, rom.id, user_id=viewer_user.id)

        hidden, missing = (
            client.get(
                "/api/share-links",
                params={"rom_id": rom_id},
                headers=user_headers(viewer_user),
            )
            for rom_id in (rom.id, 999_999)
        )

        assert hidden.status_code == missing.status_code == status.HTTP_404_NOT_FOUND
        assert hidden.text.replace(str(rom.id), "<id>") == missing.text.replace(
            "999999", "<id>"
        )


class TestRevoke:
    def _delete(self, client: TestClient, link_id: int, user: User) -> Response:
        return client.delete(f"/api/share-links/{link_id}", headers=user_headers(user))

    def test_closes_the_link_and_leaves_the_others_open(
        self,
        client: TestClient,
        rom: Rom,
        rom_file: RomFile,
        admin_user: User,
        shared: dict[str, Any],
    ):
        other = _create(client, rom, admin_user)

        response = self._delete(client, shared["id"], admin_user)

        assert response.status_code == status.HTTP_204_NO_CONTENT
        _assert_closed(client, shared["token"])
        assert _open(client, other["token"]).status_code == status.HTTP_200_OK

        again = self._delete(client, shared["id"], admin_user)
        assert again.status_code == status.HTTP_404_NOT_FOUND

    def test_another_users_link_answers_like_a_missing_one(
        self, client: TestClient, shared: dict[str, Any], viewer_user: User
    ):
        theirs = self._delete(client, shared["id"], viewer_user)
        missing = self._delete(client, 999_999, viewer_user)

        assert theirs.status_code == status.HTTP_404_NOT_FOUND
        assert theirs.text == missing.text
        assert _open(client, shared["token"]).status_code == status.HTTP_200_OK

    def test_works_once_the_rom_is_hidden_from_the_creator(
        self, client: TestClient, rom: Rom, rom_file: RomFile, viewer_user: User
    ):
        link = _create(client, rom, viewer_user)
        hide(PermEntity.ROMS, rom.id, user_id=viewer_user.id)

        response = self._delete(client, link["id"], viewer_user)

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert _stored_links() == []

    def test_requires_signing_in_and_the_write_scope(
        self, client: TestClient, admin_user: User, shared: dict[str, Any]
    ):
        url = f"/api/share-links/{shared['id']}"

        anonymous = client.delete(url)
        read_only = client.delete(
            url, headers=user_headers(admin_user, [Scope.ROMS_READ])
        )

        assert anonymous.status_code == status.HTTP_401_UNAUTHORIZED
        assert read_only.status_code == status.HTTP_403_FORBIDDEN
        assert _open(client, shared["token"]).status_code == status.HTTP_200_OK


class TestAudit:
    def test_a_links_life_is_recorded_without_its_token(
        self, client: TestClient, rom: Rom, admin_user: User, shared: dict[str, Any]
    ):
        _open(client, shared["token"], method="HEAD")
        _open(client, shared["token"])
        client.delete(
            f"/api/share-links/{shared['id']}", headers=user_headers(admin_user)
        )

        revoked, downloaded, created = recorded_events()

        assert [event.action for event in (created, downloaded, revoked)] == [
            "share_link.create",
            "rom.download",
            "share_link.revoke",
        ]
        assert created.actor_id == revoked.actor_id == admin_user.id
        assert created.data["share_link_id"] == shared["id"]
        assert revoked.data["share_link_id"] == shared["id"]
        assert downloaded.actor_kind == AuditActorKind.ANONYMOUS
        for event in (created, downloaded, revoked):
            assert event.target_id == str(rom.id)
            assert shared["token"] not in str(event.data)

    def test_a_signed_in_visitors_download_is_recorded_as_theirs(
        self, client: TestClient, shared: dict[str, Any], viewer_user: User
    ):
        _open(client, shared["token"], headers=user_headers(viewer_user))

        assert recorded_events()[0].actor_id == viewer_user.id

    def test_the_log_lists_links_as_security_events(
        self, client: TestClient, admin_user: User, shared: dict[str, Any]
    ):
        response = client.get(
            "/api/audit-events",
            params={"category": "security"},
            headers=user_headers(admin_user),
        )

        assert [event["action"] for event in response.json()["items"]] == [
            "share_link.create"
        ]

    def test_a_dead_link_records_nothing(
        self, client: TestClient, shared: dict[str, Any]
    ):
        _expire(shared["id"])
        _open(client, shared["token"])

        assert [event.action for event in recorded_events()] == ["share_link.create"]

    def test_the_expiry_is_recorded(
        self, client: TestClient, rom: Rom, rom_file: RomFile, admin_user: User
    ):
        body = _create(client, rom, admin_user, expires_in_days=1)

        [event] = recorded_events()
        assert datetime.fromisoformat(
            event.data["expires_at"]
        ) == datetime.fromisoformat(body["expires_at"])


def test_only_the_download_itself_is_public():
    public = {
        (method, route.path)
        for route in router.routes
        if isinstance(route, APIRoute)
        and not getattr(route.endpoint, "required_scopes", None)
        for method in route.methods or ()
    }

    assert public == {
        ("GET", "/share/{token}"),
        ("GET", "/share/{token}/"),
        ("HEAD", "/share/{token}"),
        ("HEAD", "/share/{token}/"),
    }
