"""One periodic pass through due reminders."""

import logging

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_engine
from app.services.reminder_service import process_due

logger = logging.getLogger(__name__)


def poll_due_reminders() -> int:
    with Session(get_engine()) as session:
        count = process_due(
            session,
            escalate_on_failure=get_settings().reminder_escalate_on_failure,
        )
    if count:
        logger.info("Processed %s due reminders", count)
    return count
