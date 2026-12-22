"""Styling is central: one stylesheet, colours only as tokens, nothing inline (human-owned)."""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"


def test_no_inline_styling_in_templates():
    for page in (APP / "templates").glob("*.html"):
        html = page.read_text()
        assert "style=" not in html and "<style" not in html, page.name
        assert not re.search(r"#[0-9a-fA-F]{6}\b|rgb\(", html), page.name


def test_colours_only_in_root_tokens():
    css = (APP / "static" / "style.css").read_text()
    for line in css.splitlines():
        if re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", line):
            assert line.strip().startswith("--"), line
    assert [p.name for p in (APP / "static").glob("*.css")] == ["style.css"]
