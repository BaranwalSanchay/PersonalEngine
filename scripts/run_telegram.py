"""Run Telegram capture in the background with private local logs."""

import logging
import os
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path.insert(0, str(root))
    log_dir = root / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "telegram.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    # HTTP request URLs contain the bot token.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    from app.integrations.telegram.bot import main as run_bot

    logging.info("Starting Telegram capture")
    run_bot()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("Telegram capture stopped")
        raise
