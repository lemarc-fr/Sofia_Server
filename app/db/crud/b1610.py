from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select, func, col

from app.db.crud.totals import get_totals, refresh_totals
from app.db.models import B1610Record, B1610TotalRecord
from app.utils import utc_naive
from app.db.schemas import (
    B1610TopProductionPoint, B1610TopProductionWindows, B1610LatestSettlementPeriod, B1610Create
)

# ---------------------------------------------------------------------------
# Upsert
# ---------------------------------------------------------------------------

def upsert_b1610(session: Session, data: B1610Create) -> B1610Record:
    existing = session.get(B1610Record, (data.bmu_id, data.time_from))

    if existing:
        existing.quantity = data.quantity
        session.add(existing)
        record = existing
    else:
        record = B1610Record(**data.model_dump())
        session.add(record)
    session.flush()
    refresh_totals(session, B1610Record, B1610TotalRecord, "quantity", data.time_from, data.time_from)
    session.commit()
    session.refresh(record)
    return record


def upsert_b1610_bulk(session: Session, records: list[B1610Create]) -> int:
    """Upsert en lot : un INSERT … ON CONFLICT DO UPDATE (executemany) et un seul commit.

    Retourne le nombre d'enregistrements traités.
    """
    if not records:
        return 0
    table = B1610Record.__table__
    stmt = sqlite_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.bmu_id, table.c.time_from],
        set_={"quantity": stmt.excluded.quantity},
    )
    session.exec(stmt, params=[r.model_dump() for r in records])
    times = [r.time_from for r in records]
    refresh_totals(session, B1610Record, B1610TotalRecord, "quantity", min(times), max(times))
    session.commit()
    return len(records)

def get_b1610_records(
    session: Session,
    bmu_id: str,
    time_from: datetime,
    time_to: datetime,
) -> list[B1610Record]:

    statement = (
        select(B1610Record)
        .where(B1610Record.bmu_id == bmu_id)
        .where(B1610Record.time_from >= utc_naive(time_from))
        .where(B1610Record.time_from < utc_naive(time_to))
        .order_by(col(B1610Record.time_from))
    )
    return list(session.exec(statement).all())


def get_latest_b1610_time(
    session: Session,
    bmu_ids: list[str],
) -> Optional[datetime]:
    statement = (
        select(func.max(col(B1610Record.time_from)))
        .where(B1610Record.bmu_id.in_(bmu_ids))
    )
    return session.exec(statement).one()

def _get_top_aggregated_generation(
    session: Session,
    bmu_ids: list[str],
    since: Optional[datetime] = None,
) -> B1610TopProductionPoint:
    total_quantity_expr = func.sum(col(B1610Record.quantity)).label("quantity")
    statement = (
        select(
            B1610Record.time_from,
            total_quantity_expr,
        )
        .where(B1610Record.bmu_id.in_(bmu_ids))
    )
    if since is not None:
        statement = statement.where(B1610Record.time_from >= utc_naive(since))

    statement = (
        statement
        .group_by(B1610Record.time_from)
        .order_by(total_quantity_expr.desc(), col(B1610Record.time_from).desc())
        .limit(1)
    )
    row = session.exec(statement).first()
    if not row:
        return B1610TopProductionPoint()

    ts, quantity = row
    return B1610TopProductionPoint(quantity=float(quantity or 0.0), max_date=ts)


def get_top_production_windows(
    session: Session,
    bmu_ids: list[str],
) -> B1610TopProductionWindows:
    latest_time = get_latest_b1610_time(session, bmu_ids)
    if latest_time is None:
        empty = B1610TopProductionPoint()
        return B1610TopProductionWindows(
            all_time=empty,
            last_7_days=empty,
            last_30_days=empty,
            last_90_days=empty,
        )

    latest_utc = latest_time if latest_time.tzinfo else latest_time.replace(tzinfo=timezone.utc)
    last_7_days_since = latest_utc - timedelta(days=7)
    last_90_days_since = latest_utc - timedelta(days=90)
    last_30_days_since = latest_utc - timedelta(days=30)

    return B1610TopProductionWindows(
        all_time=_get_top_aggregated_generation(session, bmu_ids),
        last_7_days=_get_top_aggregated_generation(session, bmu_ids, since=last_7_days_since),
        last_30_days=_get_top_aggregated_generation(session, bmu_ids, since=last_30_days_since),
        last_90_days=_get_top_aggregated_generation(session, bmu_ids, since=last_90_days_since),
    )

def get_latest_settlement_period_b1610(
    session: Session,
    bmu_id: Optional[str] = None,
) -> B1610LatestSettlementPeriod:
    statement = select(B1610Record).order_by(col(B1610Record.time_from).desc())
    if bmu_id:
        statement = statement.where(B1610Record.bmu_id == bmu_id)

    record = session.exec(statement.limit(1)).first()

    return B1610LatestSettlementPeriod(
        bmu_id=record.bmu_id if record else (bmu_id or ""),
        settlement_period=record.settlement_period if record else None,
        time_from=record.time_from if record else None,
    )

def get_generation_series_b1610(
    session: Session,
    bmu_ids: list[str],
    time_from: datetime,
    time_to: datetime,
) -> list[dict]:
    """Return aggregated generation (MW) per timestamp."""
    statement = (
        select(
            B1610Record.time_from,
            func.sum(col(B1610Record.quantity)).label("quantity"),
        )
        .where(B1610Record.bmu_id.in_(bmu_ids))
        .where(B1610Record.time_from >= utc_naive(time_from))
        .where(B1610Record.time_from <= utc_naive(time_to))
        .group_by(B1610Record.time_from)
        .order_by(col(B1610Record.time_from))
    )
    rows = session.exec(statement).all()
    return [
        {"time_from": ts, "quantity": float(quantity or 0.0)}
        for ts, quantity in rows
    ]


def get_b1610_totals(
    session: Session,
    time_from: datetime,
    time_to: datetime,
) -> list[B1610TotalRecord]:
    """Somme des unités Sofia par settlement period (périodes complètes seulement)."""
    return get_totals(session, B1610TotalRecord, time_from, time_to)
