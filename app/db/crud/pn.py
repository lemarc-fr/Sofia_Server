"""CRUD pour la table `pn` (Physical Notifications)."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlmodel import Session, select, func, col

from app.db.models import PnRecord
from app.db.schemas import (
    PnCreate,
    PnDateRange,
    PnLatestSettlementPeriod,
    PnTopProductionPoint,
    PnTopProductionWindows,
)

# 365.25 days/year * 30 years ≈ 10957 days for the rolling 30-year window.
DAYS_IN_THIRTY_YEARS = 10957


# ---------------------------------------------------------------------------
# Upsert
# ---------------------------------------------------------------------------

def upsert_pn(session: Session, data: PnCreate) -> PnRecord:
    """Insert ou update un enregistrement PN.

    La PK est (bmu_id, time_from) : si l'enregistrement existe déjà,
    on le met à jour (level_mw, time_to, settlement_period, source peuvent changer).
    """
    existing = session.get(PnRecord, (data.bmu_id, data.time_from))

    if existing:
        existing.time_to = data.time_to
        existing.settlement_period = data.settlement_period
        existing.level_mw = data.level_mw
        existing.source = data.source
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return existing

    record = PnRecord(**data.model_dump())
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def upsert_pn_bulk(session: Session, records: list[PnCreate]) -> int:
    """Upsert en lot. Retourne le nombre d'enregistrements traités."""
    for item in records:
        upsert_pn(session, item)
    return len(records)


# ---------------------------------------------------------------------------
# Requêtes
# ---------------------------------------------------------------------------

def get_pn_date_range(session: Session) -> PnDateRange:
    """Retourne la date la plus ancienne et la plus récente dans la table."""
    result = session.exec(
        select(
            func.min(col(PnRecord.time_from)),
            func.max(col(PnRecord.time_from)),
        )
    ).one()

    oldest, latest = result
    return PnDateRange(
        oldest=oldest,
        latest=latest,
    )


def get_pn_records(
    session: Session,
    bmu_id: str,
    time_from: datetime,
    time_to: datetime,
) -> list[PnRecord]:
    """Retourne tous les enregistrements PN pour un BMU dans une fenêtre temporelle.

    Inclut les enregistrements dont la fenêtre [time_from, time_to] chevauche
    l'intervalle demandé.
    """
    statement = (
        select(PnRecord)
        .where(PnRecord.bmu_id == bmu_id)
        .where(PnRecord.time_from >= time_from)
        .where(PnRecord.time_from < time_to)
        .order_by(col(PnRecord.time_from))
    )
    return list(session.exec(statement).all())


def get_latest_settlement_period(
    session: Session,
    bmu_id: Optional[str] = None,
) -> PnLatestSettlementPeriod:
    """Retourne le settlement_period le plus élevé parmi les records les plus récents."""
    # Sous-requête : time_from max
    subq = select(func.max(col(PnRecord.time_from))).scalar_subquery()
    if bmu_id:
        subq = select(func.max(col(PnRecord.time_from))).where(
            PnRecord.bmu_id == bmu_id
        ).scalar_subquery()

    # Record avec ce time_from + settlement_period max (au cas où même time_from)
    statement = (
        select(PnRecord)
        .where(PnRecord.time_from == subq)
        .order_by(col(PnRecord.settlement_period).desc())
    )
    if bmu_id:
        statement = statement.where(PnRecord.bmu_id == bmu_id)

    record = session.exec(statement.limit(1)).first()

    return PnLatestSettlementPeriod(
        bmu_id=record.bmu_id if record else (bmu_id or ""),
        settlement_period=record.settlement_period if record else None,
        time_from=record.time_from if record else None,
    )


def get_latest_pn_time(
    session: Session,
    bmu_ids: list[str],
) -> Optional[datetime]:
    """Return the latest available PN timestamp for a list of BMUs."""
    statement = (
        select(func.max(col(PnRecord.time_from)))
        .where(PnRecord.bmu_id.in_(bmu_ids))
    )
    return session.exec(statement).one()


def get_generation_series(
    session: Session,
    bmu_ids: list[str],
    time_from: datetime,
    time_to: datetime,
) -> list[dict]:
    """Return aggregated generation (MW) per timestamp."""
    statement = (
        select(
            PnRecord.time_from,
            func.sum(col(PnRecord.level_mw)).label("total_mw"),
        )
        .where(PnRecord.bmu_id.in_(bmu_ids))
        .where(PnRecord.time_from >= time_from)
        .where(PnRecord.time_from <= time_to)
        .group_by(PnRecord.time_from)
        .order_by(col(PnRecord.time_from))
    )
    rows = session.exec(statement).all()
    return [
        {"time_from": ts, "total_mw": float(total_mw or 0.0)}
        for ts, total_mw in rows
    ]


def _get_top_aggregated_generation(
    session: Session,
    bmu_ids: list[str],
    since: Optional[datetime] = None,
) -> PnTopProductionPoint:
    total_mw_expr = func.sum(col(PnRecord.level_mw)).label("total_mw")
    statement = (
        select(
            PnRecord.time_from,
            total_mw_expr,
        )
        .where(PnRecord.bmu_id.in_(bmu_ids))
    )
    if since is not None:
        statement = statement.where(PnRecord.time_from >= since)

    statement = (
        statement
        .group_by(PnRecord.time_from)
        .order_by(total_mw_expr.desc(), col(PnRecord.time_from).desc())
        .limit(1)
    )
    row = session.exec(statement).first()
    if not row:
        return PnTopProductionPoint()

    ts, total_mw = row
    return PnTopProductionPoint(max_mw=float(total_mw or 0.0), max_date=ts)


def get_top_production_windows(
    session: Session,
    bmu_ids: list[str],
) -> PnTopProductionWindows:
    latest_time = get_latest_pn_time(session, bmu_ids)
    if latest_time is None:
        empty = PnTopProductionPoint()
        return PnTopProductionWindows(
            all_time=empty,
            last_7_days=empty,
            last_30_years=empty,
            last_90_days=empty,
        )

    latest_utc = latest_time if latest_time.tzinfo else latest_time.replace(tzinfo=timezone.utc)
    last_7_days_since = latest_utc - timedelta(days=7)
    last_90_days_since = latest_utc - timedelta(days=90)
    last_30_years_since = latest_utc - timedelta(days=DAYS_IN_THIRTY_YEARS)

    return PnTopProductionWindows(
        all_time=_get_top_aggregated_generation(session, bmu_ids),
        last_7_days=_get_top_aggregated_generation(session, bmu_ids, since=last_7_days_since),
        last_30_years=_get_top_aggregated_generation(session, bmu_ids, since=last_30_years_since),
        last_90_days=_get_top_aggregated_generation(session, bmu_ids, since=last_90_days_since),
    )