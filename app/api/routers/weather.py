from datetime import datetime

from fastapi import APIRouter, Query

from app.api.deps import SessionDep
from app.db import crud
from app.db.schemas import WeatherDateRange, WeatherLatestTimestamp, WeatherResponse

router = APIRouter(prefix="/weather", tags=["Weather"])


@router.get("/date-range", response_model=WeatherDateRange)
def weather_date_range(session: SessionDep):
    return crud.get_weather_date_range(session)


@router.get("/latest", response_model=WeatherLatestTimestamp)
def weather_latest(session: SessionDep):
    return crud.get_latest_weather_timestamp(session)


@router.get("", response_model=list[WeatherResponse])
def get_weather(
    session: SessionDep,
    time_from: datetime = Query(...),
    time_to: datetime = Query(...),
):
    records = crud.get_weather_records(session, time_from, time_to)
    return [WeatherResponse.model_validate(r) for r in records]
