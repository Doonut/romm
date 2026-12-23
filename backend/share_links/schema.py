"""Creates the `share_links` table without a migration in RomM's chain.

RomM's migrations are numbered one after another. One of ours among them would need a new
number on every rebase, and a database that had already run it could no longer upgrade. So the
chain stays RomM's own, and `alembic/env.py` runs it inside `share_links_table`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final, cast

from sqlalchemy import Connection, NullPool, Table, create_engine, inspect, text

from models.share_link import ShareLink
from utils.database import get_db_url

# This fork's first version did put a migration in the chain, right after RomM's 0164.
RETIRED_REVISION: Final = "0165_share_links"
RETIRED_REVISION_PARENT: Final = "0164_player_count_unset"


def _leave_retired_revision(connection: Connection) -> None:
    if inspect(connection).has_table("alembic_version"):
        connection.execute(
            text(
                "UPDATE alembic_version SET version_num = :parent"
                " WHERE version_num = :retired"
            ),
            {"parent": RETIRED_REVISION_PARENT, "retired": RETIRED_REVISION},
        )


def _create_table(connection: Connection) -> None:
    # A database below RomM's first revisions has no rom to point a foreign key at.
    if inspect(connection).has_table("roms"):
        cast(Table, ShareLink.__table__).create(connection, checkfirst=True)


@contextmanager
def share_links_table() -> Iterator[None]:
    """Make sure the table exists once RomM's migrations, run inside this, are done."""
    engine = create_engine(get_db_url(), poolclass=NullPool)
    with engine.begin() as connection:
        _leave_retired_revision(connection)
    yield
    with engine.begin() as connection:
        _create_table(connection)
