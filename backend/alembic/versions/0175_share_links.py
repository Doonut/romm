"""Add share_links table for public rom download links

Revision ID: 0175_share_links
Revises: 0174_save_appdata_hash
Create Date: 2026-12-21 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0175_share_links"
down_revision = "0174_save_appdata_hash"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "share_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("rom_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("hashed_token", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["rom_id"], ["roms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_share_links_rom_user",
        "share_links",
        ["rom_id", "user_id"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_share_links_user_id",
        "share_links",
        ["user_id"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_share_links_hashed_token",
        "share_links",
        ["hashed_token"],
        unique=True,
        if_not_exists=True,
    )


def downgrade() -> None:
    # The indexes back the foreign keys, so they are dropped with the table.
    op.drop_table("share_links", if_exists=True)
