from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool

import app as app_module
from app.db import crud
from app.db.database import get_session
from app.db.schemas import PnCreate, WeatherCreate
from app.utils import BMU_IDS


class _DummyScheduler:
    def start(self):
        return None

    def shutdown(self, wait: bool = False):
        return None

    def get_jobs(self):
        return []


@pytest.fixture(name="client_engine")
def client_engine_fixture(monkeypatch):
    async def _noop_backfill():
        return None

    def _noop_init_db():
        return None

    monkeypatch.setattr(app_module, "run_backfill", _noop_backfill)
    monkeypatch.setattr(app_module, "create_scheduler", lambda: _DummyScheduler())
    monkeypatch.setattr(app_module, "init_db", _noop_init_db)

    fastapi_app = app_module.create_app()
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    from app.db import models  # noqa: F401
    SQLModel.metadata.create_all(engine)

    def _override_get_session():
        with Session(engine) as session:
            yield session

    fastapi_app.dependency_overrides[get_session] = _override_get_session

    with TestClient(fastapi_app) as client:
        yield client, engine


def _iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _seed_sofia_generation(engine, at_time: datetime, base_level: float = 10.0):
    with Session(engine) as session:
        sofia_bmus = [b for b in BMU_IDS if b.startswith("T_SOFOW-")]
        for idx, bmu in enumerate(sofia_bmus):
            crud.upsert_pn(
                session,
                PnCreate(
                    bmu_id=bmu,
                    time_from=at_time,
                    time_to=at_time + timedelta(minutes=30),
                    settlement_period=1,
                    level_mw=base_level + idx,
                    source="pn",
                ),
            )


def _seed_weather(engine, at_time: datetime, wind_120: float = 8.0, wind_180: float = 10.0):
    with Session(engine) as session:
        crud.upsert_weather(
            session,
            WeatherCreate(
                time_from=at_time,
                time_to=at_time + timedelta(hours=1),
                wind_speed_120m=wind_120,
                wind_speed_180m=wind_180,
                source="weather",
            ),
        )


def test_visual_pn_success(client_engine):
    client, engine = client_engine
    t1 = datetime(2026, 5, 23, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 5, 23, 10, 30, tzinfo=timezone.utc)
    _seed_sofia_generation(engine, t1)
    _seed_sofia_generation(engine, t2, base_level=20.0)

    response = client.get("/visual/pn")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text.count("data:image/png;base64,") == 2
    assert "Sofia Wind Farm Generation (PN)" in response.text
    assert "Zoom: last 48 hours" in response.text


def test_visual_pn_too_recent_to_date(client_engine):
    client, engine = client_engine
    latest = datetime(2026, 5, 23, 12, 0, tzinfo=timezone.utc)
    _seed_sofia_generation(engine, latest)
    requested = latest + timedelta(hours=1)

    response = client.get("/visual/pn", params={"to_date": _iso_z(requested)})

    assert response.status_code == 422
    assert "too recent" in response.json()["detail"]


def test_pn_top_production_route(client_engine):
    client, engine = client_engine
    t_all_time_peak = datetime(1990, 1, 1, 0, 0, tzinfo=timezone.utc)
    t_recent = datetime(2026, 5, 23, 12, 0, tzinfo=timezone.utc)
    _seed_sofia_generation(engine, t_all_time_peak, base_level=300.0)
    _seed_sofia_generation(engine, t_recent, base_level=220.0)

    response = client.get("/pn/top-production")

    assert response.status_code == 200
    payload = response.json()
    assert payload["all_time"]["max_mw"] == pytest.approx(1206.0)
    assert payload["all_time"]["max_date"] == "1990-01-01T00:00:00"
    assert payload["last_7_days"]["max_mw"] == pytest.approx(886.0)
    assert payload["last_90_days"]["max_mw"] == pytest.approx(886.0)
    assert payload["last_30_days"]["max_mw"] == pytest.approx(886.0)


def test_visual_all_success(client_engine):
    client, engine = client_engine
    t1 = datetime(2026, 5, 23, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 5, 23, 11, 0, tzinfo=timezone.utc)
    _seed_sofia_generation(engine, t1, base_level=20.0)
    _seed_sofia_generation(engine, t2, base_level=25.0)
    _seed_weather(engine, t1, wind_120=9.0, wind_180=11.0)
    _seed_weather(engine, t2, wind_120=10.0, wind_180=12.0)

    response = client.get("/visual/all")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text.count("data:image/png;base64,") == 2
    assert "Sofia Wind Speed and Production" in response.text
