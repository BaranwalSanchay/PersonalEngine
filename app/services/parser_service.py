"""Conservative, deterministic parsing for quick capture."""

import re
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field


class CapturePreview(BaseModel):
    raw_text: str
    kind: str = "task"
    title: str
    priority: str = "medium"
    deadline: datetime | None = None
    scheduled_start: datetime | None = None
    estimated_minutes: int | None = None
    tags: list[str] = Field(default_factory=list)
    context: str | None = None
    project: str | None = None
    reminder_at: datetime | None = None
    recurrence: str | None = None
    confidence: dict[str, float] = Field(default_factory=dict)
    ambiguities: list[str] = Field(default_factory=list)
    suggested_action: str = "review"


def parse_capture(
    raw_text: str, timezone: str, now: datetime | None = None
) -> CapturePreview:
    if not raw_text.strip() or len(raw_text) > 5000:
        raise ValueError("Enter 1 to 5000 characters")
    zone = ZoneInfo(timezone)
    current = (now or datetime.now(UTC)).astimezone(zone)
    text = raw_text.strip()
    confidence = {"title": 1.0}
    ambiguities: list[str] = []
    tags = re.findall(r"(?<!\w)#([\w-]+)", text)
    text = re.sub(r"(?<!\w)#[\w-]+", "", text)
    if tags:
        confidence["tags"] = 1.0
    priority = "medium"
    match = re.search(r"\b(critical|high|medium|low|someday)\s+priority\b", text, re.I)
    if match:
        priority = match.group(1).lower()
        text = text[: match.start()] + text[match.end() :]
        confidence["priority"] = 1.0
    context = None
    match = re.search(r"(?<!\w)@([\w-]+)", text)
    if match:
        context = match.group(1).lower()
        text = text[: match.start()] + text[match.end() :]
        confidence["context"] = 0.9
    project = None
    match = re.search(r"\bproject:([\w-]+)", text, re.I)
    if match:
        project = match.group(1)
        text = text[: match.start()] + text[match.end() :]
        confidence["project"] = 0.9
    minutes = None
    match = re.search(
        r"\b(?:for\s+)?(\d{1,3})\s*(minutes?|mins?|hours?|hrs?)\b", text, re.I
    )
    if match:
        value = int(match.group(1)) * (
            60 if match.group(2).lower().startswith(("h",)) else 1
        )
        if value <= 1440:
            minutes = value
            text = text[: match.start()] + text[match.end() :]
            confidence["estimated_minutes"] = 0.9
    recurrence = None
    match = re.search(
        r"\bevery\s+(day|weekday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|month|year)\b",
        text,
        re.I,
    )
    if match:
        recurrence = match.group(1).lower()
        text = text[: match.start()] + text[match.end() :]
        confidence["recurrence"] = 0.95
    # Expand shorthand only when followed by a clock time, preserving names
    # such as "Call Tom" in ordinary task titles.
    text = re.sub(
        r"\b(tod|tom)\b(?=\s+(?:at\s+)?\d{1,2}(?::\d{2}|\s*(?:am|pm)\b))",
        lambda match: {"tod": "today", "tom": "tomorrow"}[match[1].lower()],
        text,
        flags=re.I,
    )
    day = None
    match = re.search(
        r"\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|\d{4}-\d{2}-\d{2})\b",
        text,
        re.I,
    )
    if match:
        word = match.group(1).lower()
        if word == "today":
            day = current.date()
        elif word == "tomorrow":
            day = (current + timedelta(days=1)).date()
        elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", word):
            day = datetime.fromisoformat(word).date()
        else:
            offset = (
                list(
                    (
                        "monday",
                        "tuesday",
                        "wednesday",
                        "thursday",
                        "friday",
                        "saturday",
                        "sunday",
                    )
                ).index(word)
                - current.weekday()
            ) % 7
            day = (current + timedelta(days=offset or 7)).date()
        text = text[: match.start()] + text[match.end() :]
    elif recurrence:
        if recurrence in ("day", "weekday", "month", "year"):
            day = current.date()
            if recurrence == "weekday" and current.weekday() >= 5:
                day += timedelta(days=7 - current.weekday())
        else:
            target = (
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            ).index(recurrence)
            day = (current + timedelta(days=(target - current.weekday()) % 7)).date()
    clock = time(9, 0)
    match = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, re.I)
    if match:
        hour = int(match.group(1))
        minute = int(match.group(2) or 0)
        if not 1 <= hour <= 12 or minute > 59:
            raise ValueError("Invalid time")
        clock = time(hour % 12 + (12 if match.group(3).lower() == "pm" else 0), minute)
        text = text[: match.start()] + text[match.end() :]
    else:
        match = re.search(r"\b(?:at\s+)?(\d{1,2}):(\d{2})\b", text, re.I)
        if match:
            hour, minute = int(match[1]), int(match[2])
            if hour > 23 or minute > 59:
                raise ValueError("Invalid 24-hour time; use 00:00 through 23:59")
            clock = time(hour, minute)
            text = text[: match.start()] + text[match.end() :]
        elif day:
            ambiguities.append("No time specified; using 9:00 AM")
    when = datetime.combine(day, clock, zone).astimezone(UTC) if day else None
    if when:
        confidence["deadline"] = 0.95 if match else 0.7
    reminder_at = None
    match = re.search(r"\bremind me\b", text, re.I)
    if match:
        text = text[: match.start()] + text[match.end() :]
        reminder_at = when
        if when:
            confidence["reminder_at"] = confidence.get("deadline", 0.7)
        else:
            ambiguities.append("Reminder needs a date")
    kind = "task"
    match = re.match(r"\s*(event|meeting|reminder|task)\s*:\s*", text, re.I)
    if match:
        kind = match.group(1).lower()
        if kind == "meeting":
            kind = "event"
        text = text[match.end() :]
        confidence["kind"] = 1.0
    title = re.sub(r"\s+", " ", text).strip(" ,.;")
    if not title:
        raise ValueError("Capture needs a title")
    if len(title) > 500:
        raise ValueError("Title is too long")
    if kind in ("event", "reminder") and not when:
        ambiguities.append(f"{kind.title()} needs a date and time")
    if recurrence and not when:
        ambiguities.append("Recurrence needs a start date")
    return CapturePreview(
        raw_text=raw_text,
        kind=kind,
        title=title,
        priority=priority,
        deadline=when if kind == "task" else None,
        scheduled_start=when if kind == "event" else None,
        estimated_minutes=minutes,
        tags=sorted(set(tag.lower() for tag in tags)),
        context=context,
        project=project,
        reminder_at=when if kind == "reminder" else reminder_at,
        recurrence=recurrence,
        confidence=confidence,
        ambiguities=ambiguities,
        suggested_action="inbox" if ambiguities else "create",
    )
