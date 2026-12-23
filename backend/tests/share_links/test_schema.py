"""The table is kept up from outside RomM's migrations, around each run of them."""

from collections.abc import Iterator

import pytest
from share_links import db
from share_links.links import create_share_link
from share_links.schema import (
    RETIRED_REVISION,
    RETIRED_REVISION_PARENT,
    share_links_table,
)
from sqlalchemy import inspect, text

from handler.database.base_handler import sync_engine
from models.rom import Rom
from models.share_link import ShareLink
from models.user import User


def _revision() -> str:
    with sync_engine.connect() as connection:
        return str(connection.scalar(text("SELECT version_num FROM alembic_version")))


def _set_revision(revision: str) -> None:
    with sync_engine.begin() as connection:
        connection.execute(
            text("UPDATE alembic_version SET version_num = :revision"),
            {"revision": revision},
        )


@pytest.fixture
def original_revision() -> Iterator[str]:
    revision = _revision()
    yield revision
    _set_revision(revision)


def test_running_it_again_changes_nothing(rom: Rom, admin_user: User):
    link, _ = create_share_link(rom.id, admin_user.id, None)
    revision = _revision()

    with share_links_table():
        assert _revision() == revision

    assert [kept.id for kept in db.get_live_links(rom.id, admin_user.id)] == [link.id]


def test_a_missing_table_is_created_like_its_model():
    table = ShareLink.__table__
    with sync_engine.begin() as connection:
        connection.execute(text("DROP TABLE share_links"))

    with share_links_table():
        assert not inspect(sync_engine).has_table("share_links")

    created = inspect(sync_engine)
    assert {column["name"] for column in created.get_columns("share_links")} == {
        column.name for column in table.columns
    }
    assert {
        (index["name"], tuple(index["column_names"]), bool(index["unique"]))
        for index in created.get_indexes("share_links")
    } == {
        (index.name, tuple(column.name for column in index.columns), index.unique)
        for index in ShareLink.metadata.tables["share_links"].indexes
    }
    assert {
        (key["referred_table"], key["options"].get("ondelete"))
        for key in created.get_foreign_keys("share_links")
    } == {("roms", "CASCADE"), ("users", "CASCADE")}


def test_a_database_at_the_retired_migration_rejoins_romms_chain(
    rom: Rom, admin_user: User, original_revision: str
):
    link, _ = create_share_link(rom.id, admin_user.id, None)
    _set_revision(RETIRED_REVISION)

    with share_links_table():
        assert _revision() == RETIRED_REVISION_PARENT

    assert [kept.id for kept in db.get_live_links(rom.id, admin_user.id)] == [link.id]
