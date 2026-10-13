"""Project changes and dashboard calculations."""

import re
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Project, TaskStatus
from app.repositories import ProjectRepository

PROJECT_STATUSES = ("active", "paused", "completed")
COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class ProjectService:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session = session
        self.user_id = user_id
        self.projects = ProjectRepository(session, user_id)

    def create(self, **fields: object) -> Project:
        fields = self._validate(fields)
        project = self.projects.add(**fields)
        self.session.commit()
        return project

    def update(self, project_id: int, **fields: object) -> Project:
        project = self.require(project_id)
        fields = self._validate(fields, project_id=project_id)
        for key, value in fields.items():
            setattr(project, key, value)
        self.session.commit()
        return project

    def archive(self, project_id: int, archived: bool = True) -> Project:
        project = self.require(project_id)
        project.archived = archived
        self.session.commit()
        return project

    def delete(self, project_id: int) -> None:
        project = self.require(project_id)
        if project.tasks or project.events:
            raise ValueError("Archive projects that contain tasks or events")
        self.session.delete(project)
        self.session.commit()

    def require(self, project_id: int) -> Project:
        project = self.projects.get(project_id)
        if project is None:
            raise LookupError("Project not found")
        return project

    def summary(self, project: Project, now: datetime | None = None) -> dict:
        now = now or datetime.now(UTC)
        tasks = [task for task in project.tasks if task.status != TaskStatus.cancelled]
        active = [task for task in tasks if task.status != TaskStatus.completed]
        completed = len(tasks) - len(active)
        next_task = min(
            active,
            key=lambda task: (
                utc(task.deadline)
                if task.deadline
                else datetime.max.replace(tzinfo=UTC),
                utc(task.scheduled_start)
                if task.scheduled_start
                else datetime.max.replace(tzinfo=UTC),
                task.id,
            ),
            default=None,
        )
        return {
            "total": len(tasks),
            "completed": completed,
            "percent": round(completed / len(tasks) * 100) if tasks else 0,
            "overdue": sum(
                bool(task.deadline and utc(task.deadline) < now) for task in active
            ),
            "next_task": next_task,
            "upcoming": sum(
                bool(task.deadline and utc(task.deadline) >= now) for task in active
            ),
        }

    def _validate(self, fields: dict, project_id: int | None = None) -> dict:
        allowed = {
            "name",
            "description",
            "status",
            "accent_color",
            "start_date",
            "target_date",
        }
        if set(fields) - allowed:
            raise ValueError("Unsupported project field")
        name = fields.get("name")
        if name is not None:
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Project name is required")
            name = name.strip()
            if len(name) > 255:
                raise ValueError("Project name is too long")
            duplicate = self.session.scalar(
                select(Project).where(
                    Project.user_id == self.user_id, Project.name == name
                )
            )
            if duplicate and duplicate.id != project_id:
                raise ValueError("A project with this name already exists")
            fields["name"] = name
        elif project_id is None:
            raise ValueError("Project name is required")
        status = fields.get("status")
        if status is not None and status not in PROJECT_STATUSES:
            raise ValueError("Unknown project status")
        color = fields.get("accent_color")
        if color and (not isinstance(color, str) or not COLOR_PATTERN.fullmatch(color)):
            raise ValueError("Accent color must be a six-digit hex color")
        for key in ("start_date", "target_date"):
            value = fields.get(key)
            if value is not None and not isinstance(value, date):
                raise ValueError(f"{key} must be a date")
        start = fields.get("start_date")
        target = fields.get("target_date")
        if start and target and target < start:
            raise ValueError("Target date must be on or after start date")
        return fields
