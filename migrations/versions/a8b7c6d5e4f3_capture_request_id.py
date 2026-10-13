"""Add idempotency key for offline capture replay.

Revision ID: a8b7c6d5e4f3
Revises: 678252600645
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a8b7c6d5e4f3"
down_revision: str | Sequence[str] | None = "678252600645"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("capture_records") as batch:
        batch.add_column(sa.Column("client_request_id", sa.String(length=36)))
        batch.add_column(sa.Column("request_fingerprint", sa.String(length=64)))
        batch.create_unique_constraint(
            "uq_capture_records_user_id_client_request_id",
            ["user_id", "client_request_id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("capture_records") as batch:
        batch.drop_constraint(
            "uq_capture_records_user_id_client_request_id", type_="unique"
        )
        batch.drop_column("client_request_id")
        batch.drop_column("request_fingerprint")
