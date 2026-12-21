"""Judge tests for tasks B01-B03 (app/services/inputs.py). Human-owned."""

import pytest

from app.services.inputs import clean_query, parse_media_type, parse_tmdb_id


@pytest.mark.task("B01")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("dune", "dune"),
        ("  dune   part  two ", "dune part two"),
        ("a\tb\nc", "a b c"),
        ("x\x00y z", "x y z"),
        ("a", None),
        ("", None),
        ("   ", None),
        (" a ", None),
        ("ab", "ab"),
        (None, None),
        (12, None),
        ("é" * 150, "é" * 100),
        ("a" * 99 + " b", "a" * 99),  # cut at 100, then strip
    ],
)
def test_b01_clean_query(raw, expected):
    assert clean_query(raw) == expected


@pytest.mark.task("B02")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("278927", 278927),
        (" 42 ", 42),
        ("1", 1),
        ("9999999", 9999999),
        ("10000000", None),
        ("0", None),
        ("-1", None),
        ("1.5", None),
        ("1e3", None),
        ("0x10", None),
        ("", None),
        ("   ", None),
        ("１２", None),  # full-width digits
        ("²", None),
        ("12345678", None),
        (None, None),
        (5, None),
        ("007", 7),
    ],
)
def test_b02_parse_tmdb_id(raw, expected):
    assert parse_tmdb_id(raw) == expected


@pytest.mark.task("B03")
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("movie", "movie"),
        ("tv", "tv"),
        ("Movie", None),
        (" tv", None),
        ("person", None),
        ("", None),
        (None, None),
    ],
)
def test_b03_parse_media_type(raw, expected):
    assert parse_media_type(raw) == expected
