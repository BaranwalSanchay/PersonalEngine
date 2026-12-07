import pytest

from app.services.thoughtbox_formatting import format_thought_points


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("First\r\nSecond", "• First\n• Second"),
        ("Parent\n\tChild\n\t\tDetail", "• Parent\n    ◦ Child\n        ▪ Detail"),
        (
            "Parent\n- Child\n- Another child",
            "• Parent\n    ◦ Child\n    ◦ Another child",
        ),
        ("- Child", "    ◦ Child"),
        ("Parent\n- Child\nNext parent", "• Parent\n    ◦ Child\n• Next parent"),
        (
            "Parent\n- Child\n        - Detail",
            "• Parent\n    ◦ Child\n        ▪ Detail",
        ),
        ("\nFirst\n\nSecond\n\n", "• First\n\n• Second"),
        (
            "• Parent\n    ◦ Child\n        ▪ Detail",
            "• Parent\n    ◦ Child\n        ▪ Detail",
        ),
        ("◦ Child", "    ◦ Child"),
        ("", ""),
        ("   \n\t", ""),
        ("1. First\n2) Second", "• First\n• Second"),
        ("https://example.com\n<literal>", "• https://example.com\n• <literal>"),
    ],
)
def test_points_preserve_text_nesting_and_blank_lines(text, expected):
    assert format_thought_points(text) == expected
    assert format_thought_points(expected) == expected
