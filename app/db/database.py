"""Connexion SQLite via SQLModel / SQLAlchemy.

Utilise un engine synchrone (sqlite) — suffisant pour une API FastAPI
qui fait des fetches périodiques plutôt que de la haute concurrence.
Si besoin d'async plus tard : remplacer par create_async_engine + aiosqlite.
"""

from typing import Generator

from sqlmodel import SQLModel, Session, create_engine

from app.utils import DB_PATH

# check_same_thread=False est requis pour SQLite avec FastAPI
# (plusieurs threads peuvent partager l'engine via le pool).
connect_args = {"check_same_thread": False}

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args=connect_args,
    echo=False,          # passer à True pour debug SQL
)


def init_db() -> None:
    """Crée toutes les tables et index si non existants.

    Appeler au démarrage de l'application (lifespan FastAPI).
    """
    # L'import déclenche l'enregistrement des modèles dans la metadata SQLModel.
    import app.db.models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """Dependency FastAPI — fournit une session par requête."""
    with Session(engine) as session:
        yield session