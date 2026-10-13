"""Add task lists, curated tag colors, and project events.

Revision ID: 4a2b8d6e913f
Revises: c2d8e75f019a
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4a2b8d6e913f"
down_revision: str | Sequence[str] | None = "c2d8e75f019a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "task_lists",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column(
            "accent_color", sa.String(20), nullable=False, server_default="#455bd1"
        ),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "name", name="uq_task_lists_user_id"),
    )
    op.create_index("ix_task_lists_user_id", "task_lists", ["user_id"])
    op.add_column("tasks", sa.Column("task_list_id", sa.Integer(), nullable=True))
    op.add_column(
        "tasks",
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("tasks", sa.Column("accent_color", sa.String(20), nullable=True))
    op.create_index("ix_tasks_task_list_id", "tasks", ["task_list_id"])
    op.add_column("tags", sa.Column("accent_color", sa.String(20), nullable=True))
    op.add_column("events", sa.Column("project_id", sa.Integer(), nullable=True))
    op.create_index("ix_events_project_id", "events", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_events_project_id", table_name="events")
    op.drop_column("events", "project_id")
    op.drop_column("tags", "accent_color")
    op.drop_index("ix_tasks_task_list_id", table_name="tasks")
    op.drop_column("tasks", "accent_color")
    op.drop_column("tasks", "pinned")
    op.drop_column("tasks", "task_list_id")
    op.drop_index("ix_task_lists_user_id", table_name="task_lists")
    op.drop_table("task_lists")
