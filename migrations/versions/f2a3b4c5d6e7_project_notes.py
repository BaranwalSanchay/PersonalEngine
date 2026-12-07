"""Add project context notes."""

import sqlalchemy as sa
from alembic import op

revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "projects", sa.Column("notes", sa.Text(), nullable=False, server_default="")
    )


def downgrade():
    op.drop_column("projects", "notes")
