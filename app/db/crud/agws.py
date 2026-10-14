"""CRUD pour la table `agws` (éolien et solaire de toute la Grande-Bretagne)."""

from datetime import datetime
from typing import Optional

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select, func, col

from app.db.models import AgwsRecord
from app.db.schemas import AgwsCreate, AgwsLatest
from app.utils import utc_naive


def upsert_agws_bulk(session: Session, records: list[AgwsCreate]) -> int:
    """Upsert en lot ; une valeur n'en remplace une autre que si elle est plus récente."""
    if not records:
        return 0
    table = AgwsRecord.__table__
    stmt = sqlite_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.time_from, table.c.psr_type],
        set_={"quantity": stmt.excluded.quantity, "publish_time": stmt.excluded.publish_time},
        where=stmt.excluded.publish_time >= table.c.publish_time,
    )
    session.exec(stmt, params=[r.model_dump() for r in records])
    session.commit()
    return len(records)


def get_latest_agws_publish(session: Session) -> Optional[datetime]:
    return session.exec(select(func.max(col(AgwsRecord.publish_time)))).one()


def get_agws_records(
    session: Session,
    time_from: datetime,
    time_to: datetime,
    psr_type: Optional[str] = None,
) -> list[AgwsRecord]:
    statement = (
        select(AgwsRecord)
        .where(AgwsRecord.time_from >= utc_naive(time_from))
        .where(AgwsRecord.time_from < utc_naive(time_to))
    )
    if psr_type:
        statement = statement.where(AgwsRecord.psr_type == psr_type)
    statement = statement.order_by(col(AgwsRecord.time_from), col(AgwsRecord.psr_type))
    return list(session.exec(statement).all())


def get_agws_latest(session: Session) -> AgwsLatest:
    """Dernière demi-heure où l'éolien en mer est publié, avec les autres types de la même demi-heure."""
    latest = session.exec(
        select(func.max(col(AgwsRecord.time_from))).where(AgwsRecord.psr_type == "Wind Offshore")
    ).one()
    if latest is None:
        return AgwsLatest()
    rows = {r.psr_type: r for r in session.exec(select(AgwsRecord).where(AgwsRecord.time_from == latest)).all()}

    def value(psr_type: str) -> Optional[float]:
        row = rows.get(psr_type)
        return row.quantity if row else None

    return AgwsLatest(
        time_from=latest,
        wind_offshore_mw=value("Wind Offshore"),
        wind_onshore_mw=value("Wind Onshore"),
        solar_mw=value("Solar"),
        publish_time=max(r.publish_time for r in rows.values()),
    )
