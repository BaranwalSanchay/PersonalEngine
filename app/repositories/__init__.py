"""Repository layer for user-scoped database access."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ActivityLog, Project, Tag, Task, TaskList, User


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def local_user(self, timezone: str = "Asia/Kolkata") -> User:
        user = self.session.scalar(select(User).where(User.username == "local"))
        if user is None:
            user = User(username="local", display_name="Local User", timezone=timezone)
            self.session.add(user)
            self.session.flush()
        return user


class ProjectRepository:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session, self.user_id = session, user_id

    def get(self, project_id: int) -> Project | None:
        return self.session.scalar(
            select(Project).where(
                Project.id == project_id, Project.user_id == self.user_id
            )
        )

    def list(self) -> list[Project]:
        return list(
            self.session.scalars(
                select(Project)
                .where(Project.user_id == self.user_id)
                .order_by(Project.name)
            )
        )

    def add(self, name: str, **fields: object) -> Project:
        project = Project(user_id=self.user_id, name=name, **fields)
        self.session.add(project)
        self.session.flush()
        return project


class TagRepository:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session, self.user_id = session, user_id

    def get(self, tag_id: int) -> Tag | None:
        return self.session.scalar(
            select(Tag).where(Tag.id == tag_id, Tag.user_id == self.user_id)
        )

    def get_by_name(self, name: str) -> Tag | None:
        return self.session.scalar(
            select(Tag).where(Tag.user_id == self.user_id, Tag.name == name)
        )

    def list(self) -> list[Tag]:
        return list(
            self.session.scalars(
                select(Tag)
                .where(Tag.user_id == self.user_id)
                .order_by(Tag.name)
            )
        )

    def add(self, name: str) -> Tag:
        tag = Tag(user_id=self.user_id, name=name)
        self.session.add(tag)
        self.session.flush()
        return tag


class TaskListRepository:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session, self.user_id = session, user_id

    def get(self, list_id: int) -> TaskList | None:
        return self.session.scalar(
            select(TaskList).where(
                TaskList.id == list_id, TaskList.user_id == self.user_id
            )
        )

    def list(self) -> list[TaskList]:
        return list(
            self.session.scalars(
                select(TaskList)
                .where(TaskList.user_id == self.user_id)
                .order_by(TaskList.pinned.desc(), TaskList.name)
            )
        )

    def add(self, name: str, **fields: object) -> TaskList:
        task_list = TaskList(user_id=self.user_id, name=name, **fields)
        self.session.add(task_list)
        self.session.flush()
        return task_list


class TaskRepository:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session, self.user_id = session, user_id

    def get(self, task_id: int) -> Task | None:
        return self.session.scalar(
            select(Task).where(Task.id == task_id, Task.user_id == self.user_id)
        )

    def list(self) -> list[Task]:
        return list(
            self.session.scalars(
                select(Task).where(Task.user_id == self.user_id).order_by(Task.id)
            )
        )

    def children(self, parent_task_id: int) -> list[Task]:
        return list(
            self.session.scalars(
                select(Task)
                .where(
                    Task.user_id == self.user_id, Task.parent_task_id == parent_task_id
                )
                .order_by(Task.id)
            )
        )

    def add(self, title: str, **fields: object) -> Task:
        task = Task(user_id=self.user_id, title=title, **fields)
        self.session.add(task)
        self.session.flush()
        return task

    def delete(self, task: Task) -> None:
        self.session.delete(task)


class ActivityRepository:
    def __init__(self, session: Session, user_id: int) -> None:
        self.session, self.user_id = session, user_id

    def record(
        self, action: str, task_id: int | None = None, details: str | None = None
    ) -> ActivityLog:
        activity = ActivityLog(
            user_id=self.user_id, task_id=task_id, action=action, details=details
        )
        self.session.add(activity)
        return activity
