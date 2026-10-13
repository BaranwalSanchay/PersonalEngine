"""Check that Python and required packages come from the project venv."""

import sys
from pathlib import Path


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    expected_venv = (project_root / ".venv").resolve()
    actual_prefix = Path(sys.prefix).resolve()
    print(f"Python: {sys.executable}")
    if actual_prefix != expected_venv:
        print(f"Expected the project virtual environment at {expected_venv}")
        return 1
    try:
        import fastapi  # noqa: F401
        import pytest  # noqa: F401
        import ruff  # noqa: F401
    except ImportError as error:
        print(f"Missing dependency: {error}")
        return 1
    print("Environment ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
