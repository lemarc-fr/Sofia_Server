"""CRUD pour la table `uou2t14d` (puissance utilisable prévue par jour)."""

from datetime import date

from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select, col

from app.db.models import UouRecord
from app.db.schemas import UouCreate, UouResponse
from app.utils import SOFIA_BMUS, SOFIA_TOTAL_ID


def upsert_uou_bulk(session: Session, records: list[UouCreate]) -> int:
    """Upsert en lot ; une prévision n'en remplace une autre que si elle est plus récente."""
    if not records:
        return 0
    table = UouRecord.__table__
    stmt = sqlite_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.bmu_id, table.c.forecast_date],
        set_={"output_usable": stmt.excluded.output_usable, "publish_time": stmt.excluded.publish_time},
        where=stmt.excluded.publish_time >= table.c.publish_time,
    )
    session.exec(stmt, params=[r.model_dump() for r in records])
    session.commit()
    return len(records)


def get_uou_records(session: Session, bmu_id: str, date_from: date) -> list[UouRecord]:
    statement = (
        select(UouRecord)
        .where(UouRecord.bmu_id == bmu_id)
        .where(UouRecord.forecast_date >= date_from)
        .order_by(col(UouRecord.forecast_date))
    )
    return list(session.exec(statement).all())


def get_uou_totals(session: Session, date_from: date) -> list[UouResponse]:
    """Somme des unités Sofia par jour, seulement pour les jours où les 4 unités ont une prévision."""
    statement = (
        select(
            UouRecord.forecast_date,
            func.sum(UouRecord.output_usable),
            func.min(UouRecord.publish_time),
        )
        .where(col(UouRecord.bmu_id).in_(SOFIA_BMUS))
        .where(UouRecord.forecast_date >= date_from)
        .group_by(UouRecord.forecast_date)
        .having(func.count() == len(SOFIA_BMUS))
        .order_by(UouRecord.forecast_date)
    )
    return [
        UouResponse(bmu_id=SOFIA_TOTAL_ID, forecast_date=day, output_usable=float(total), publish_time=published)
        for day, total, published in session.exec(statement).all()
    ]
