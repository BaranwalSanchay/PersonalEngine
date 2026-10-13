"""Domain services with validation and transactional changes."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.db import utc_now
from app.models import Priority, Tag, Task, TaskStatus
from app.repositories import (
    ActivityRepository,
    ProjectRepository,
    TagRepository,
    TaskListRepository,
    TaskRepository,
)


class TaskService:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session = session
        self.tasks = TaskRepository(session, user_id)
        self.projects = ProjectRepository(session, user_id)
        self.tags = TagRepository(session, user_id)
        self.activity = ActivityRepository(session, user_id)

    def create(
        self,
        title: str,
        *,
        description: str = "",
        status: TaskStatus | str = TaskStatus.inbox,
        priority: Priority | str = Priority.medium,
        project_id: int | None = None,
        task_list_id: int | None = None,
        tag_ids: list[int] | None = None,
        tag_names: list[str] | None = None,
        context: str | None = None,
        parent_task_id: int | None = None,
        deadline: datetime | None = None,
        scheduled_start: datetime | None = None,
        scheduled_end: datetime | None = None,
        estimated_minutes: int | None = None,
        actual_minutes: int | None = None,
        pinned: bool = False,
        accent_color: str | None = None,
        commit: bool = True,
    ) -> Task:
        title = self._title(title)
        self._validate_schedule(scheduled_start, scheduled_end)
        self._validate_minutes(estimated_minutes, actual_minutes)
        self._validate_project(project_id)
        self._validate_task_list(task_list_id)
        self._validate_color(accent_color)
        if parent_task_id is not None and self.tasks.get(parent_task_id) is None:
            raise ValueError("Parent task does not belong to this user")
        tags = self._resolve_tags(tag_ids, tag_names)
        task = self.tasks.add(
            title,
            description=description,
            status=TaskStatus(status),
            manual_priority=Priority(priority),
            project_id=project_id,
            task_list_id=task_list_id,
            pinned=pinned,
            accent_color=accent_color,
            context=self._context(context),
            parent_task_id=parent_task_id,
            deadline=deadline,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            estimated_minutes=estimated_minutes,
            actual_minutes=actual_minutes,
        )
        if task.status == TaskStatus.completed:
            task.completed_at = utc_now()
        elif task.status == TaskStatus.cancelled:
            task.cancelled_at = utc_now()
        task.tags = tags
        self.activity.record("task_created", task.id)
        if commit:
            self.session.commit()
            self.session.refresh(task)
        else:
            self.session.flush()
        return task

    def update(self, task_id: int, *, commit: bool = True, **changes: object) -> Task:
        task = self._require(task_id)
        allowed = {
            "title",
            "description",
            "manual_priority",
            "status",
            "deadline",
            "scheduled_start",
            "scheduled_end",
            "project_id",
            "task_list_id",
            "pinned",
            "accent_color",
            "context",
            "estimated_minutes",
            "actual_minutes",
            "tag_ids",
            "tag_names",
            "parent_task_id",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Unsupported fields: {', '.join(sorted(unknown))}")
        if "title" in changes:
            changes["title"] = self._title(changes["title"])
        if "manual_priority" in changes:
            changes["manual_priority"] = Priority(changes["manual_priority"])
        if "status" in changes:
            changes["status"] = TaskStatus(changes["status"])
        if "context" in changes:
            changes["context"] = self._context(changes["context"])
        self._validate_schedule(
            changes.get("scheduled_start", task.scheduled_start),
            changes.get("scheduled_end", task.scheduled_end),
        )
        self._validate_minutes(
            changes.get("estimated_minutes", task.estimated_minutes),
            changes.get("actual_minutes", task.actual_minutes),
        )
        self._validate_project(changes.get("project_id", task.project_id))
        self._validate_task_list(changes.get("task_list_id", task.task_list_id))
        if "accent_color" in changes:
            self._validate_color(changes["accent_color"])
        parent_id = changes.get("parent_task_id", task.parent_task_id)
        if parent_id is not None:
            if parent_id == task.id or self.tasks.get(parent_id) is None:
                raise ValueError("Invalid parent task")
            ancestor = self.tasks.get(parent_id)
            while ancestor is not None and ancestor.parent_task_id is not None:
                if ancestor.parent_task_id == task.id:
                    raise ValueError("Subtask cycle is not allowed")
                ancestor = self.tasks.get(ancestor.parent_task_id)
        if "tag_names" in changes or "tag_ids" in changes:
            new_tags = self._resolve_tags(
                changes.pop("tag_ids", None), changes.pop("tag_names", None)
            )
            old_names = sorted(tag.name for tag in task.tags)
            new_names = sorted(tag.name for tag in new_tags)
            if old_names != new_names:
                task.tags = new_tags
                self.activity.record(
                    "task_tags_changed",
                    task.id,
                    f"{', '.join(old_names)} -> {', '.join(new_names)}",
                )
        status_changed = False
        for key, value in changes.items():
            old = getattr(task, key)
            if not self._same_value(old, value):
                setattr(task, key, value)
                self.activity.record(
                    f"task_{key}_changed", task.id, f"{old!s} -> {value!s}"
                )
                if key == "status":
                    status_changed = True
        if status_changed:
            task.completed_at = (
                utc_now() if task.status == TaskStatus.completed else None
            )
            task.cancelled_at = (
                utc_now() if task.status == TaskStatus.cancelled else None
            )
        if "deadline" in changes or "scheduled_start" in changes:
            from app.services.reminder_service import sync_task_relative_reminders

            sync_task_relative_reminders(self.session, task)
        if status_changed and task.status == TaskStatus.completed:
            from app.services.recurrence_service import generate_after_completion

            generate_after_completion(self.session, task)
        if commit:
            self.session.commit()
            self.session.refresh(task)
        else:
            self.session.flush()
        return task

    def complete(self, task_id: int) -> Task:
        return self.update(task_id, status=TaskStatus.completed)

    def reopen(self, task_id: int) -> Task:
        return self.update(task_id, status=TaskStatus.planned)

    def cancel(self, task_id: int) -> Task:
        return self.update(task_id, status=TaskStatus.cancelled)

    def _require(self, task_id: int) -> Task:
        task = self.tasks.get(task_id)
        if task is None:
            raise LookupError("Task not found")
        return task

    def _validate_project(self, project_id: object) -> None:
        if project_id is not None and self.projects.get(project_id) is None:
            raise ValueError("Project does not belong to this user")

    def _validate_task_list(self, task_list_id: object) -> None:
        if (
            task_list_id is not None
            and TaskListRepository(self.session, self.tasks.user_id).get(task_list_id)
            is None
        ):
            raise ValueError("List does not belong to this user")

    @staticmethod
    def _validate_color(value: object) -> None:
        if value is not None and (
            not isinstance(value, str)
            or len(value) != 7
            or value[0] != "#"
            or any(char not in "0123456789abcdefABCDEF" for char in value[1:])
        ):
            raise ValueError("Color must be a six-digit hex color")

    def _resolve_tags(
        self, tag_ids: list[int] | None, tag_names: list[str] | None
    ) -> list[Tag]:
        tags: dict[int, Tag] = {}
        for tag_id in tag_ids or []:
            tag = self.tags.get(tag_id)
            if tag is None:
                raise ValueError("Tag does not belong to this user")
            tags[tag.id] = tag
        for raw_name in tag_names or []:
            name = raw_name.strip().lower()
            if not name:
                continue
            if len(name) > 100:
                raise ValueError("Tag name is too long")
            tag = self.tags.get_by_name(name) or self.tags.add(name)
            tags[tag.id] = tag
        return list(tags.values())

    @staticmethod
    def _title(value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Task title is required")
        title = value.strip()
        if len(title) > 500:
            raise ValueError("Task title is too long")
        return title

    @staticmethod
    def _context(value: object) -> str | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str) or len(value) > 100:
            raise ValueError("Context must be 100 characters or fewer")
        return value.strip().lower() or None

    @staticmethod
    def _validate_minutes(estimate: object, actual: object) -> None:
        for name, value in (("Estimated", estimate), ("Actual", actual)):
            if value is not None and (not isinstance(value, int) or value < 0):
                raise ValueError(f"{name} minutes must be a nonnegative integer")

    @staticmethod
    def _validate_schedule(start: object, end: object) -> None:
        if end is not None and start is None:
            raise ValueError("Scheduled end requires scheduled start")
        if start is not None and end is not None:

            def comparable(value: datetime) -> datetime:
                return value.replace(tzinfo=UTC) if value.tzinfo is None else value

            if comparable(end) <= comparable(start):
                raise ValueError("Scheduled end must be after scheduled start")

    @staticmethod
    def _same_value(old: object, new: object) -> bool:
        if isinstance(old, datetime) and isinstance(new, datetime):
            old = old.replace(tzinfo=UTC) if old.tzinfo is None else old
            new = new.replace(tzinfo=UTC) if new.tzinfo is None else new
        return old == new
