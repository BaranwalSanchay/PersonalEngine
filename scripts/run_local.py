"""Run the local app without a console window (for Windows Task Scheduler)."""

import logging
import os
import subprocess
import sys
from pathlib import Path

import uvicorn


def main(port: int = 8000) -> None:
    root = Path(__file__).resolve().parents[1]
    os.chdir(root)
    sys.path.insert(0, str(root))
    log_dir = root / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "local-app.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )
    python = root / ".venv" / "Scripts" / "python.exe"
    for module in ("scripts.backup_local", "alembic"):
        command = [str(python), "-m", module]
        if module == "alembic":
            command.extend(("upgrade", "head"))
        result = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        if result.stdout:
            logging.info("%s: %s", module, result.stdout.strip())
        if result.stderr:
            logging.warning("%s: %s", module, result.stderr.strip())
        if result.returncode:
            raise RuntimeError(f"{module} failed with exit code {result.returncode}")
    logging.info("Starting local app on 127.0.0.1:%s", port)
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_config=None)


if __name__ == "__main__":
    try:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
    except Exception:
        logging.exception("Local app stopped")
        raise
