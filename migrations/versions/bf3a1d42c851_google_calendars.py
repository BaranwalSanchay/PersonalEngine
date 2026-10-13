"""Track Google calendar selections and incremental cursors.

Revision ID: bf3a1d42c851
Revises: a8b7c6d5e4f3
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "bf3a1d42c851"
down_revision: str | Sequence[str] | None = "a8b7c6d5e4f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_calendars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("integration_accounts.id"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("sync_token", sa.Text()),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "account_id", "external_id", name="uq_google_calendars_account_id"
        ),
    )
    op.create_index(
        "ix_google_calendars_account_id", "google_calendars", ["account_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_google_calendars_account_id", table_name="google_calendars")
    op.drop_table("google_calendars")
