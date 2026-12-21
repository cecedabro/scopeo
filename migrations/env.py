"""Alembic environment: URL from DATABASE_URL, one advisory lock so two pods don't migrate at once."""

from alembic import context
from sqlalchemy import create_engine, text

from app import models  # noqa: F401  (registers the tables)
from app.config import get_settings
from app.db import MIGRATIONS_LOCK, Base

target_metadata = Base.metadata


def run_migrations_online() -> None:
    engine = create_engine(get_settings().database_url)
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": MIGRATIONS_LOCK})
        connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": MIGRATIONS_LOCK})
        connection.commit()


run_migrations_online()
