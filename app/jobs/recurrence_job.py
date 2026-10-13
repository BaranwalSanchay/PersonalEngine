"""Advance fixed recurrence rules without backfilling missed months."""

import logging

from sqlalchemy.orm import Session

from app.db import get_engine
from app.services.recurrence_service import ensure_upcoming

logger = logging.getLogger(__name__)


def poll_recurrences() -> int:
    with Session(get_engine()) as session:
        count = ensure_upcoming(session)
    if count:
        logger.info("Generated %s upcoming recurring tasks", count)
    return count
