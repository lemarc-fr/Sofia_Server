"""Copie une base SQLite sofia.db vers Postgres (Neon).

    DATABASE_URL=postgresql://… python -m app.db.transfer chemin/vers/sofia.db

Crée les tables si besoin. Peut être relancé avec une copie plus récente : les lignes déjà
présentes sont mises à jour, rien n'est supprimé. Le fichier SQLite n'est pas modifié.
"""

import sqlite3
import sys
from pathlib import Path

from sqlalchemy import func, select
from sqlmodel import Session, create_engine

from app.db.database import SCHEMA_VERSION, engine, init_db
from app.db.models import (
    AgwsRecord, B1610Record, B1610TotalRecord, MelRecord, MelTotalRecord,
    PnRecord, PnTotalRecord, RemitRecord, UouRecord, WeatherRecord,
)
from app.db.upsert import upsert_rows

MODELS = [
    PnRecord, PnTotalRecord, B1610Record, B1610TotalRecord, MelRecord, MelTotalRecord,
    WeatherRecord, UouRecord, AgwsRecord, RemitRecord,
]
NEWER_ON = {UouRecord: "publish_time", AgwsRecord: "publish_time", RemitRecord: "revision_number"}
BATCH = 5000


def transfer(path: Path, target=engine) -> dict[str, int]:
    """{table: lignes copiées}. Lève une exception si une table est incomplète à l'arrivée."""
    uri = f"{path.resolve().as_uri()}?mode=ro"
    source = create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    copied: dict[str, int] = {}
    try:
        with Session(source) as src, Session(target) as dst:
            version = src.connection().exec_driver_sql("PRAGMA user_version").scalar()
            if version != SCHEMA_VERSION:
                raise RuntimeError(f"{path}: schema version {version}, expected {SCHEMA_VERSION}")
            for model in MODELS:
                table = model.__table__
                count = 0
                for batch in src.connection().execute(select(table)).mappings().partitions(BATCH):
                    upsert_rows(dst, model, [dict(row) for row in batch], newer_on=NEWER_ON.get(model))
                    count += len(batch)
                dst.commit()
                present = dst.connection().execute(select(func.count()).select_from(table)).scalar_one()
                if present < count:
                    raise RuntimeError(f"{table.name}: {count} rows in SQLite, {present} in Postgres")
                copied[table.name] = count
                print(f"{table.name:12} {count:>8} rows")
    finally:
        source.dispose()
    return copied


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if engine.dialect.name != "postgresql":
        sys.exit("DATABASE_URL must be set to the Postgres database")
    init_db()
    transfer(Path(sys.argv[1]))


if __name__ == "__main__":
    main()
