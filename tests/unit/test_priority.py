"""Boundary cases for explainable priority recommendations."""

from datetime import UTC, datetime, timedelta

from app.models import Priority, Task, TaskStatus
from app.services.priority_service import score_task

NOW = datetime(2026, 10, 8, 10, tzinfo=UTC)


def task(**changes):
    fields = {
        "user_id": 1,
        "title": "Prepare report",
        "status": TaskStatus.planned,
        "manual_priority": Priority.medium,
    }
    fields.update(changes)
    return Task(**fields)


def labels(result):
    return {factor.label: factor.points for factor in result.factors}


def test_deadline_risk_urgency_and_overdue_are_distinct():
    urgent = score_task(
        task(deadline=NOW + timedelta(hours=2), estimated_minutes=180),
        NOW,
        "Asia/Kolkata",
    )
    assert urgent.score == 60
    assert labels(urgent)["Due within 24 hours"] == 20
    assert labels(urgent)["Estimate exceeds time left"] == 20
    overdue = score_task(task(deadline=NOW - timedelta(minutes=1)), NOW, "Asia/Kolkata")
    assert labels(overdue)["Past deadline"] == 25
    assert "Due within 24 hours" not in labels(overdue)


def test_local_scheduled_day_and_quick_win():
    result = score_task(
        task(
            manual_priority=Priority.low,
            estimated_minutes=20,
            scheduled_start=datetime(2026, 10, 8, 20, tzinfo=UTC),
        ),
        NOW,
        "Asia/Kolkata",
    )
    assert result.score == 15
    assert "Scheduled today" not in labels(result)
    same_day = score_task(
        task(scheduled_start=datetime(2026, 10, 8, 17, tzinfo=UTC)),
        NOW,
        "Asia/Kolkata",
    )
    assert labels(same_day)["Scheduled today"] == 10


def test_blocked_and_parent_task_are_not_actionable_and_manual_value_survives():
    item = task(manual_priority=Priority.critical, status=TaskStatus.blocked)
    result = score_task(item, NOW, "Asia/Kolkata", unfinished_children=2)
    assert not result.actionable
    assert result.score == 0
    assert labels(result)["Has 2 unfinished subtasks"] == -15
    assert item.manual_priority == Priority.critical
