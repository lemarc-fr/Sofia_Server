"""Sommes des unités Sofia (tables pn_total et b1610_total).

Elles sont recalculées dans la même transaction que chaque écriture dans pn ou
b1610, pour les périodes touchées : la table des sommes reste toujours égale à
la somme des unités.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import func, select as sa_select
from sqlmodel import Session, col, select

from app.db.upsert import upsert_statement
from app.utils import SOFIA_BMUS, utc_naive


def refresh_totals(
    session: Session,
    unit_model,
    total_model,
    value: str,
    time_from: Optional[datetime] = None,
    time_to: Optional[datetime] = None,
) -> None:
    """Recalcule les sommes entre time_from et time_to (inclus, tout si None). Sans commit."""
    unit = unit_model.__table__
    query = (
        sa_select(unit.c.time_from, func.sum(unit.c[value]), func.count())
        .where(unit.c.bmu_id.in_(SOFIA_BMUS))
    )
    if time_from is not None:
        query = query.where(unit.c.time_from >= utc_naive(time_from))
    if time_to is not None:
        query = query.where(unit.c.time_from <= utc_naive(time_to))
    query = query.group_by(unit.c.time_from)

    # La requête a toujours un WHERE : SQLite l'exige pour un upsert depuis un SELECT.
    session.exec(upsert_statement(session, total_model, query=query))


def get_totals(
    session: Session,
    total_model,
    time_from: datetime,
    time_to: datetime,
) -> list:
    """Sommes des périodes qui commencent dans [time_from, time_to[ et où toutes les
    unités Sofia sont présentes (une somme partielle ferait croire à une chute)."""
    statement = (
        select(total_model)
        .where(total_model.time_from >= utc_naive(time_from))
        .where(total_model.time_from < utc_naive(time_to))
        .where(total_model.units == len(SOFIA_BMUS))
        .order_by(col(total_model.time_from))
    )
    return list(session.exec(statement).all())
