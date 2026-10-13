"""Track Google events created for local reminders.

Revision ID: d9a4e1b2c3f0
Revises: 4a2b8d6e913f
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d9a4e1b2c3f0"
down_revision: str | Sequence[str] | None = "4a2b8d6e913f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_reminder_exports",
        sa.Column(
            "reminder_id", sa.Integer(), sa.ForeignKey("reminders.id"), primary_key=True
        ),
        sa.Column(
            "account_id",
            sa.Integer(),
            sa.ForeignKey("integration_accounts.id"),
            nullable=False,
        ),
        sa.Column("calendar_id", sa.String(255), nullable=False),
        sa.Column("event_id", sa.String(255), nullable=False),
        sa.Column("payload_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("google_reminder_exports")
