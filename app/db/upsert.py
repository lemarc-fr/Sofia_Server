"""INSERT … ON CONFLICT DO UPDATE, pour SQLite (Raspberry Pi, tests) et Postgres (Neon)."""

from typing import Optional

from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session

_INSERT = {"sqlite": sqlite_insert, "postgresql": postgres_insert}


def upsert_statement(session: Session, model, query=None, newer_on: Optional[str] = None):
    """Upsert sur la clé primaire de `model`.

    query    : SELECT dont les colonnes suivent celles de la table (sinon : VALUES).
    newer_on : colonne de date ; une ligne n'en remplace une autre que si elle n'est pas plus ancienne.

    Une ligne identique n'est pas réécrite : les jobs re-téléchargent plusieurs jours à
    chaque passage, et Neon facture les écritures dans son historique.
    """
    table = model.__table__
    stmt = _INSERT[session.get_bind().dialect.name](table)
    if query is not None:
        stmt = stmt.from_select([c.name for c in table.columns], query)

    values = [c for c in table.columns if not c.primary_key]
    where = or_(*(stmt.excluded[c.name].is_distinct_from(c) for c in values))
    if newer_on is not None:
        where = where & (stmt.excluded[newer_on] >= table.c[newer_on])
    return stmt.on_conflict_do_update(
        index_elements=list(table.primary_key.columns),
        set_={c.name: stmt.excluded[c.name] for c in values},
        where=where,
    )


def upsert_rows(session: Session, model, rows: list[dict], newer_on: Optional[str] = None) -> None:
    """Upsert en lot (executemany). Sans commit."""
    session.exec(upsert_statement(session, model, newer_on=newer_on), params=rows)
