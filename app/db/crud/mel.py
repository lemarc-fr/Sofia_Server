"""CRUD pour la table `mel` (Maximum Export Limit) et sa somme `mel_total`."""

from datetime import datetime
from typing import Optional

from sqlmodel import Session, select, func, col

from app.db.crud.totals import get_totals, refresh_totals
from app.db.models import MelRecord, MelTotalRecord
from app.db.schemas import MelCreate
from app.db.upsert import upsert_rows
from app.utils import utc_naive


def upsert_mel_bulk(session: Session, records: list[MelCreate]) -> int:
    """Upsert en lot et recalcul des sommes Sofia des périodes touchées, en un seul commit."""
    if not records:
        return 0
    upsert_rows(session, MelRecord, [r.model_dump() for r in records])
    times = [r.time_from for r in records]
    refresh_totals(session, MelRecord, MelTotalRecord, "level_mw", min(times), max(times))
    session.commit()
    return len(records)


def get_latest_mel_time(session: Session) -> Optional[datetime]:
    return session.exec(select(func.max(col(MelRecord.time_from)))).one()


def get_mel_records(
    session: Session,
    bmu_id: str,
    time_from: datetime,
    time_to: datetime,
) -> list[MelRecord]:
    """MEL d'une BMU pour les settlement periods qui commencent dans [time_from, time_to[."""
    statement = (
        select(MelRecord)
        .where(MelRecord.bmu_id == bmu_id)
        .where(MelRecord.time_from >= utc_naive(time_from))
        .where(MelRecord.time_from < utc_naive(time_to))
        .order_by(col(MelRecord.time_from))
    )
    return list(session.exec(statement).all())


def get_mel_totals(
    session: Session,
    time_from: datetime,
    time_to: datetime,
) -> list[MelTotalRecord]:
    """Somme des unités Sofia par settlement period (périodes complètes seulement)."""
    return get_totals(session, MelTotalRecord, time_from, time_to)
