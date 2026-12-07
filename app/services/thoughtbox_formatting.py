"""Plain-text bullets shared by Telegram capture and existing-note formatting."""

import re

_POINT = re.compile(r"^(?P<marker>[•◦▪*+\-]|\d+[.)])(?:\s+|$)")


def format_thought_points(text: str) -> str:
    """Make each written line a point, preserving indentation and blank lines.

    A leading dash marks a sub-point. Existing whitespace indentation is also
    accepted. Already formatted notes can safely pass through again.
    """
    lines = []
    for line in text.splitlines():
        if not line.strip():
            lines.append("")
            continue
        expanded = line.expandtabs(4)
        content = expanded.lstrip()
        spaces = len(expanded) - len(content)
        level = (spaces + 3) // 4
        match = _POINT.match(content)
        if match:
            if match["marker"] == "-":
                level = max(1, level)
            if not spaces:
                level = {"-": 1, "◦": 1, "▪": 2}.get(match["marker"], 0)
            content = content[match.end() :]
        marker = ("•", "◦", "▪")[min(level, 2)]
        lines.append("    " * level + marker + " " + content.rstrip())
    # Remove blank boundary lines without stripping the first point's indent.
    return "\n".join(lines).strip("\n")
