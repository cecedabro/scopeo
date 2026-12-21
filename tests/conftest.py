"""Test fixtures (human-owned). A throwaway Postgres (pgserver) runs for the whole session and the
tables come from the real Alembic migrations."""

import os
import re
from pathlib import Path

import pgserver
import pytest

os.environ["BASE_URL"] = "http://testserver"

_PG = pgserver.get_server(Path(os.environ.get("PGDATA_DIR") or __import__("tempfile").mkdtemp()))
os.environ["DATABASE_URL"] = _PG.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)

from alembic import command  # noqa: E402
from alembic import config as alembic_config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402

_PLAN = Path(__file__).resolve().parents[1] / "PLAN.md"


def _open_tasks() -> set[str]:
    """Task ids PLAN.md lists as not done yet (``- [ ] ID:``). TASKS=all runs every step test."""
    if os.environ.get("TASKS") == "all" or not _PLAN.exists():
        return set()
    return set(re.findall(r"^- \[ \] (\w+):", _PLAN.read_text(), re.M))


def pytest_collection_modifyitems(config, items):
    todo = _open_tasks()
    for item in items:
        mark = item.get_closest_marker("task")
        if mark and mark.args[0] in todo:
            item.add_marker(pytest.mark.skip(reason=f"task {mark.args[0]} not done yet (PLAN.md)"))


@pytest.fixture(scope="session", autouse=True)
def schema():
    command.upgrade(
        alembic_config.Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head"
    )
    yield
    engine.dispose()
    _PG.cleanup()


@pytest.fixture(autouse=True)
def fresh_db(schema):
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c
