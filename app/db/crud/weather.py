"""CRUD operations for the `weather` table."""

from datetime import datetime
from typing import Optional

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select, func, col

from app.db.models import WeatherRecord
from app.db.schemas import WeatherCreate, WeatherDateRange, WeatherLatestTimestamp


def upsert_weather(session: Session, data: WeatherCreate) -> WeatherRecord:
    existing = session.get(WeatherRecord, data.time_from)

    if existing:
        existing.time_to = data.time_to
        existing.wind_speed = data.wind_speed
        existing.source = data.source
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return existing

    record = WeatherRecord(**data.model_dump())
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def upsert_weather_bulk(session: Session, records: list[WeatherCreate]) -> int:
    """Upsert en lot : un INSERT … ON CONFLICT DO UPDATE (executemany) et un seul commit.

    Retourne le nombre d'enregistrements traités.
    """
    if not records:
        return 0
    table = WeatherRecord.__table__
    stmt = sqlite_insert(table)
    stmt = stmt.on_conflict_do_update(
        index_elements=[table.c.time_from],
        set_={name: stmt.excluded[name] for name in ("time_to", "wind_speed", "source")},
    )
    session.exec(stmt, params=[r.model_dump() for r in records])
    session.commit()
    return len(records)


def get_weather_date_range(session: Session) -> WeatherDateRange:
    result = session.exec(
        select(
            func.min(col(WeatherRecord.time_from)),
            func.max(col(WeatherRecord.time_from)),
        )
    ).one()
    oldest, latest = result
    return WeatherDateRange(oldest=oldest, latest=latest)


def get_weather_records(
    session: Session,
    time_from: datetime,
    time_to: datetime,
) -> list[WeatherRecord]:
    statement = (
        select(WeatherRecord)
        .where(WeatherRecord.time_from >= time_from)
        .where(WeatherRecord.time_from < time_to)
        .order_by(col(WeatherRecord.time_from))
    )
    return list(session.exec(statement).all())


def get_latest_weather_time(session: Session) -> Optional[datetime]:
    statement = select(func.max(col(WeatherRecord.time_from)))
    return session.exec(statement).one()


def get_wind_series(
    session: Session,
    time_from: datetime,
    time_to: datetime,
) -> list[dict]:
    statement = (
        select(
            WeatherRecord.time_from,
            WeatherRecord.wind_speed,
        )
        .where(WeatherRecord.time_from >= time_from)
        .where(WeatherRecord.time_from <= time_to)
        .order_by(col(WeatherRecord.time_from))
    )
    rows = session.exec(statement).all()
    return [{"time_from": ts, "wind_speed": float(speed or 0.0)} for ts, speed in rows]


def get_latest_weather_timestamp(session: Session) -> WeatherLatestTimestamp:
    return WeatherLatestTimestamp(time_from=get_latest_weather_time(session))
