"""Add dated ThoughtBox pages."""

from alembic import op
import sqlalchemy as sa

revision = "e1f2a3b4c5d6"
down_revision = "d9a4e1b2c3f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "thought_pages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "entry_date"),
    )
    op.create_index("ix_thought_pages_user_id", "thought_pages", ["user_id"])
    op.create_index("ix_thought_pages_entry_date", "thought_pages", ["entry_date"])


def downgrade():
    op.drop_index("ix_thought_pages_entry_date", table_name="thought_pages")
    op.drop_index("ix_thought_pages_user_id", table_name="thought_pages")
    op.drop_table("thought_pages")
