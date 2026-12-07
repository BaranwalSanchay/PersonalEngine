"""Back up the local database and format all existing ThoughtBox pages as points."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_engine
from app.models import ThoughtPage
from app.services.thoughtbox_formatting import format_thought_points
from scripts.backup_local import main as backup_local


def main() -> None:
    backup_local()
    with Session(get_engine()) as session:
        pages = session.scalars(select(ThoughtPage)).all()
        changed = 0
        for page in pages:
            formatted = format_thought_points(page.body)
            if formatted != page.body:
                if len(formatted) > 200000:
                    raise ValueError(
                        f"Formatting page {page.id} exceeds its size limit"
                    )
                page.body = formatted
                changed += 1
        session.commit()
        print(f"Formatted {changed} of {len(pages)} ThoughtBox pages.")


if __name__ == "__main__":
    main()
