"""Base des tests : SQLite en mémoire, ou le Postgres de TEST_DATABASE_URL (vidé à chaque test)."""

import os

import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import SQLModel, create_engine


@pytest.fixture
def db_engine():
    from app.db import models  # noqa: F401 — enregistre les modèles
    from app.db.database import postgres_engine

    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        engine = postgres_engine(url)
        SQLModel.metadata.drop_all(engine)
    else:
        engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()
