"""Connexion à la base via SQLModel / SQLAlchemy.

SQLite par défaut (fichier sofia.db), Postgres si DATABASE_URL est définie (Neon, sur Vercel).

Utilise un engine synchrone — suffisant pour une API FastAPI
qui fait des fetches périodiques plutôt que de la haute concurrence.
Si besoin d'async plus tard : remplacer par create_async_engine + aiosqlite.
"""

import logging
import sqlite3
from typing import Generator

from sqlalchemy import Engine
from sqlalchemy.schema import CreateTable
from sqlmodel import SQLModel, Session, create_engine

from app.utils import DATABASE_URL, DB_PATH, SERVERLESS

logger = logging.getLogger(__name__)


def postgres_engine(url: str) -> Engine:
    """Engine Postgres pour une URL Neon (postgres://… ou postgresql://…)."""
    _, _, rest = url.partition("://")
    return create_engine(
        f"postgresql+psycopg://{rest}",
        # Neon coupe les connexions quand il se met en veille : on les vérifie avant usage.
        pool_pre_ping=True,
        pool_size=2,
        max_overflow=8,
        connect_args={
            "connect_timeout": 15,       # réveil de Neon compris
            "prepare_threshold": None,   # pas de requêtes préparées à travers le pooler de Neon
        },
    )


def _create_engine() -> Engine:
    if DATABASE_URL:
        return postgres_engine(DATABASE_URL)
    if SERVERLESS:
        raise RuntimeError("DATABASE_URL is required on Vercel: there is no persistent disk for SQLite")
    # check_same_thread=False est requis pour SQLite avec FastAPI
    # (plusieurs threads peuvent partager l'engine via le pool).
    return create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})


engine = _create_engine()

# Version du schéma, enregistrée dans PRAGMA user_version.
#   1 (ou 0) : séries avec time_to, settlement_period et source
#   2        : séries réduites à time_from + valeur, tables WITHOUT ROWID
#   3        : + pn_total et b1610_total (somme des unités Sofia)
#   4        : + mel, mel_total, uou2t14d et agws (tables nouvelles, remplies par le backfill)
SCHEMA_VERSION = 4

_LEGACY_INDEXES = ("ix_pn_time_from", "ix_pn_bmu_time_range", "ix_weather_time_to")

# Copie v1 -> v2. Pour pn, les segments de moins de 30 min sont ramenés à une
# valeur par settlement period (moyenne pondérée par la durée), comme le fait
# désormais le fetch. Les dates gardent le format texte de SQLAlchemy.
_PN_DURATION = "(CAST(strftime('%s', time_to) AS INTEGER) - CAST(strftime('%s', time_from) AS INTEGER))"
_COPY_TO_V2 = {
    "pn": f"""
        INSERT INTO pn (bmu_id, time_from, level_mw)
        SELECT bmu_id,
               strftime('%Y-%m-%d %H:%M:%S',
                        CAST(strftime('%s', time_from) AS INTEGER) / 1800 * 1800,
                        'unixepoch') || '.000000' AS period,
               COALESCE(SUM(level_mw * {_PN_DURATION}) / NULLIF(SUM({_PN_DURATION}), 0),
                        AVG(level_mw))
        FROM pn_v1
        GROUP BY bmu_id, period
    """,
    "b1610": "INSERT INTO b1610 (bmu_id, time_from, quantity) "
             "SELECT bmu_id, time_from, quantity FROM b1610_v1",
    "weather": "INSERT INTO weather (time_from, wind_speed) "
               "SELECT time_from, wind_speed FROM weather_v1",
}


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def _migrate_to_v2(path: str) -> None:
    """Passe pn, b1610 et weather au schéma v2 en copiant les données.

    Tout se fait dans une seule transaction : en cas d'erreur, la base reste
    en v1 et le serveur ne démarre pas.
    """
    from app.db.models import B1610Record, PnRecord, WeatherRecord

    tables = {"pn": PnRecord, "b1610": B1610Record, "weather": WeatherRecord}
    con = sqlite3.connect(path, isolation_level=None)
    try:
        if con.execute("PRAGMA user_version").fetchone()[0] >= 2:
            return
        legacy = [name for name in tables if "time_to" in _columns(con, name)]
        if not legacy:
            return

        before = {name: con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in legacy}
        con.execute("BEGIN IMMEDIATE")
        try:
            for name in legacy:
                con.execute(f"ALTER TABLE {name} RENAME TO {name}_v1")
            for index in _LEGACY_INDEXES:
                con.execute(f"DROP INDEX IF EXISTS {index}")
            for name in legacy:
                con.execute(str(CreateTable(tables[name].__table__).compile(engine)))
                con.execute(_COPY_TO_V2[name])
                con.execute(f"DROP TABLE {name}_v1")
            con.execute("PRAGMA user_version = 2")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        after = {name: con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in legacy}
        logger.info("[startup] Schéma v2 : lignes avant %s, après %s", before, after)
        con.execute("VACUUM")
    finally:
        con.close()


def init_db() -> None:
    """Migre si besoin, puis crée toutes les tables et index manquants.

    Appeler au démarrage de l'application (lifespan FastAPI).
    """
    # L'import déclenche l'enregistrement des modèles dans la metadata SQLModel.
    import app.db.models  # noqa: F401

    if engine.dialect.name != "sqlite":
        # Base créée directement au schéma courant (voir app/db/transfer.py)
        SQLModel.metadata.create_all(engine)
        return

    from app.db.crud.totals import refresh_totals
    from app.db.models import B1610Record, B1610TotalRecord, PnRecord, PnTotalRecord

    path = engine.url.database
    if path and path != ":memory:":
        _migrate_to_v2(path)

    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        conn = session.connection()
        if conn.exec_driver_sql("PRAGMA user_version").scalar() < 3:
            # v3 : remplit les sommes à partir des unités déjà en base
            refresh_totals(session, PnRecord, PnTotalRecord, "level_mw")
            refresh_totals(session, B1610Record, B1610TotalRecord, "quantity")
            logger.info("[startup] Schéma v3 : sommes Sofia calculées")
        conn.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
        session.commit()


def get_session() -> Generator[Session, None, None]:
    """Dependency FastAPI — fournit une session par requête."""
    with Session(engine) as session:
        yield session
