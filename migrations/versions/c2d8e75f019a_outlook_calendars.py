"""Track Outlook calendar selection and sync state.

Revision ID: c2d8e75f019a
Revises: bf3a1d42c851
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d8e75f019a"
down_revision: str | Sequence[str] | None = "bf3a1d42c851"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("events") as batch:
        batch.add_column(sa.Column("external_calendar_id", sa.String(255)))
    op.create_table(
        "outlook_calendars",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("integration_accounts.id"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("selected", sa.Boolean(), nullable=False),
        sa.Column("delta_link", sa.Text()),
        sa.Column("window_start", sa.DateTime(timezone=True)),
        sa.Column("window_end", sa.DateTime(timezone=True)),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "account_id", "external_id", name="uq_outlook_calendars_account_id"
        ),
    )
    op.create_index(
        "ix_outlook_calendars_account_id", "outlook_calendars", ["account_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_outlook_calendars_account_id", table_name="outlook_calendars")
    op.drop_table("outlook_calendars")
    with op.batch_alter_table("events") as batch:
        batch.drop_column("external_calendar_id")
