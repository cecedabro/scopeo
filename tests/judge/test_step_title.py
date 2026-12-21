"""Judge test for task B04 (parse_title in app/clients/seerr_parse.py). Human-owned."""

import pytest

from app.clients.seerr_parse import parse_title


@pytest.mark.task("B04")
def test_b04_parse_title():
    assert parse_title({"title": "Dune", "name": "Other"}, "movie") == "Dune"
    assert parse_title({"title": "Other", "name": "Severance"}, "tv") == "Severance"
    assert parse_title({"title": "  Dune  "}, "movie") == "Dune"
    assert parse_title({}, "movie") is None
    assert parse_title({"title": ""}, "movie") is None
    assert parse_title({"title": "   "}, "movie") is None
    assert parse_title({"title": 5}, "movie") is None
    assert parse_title({"title": "Dune"}, "tv") is None  # tv reads "name"
