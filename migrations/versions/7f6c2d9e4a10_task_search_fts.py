"""Add SQLite FTS5 index for tasks and related text.

Revision ID: 7f6c2d9e4a10
Revises: 22fc5f7b0e78
"""

from alembic import op

revision = "7f6c2d9e4a10"
down_revision = "22fc5f7b0e78"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        return
    op.execute(
        "CREATE VIRTUAL TABLE task_search USING "
        "fts5(title, description, tags, project, context, tokenize='unicode61')"
    )
    op.execute(
        """INSERT INTO task_search(rowid, title, description, tags, project, context)
        SELECT t.id, t.title, t.description,
          COALESCE((SELECT group_concat(g.name, ' ')
                    FROM task_tags tt JOIN tags g ON g.id = tt.tag_id
                    WHERE tt.task_id = t.id), ''),
          COALESCE(p.name, ''), COALESCE(t.context, '')
        FROM tasks t LEFT JOIN projects p ON p.id = t.project_id"""
    )
    op.execute(
        """CREATE TRIGGER task_search_insert AFTER INSERT ON tasks BEGIN
          INSERT INTO task_search(rowid, title, description, tags, project, context)
          VALUES (new.id, new.title, new.description, '',
            COALESCE((SELECT name FROM projects WHERE id = new.project_id), ''),
            COALESCE(new.context, ''));
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_update
        AFTER UPDATE OF title, description, context, project_id ON tasks BEGIN
          UPDATE task_search SET title = new.title, description = new.description,
            project = COALESCE(
              (SELECT name FROM projects WHERE id = new.project_id), ''),
            context = COALESCE(new.context, '') WHERE rowid = new.id;
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_delete AFTER DELETE ON tasks BEGIN
          DELETE FROM task_search WHERE rowid = old.id;
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_tag_add AFTER INSERT ON task_tags BEGIN
          UPDATE task_search SET tags = COALESCE(
            (SELECT group_concat(g.name, ' ') FROM task_tags tt
             JOIN tags g ON g.id = tt.tag_id WHERE tt.task_id = new.task_id), '')
          WHERE rowid = new.task_id;
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_tag_remove AFTER DELETE ON task_tags BEGIN
          UPDATE task_search SET tags = COALESCE(
            (SELECT group_concat(g.name, ' ') FROM task_tags tt
             JOIN tags g ON g.id = tt.tag_id WHERE tt.task_id = old.task_id), '')
          WHERE rowid = old.task_id;
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_tag_rename AFTER UPDATE OF name ON tags BEGIN
          UPDATE task_search SET tags = COALESCE(
            (SELECT group_concat(g.name, ' ') FROM task_tags tt
             JOIN tags g ON g.id = tt.tag_id WHERE tt.task_id = task_search.rowid), '')
          WHERE rowid IN (SELECT task_id FROM task_tags WHERE tag_id = new.id);
        END"""
    )
    op.execute(
        """CREATE TRIGGER task_search_project_rename
        AFTER UPDATE OF name ON projects BEGIN
          UPDATE task_search SET project = new.name
          WHERE rowid IN (SELECT id FROM tasks WHERE project_id = new.id);
        END"""
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "sqlite":
        return
    for trigger in (
        "task_search_project_rename",
        "task_search_tag_rename",
        "task_search_tag_remove",
        "task_search_tag_add",
        "task_search_delete",
        "task_search_update",
        "task_search_insert",
    ):
        op.execute(f"DROP TRIGGER {trigger}")
    op.execute("DROP TABLE task_search")
