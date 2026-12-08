import pytest

from src.app.utils.kick import parse_kick_numbers


@pytest.mark.parametrize(
    "text, expected",
    [("2, 3", [2, 3]), ("3,2,2", [2, 3]), ("2 3", [2, 3]), (" 1 ,  2 ", [1, 2]), ("3", [3])],
)
def test_valid(text, expected):
    assert parse_kick_numbers(text, 3) == expected


@pytest.mark.parametrize("text", ["", "   ", "a", "2, x", "-1", "2.5", ",,", "²", "٣"])
def test_format_errors(text):
    assert parse_kick_numbers(text, 3) == "format"


@pytest.mark.parametrize("text", ["0", "4", "1, 9"])
def test_range_errors(text):
    assert parse_kick_numbers(text, 3) == "range"
