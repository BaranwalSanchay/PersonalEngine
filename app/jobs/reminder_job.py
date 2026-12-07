"""One periodic pass through due reminders."""

import logging

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.integrations.telegram.notifications import deliver_reminder
from app.services.reminder_service import process_due

logger = logging.getLogger(__name__)


def poll_due_reminders() -> int:
    settings = get_settings()
    with Session(get_engine()) as session:
        count = process_due(
            session,
            notifier=lambda reminder: deliver_reminder(session, reminder, settings),
            escalate_on_failure=settings.reminder_escalate_on_failure,
        )
    if count:
        logger.info("Processed %s due reminders", count)
    return count
