"""Fonctionnement sur Vercel : collecte planifiée, cache du CDN, transfert SQLite → Postgres."""

import asyncio
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from app import scheduler, serverless
from app.api.routers.pn import router as pn_router
from app.db import crud
from app.db.database import SCHEMA_VERSION, get_session
from app.db.models import AgwsRecord, PnRecord, PnTotalRecord, RemitRecord, UouRecord
from app.db.schemas import AgwsCreate, B1610Create, MelCreate, PnCreate, RemitCreate, UouCreate, WeatherCreate
from app.db.transfer import transfer
from app.quality import build_report
from app.utils import BMU_IDS, SOFIA_BMUS

T0 = datetime(2026, 5, 23, 10, 0, tzinfo=timezone.utc)


def _pn(at=T0, level=10.0, bmus=SOFIA_BMUS):
    return [PnCreate(bmu_id=b, time_from=at, level_mw=level) for b in bmus]


@pytest.fixture
def client(db_engine, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "s3cret-for-tests-only")
    app = FastAPI()
    app.include_router(pn_router)
    serverless.install(app)

    def _session():
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[get_session] = _session
    with TestClient(app, follow_redirects=False) as test_client:
        yield test_client


# ── Cache du CDN ─────────────────────────────────────────────────────────────

def test_exact_times_redirect_to_a_cacheable_url(client):
    response = client.get("/pn/total?time_from=2026-04-01T00:00:00Z&time_to=2026-05-23T10:12:34.567Z")
    assert response.status_code == 307
    assert response.headers["location"] == (
        "/pn/total?time_from=2026-04-01T00%3A00%3A00Z&time_to=2026-05-23T10%3A30%3A00Z")
    assert "vercel-cdn-cache-control" not in response.headers

    final = client.get(response.headers["location"])
    assert final.status_code == 200
    assert final.headers["vercel-cdn-cache-control"] == "public, max-age=1800"


@pytest.mark.parametrize("seconds", [0, 1, 1799, 1800, 1801, 3599])
def test_rounded_bounds_select_the_same_rows(db_engine, client, seconds):
    with Session(db_engine) as session:
        for i in range(-3, 5):
            crud.upsert_pn_bulk(session, _pn(T0 + i * timedelta(minutes=30), level=i))
        low, high = T0 - timedelta(hours=1) + timedelta(seconds=seconds), T0 + timedelta(seconds=seconds)
        expected = [r.level_mw for r in crud.get_pn_totals(session, low, high)]

    params = {"time_from": low.isoformat(), "time_to": high.isoformat()}
    response = client.get("/pn/total", params=params, follow_redirects=True)
    assert [r["level_mw"] for r in response.json()] == expected
    assert expected


def test_errors_are_not_cached(client):
    for path in ("/pn/UNKNOWN?time_from=2026-04-01T00:00:00Z&time_to=2026-05-01T00:00:00Z", "/pn/total?time_from=x&time_to=y"):
        response = client.get(path)
        assert response.status_code in (400, 422)
        assert "vercel-cdn-cache-control" not in response.headers


# ── Collecte ─────────────────────────────────────────────────────────────────

def test_collect_requires_the_secret(client, monkeypatch):
    async def fake():
        return {"pn": 3}

    monkeypatch.setattr(serverless, "collect", fake)
    assert client.get("/internal/collect").status_code == 401
    assert client.get("/internal/collect", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = client.get("/internal/collect", headers={"Authorization": "Bearer s3cret-for-tests-only"})
    assert ok.status_code == 200 and ok.json()["saved"] == {"pn": 3}

    monkeypatch.delenv("CRON_SECRET")
    assert client.get("/internal/collect", headers={"Authorization": "Bearer "}).status_code == 401


def _stub_jobs(monkeypatch, calls, failing=()):
    def stub(name, result):
        async def job(*args):
            calls.append(name)
            if name in failing:
                raise RuntimeError(name)
            return result
        monkeypatch.setattr(scheduler, name, job)

    for name in ("fetch_next_pn", "fetch_next_b1610"):
        stub(name, [1, 2])
    for name in ("fetch_next_mel", "catch_up_agws", "refresh_remit", "refresh_weather", "refresh_uou", "resync_b1610"):
        stub(name, 2)


def test_collect_runs_hourly_jobs_in_the_first_half_hour_only(monkeypatch):
    calls = []
    _stub_jobs(monkeypatch, calls)
    # Plan gratuit : jusqu'à 15 min après :00 et :30
    for minute in (30, 45):
        asyncio.run(scheduler.collect(datetime(2026, 12, 25, 10, minute, tzinfo=timezone.utc)))
        assert calls == ["fetch_next_pn", "fetch_next_mel", "catch_up_agws"]
        calls.clear()
    for minute in (0, 15):
        saved = asyncio.run(scheduler.collect(datetime(2026, 12, 25, 10, minute, tzinfo=timezone.utc)))
        assert set(saved) == {"pn", "mel", "agws", "b1610", "remit", "weather", "uou2t14d"}
        assert "fetch_next_b1610" in calls and "resync_b1610" not in calls
        calls.clear()

    asyncio.run(scheduler.collect(datetime(2026, 12, 27, 3, 5, tzinfo=timezone.utc)))  # dimanche
    assert "resync_b1610" in calls and "fetch_next_b1610" not in calls


def test_a_failing_dataset_does_not_stop_the_others(monkeypatch, client):
    calls = []
    _stub_jobs(monkeypatch, calls, failing=("fetch_next_mel",))
    response = client.get("/internal/collect", headers={"Authorization": "Bearer s3cret-for-tests-only"})
    assert response.status_code == 500
    assert response.json()["failed"] == ["mel"]
    assert response.json()["saved"]["pn"] == 2 and "catch_up_agws" in calls


# ── Écritures (SQLite et Postgres) ───────────────────────────────────────────

def test_bulk_upsert_updates_values_and_totals(db_engine):
    with Session(db_engine) as session:
        crud.upsert_pn_bulk(session, _pn(level=10.0))
        # Doublon dans un même lot (jonction de deux tranches Elexon) : la dernière valeur gagne
        crud.upsert_pn_bulk(session, _pn(level=11.0) + _pn(level=20.0))
        assert {r.level_mw for r in session.exec(select(PnRecord))} == {20.0}
        total = session.exec(select(PnTotalRecord)).one()
        assert (total.level_mw, total.units, total.time_from) == (80.0, 4, T0.replace(tzinfo=None))


def test_timezones_are_stored_as_utc(db_engine):
    paris = timezone(timedelta(hours=2))
    with Session(db_engine) as session:
        crud.upsert_pn_bulk(session, _pn(T0.astimezone(paris)))
        assert {r.time_from for r in session.exec(select(PnRecord))} == {T0.replace(tzinfo=None)}


def test_older_publications_are_ignored(db_engine):
    def agws(quantity, publish):
        return [AgwsCreate(time_from=T0, psr_type="Solar", quantity=quantity, publish_time=publish)]

    with Session(db_engine) as session:
        crud.upsert_agws_bulk(session, agws(5.0, T0))
        crud.upsert_agws_bulk(session, agws(1.0, T0 - timedelta(hours=1)))
        assert session.exec(select(AgwsRecord)).one().quantity == 5.0
        crud.upsert_agws_bulk(session, agws(7.0, T0 + timedelta(hours=1)))
        session.expire_all()
        assert session.exec(select(AgwsRecord)).one().quantity == 7.0


def test_long_remit_text_and_missing_dates(db_engine):
    def remit(mrid, **fields):
        return RemitCreate(id=len(mrid), mrid=mrid, bmu_id=BMU_IDS[0], event_status="Active", **fields)

    with Session(db_engine) as session:
        crud.insert_remit(session, remit("a", cause="x" * 5000, publish_time=T0))
        crud.insert_remit(session, remit("bb"))  # sans date de publication : en dernier
        crud.insert_remit(session, remit("ccc", publish_time=T0 + timedelta(hours=1)))
        assert [r.mrid for r in crud.list_remits(session)] == ["ccc", "a", "bb"]


def _seed_everything(session):
    for i in range(6):
        at = T0 + i * timedelta(minutes=30)
        crud.upsert_pn_bulk(session, _pn(at, level=100.0 + i, bmus=BMU_IDS))
        crud.upsert_mel_bulk(session, [MelCreate(bmu_id=b, time_from=at, level_mw=300.0) for b in BMU_IDS])
        crud.upsert_b1610_bulk(session, [B1610Create(bmu_id=b, time_from=at, quantity=50.1 + i) for b in BMU_IDS])
        crud.upsert_agws_bulk(session, [AgwsCreate(time_from=at, psr_type="Wind Offshore", quantity=9000.5, publish_time=at)])
    crud.upsert_weather_bulk(session, [WeatherCreate(time_from=T0 + timedelta(hours=i), wind_speed=30.2) for i in range(3)])
    crud.upsert_uou_bulk(session, [UouCreate(bmu_id=b, forecast_date=date(2026, 5, 25), output_usable=300.0, publish_time=T0) for b in SOFIA_BMUS])
    crud.insert_remit(session, RemitCreate(id=1, mrid="m", bmu_id=BMU_IDS[0], event_status="Active", event_start_time=T0, publish_time=T0))


def test_quality_report(db_engine):
    with Session(db_engine) as session:
        _seed_everything(session)
        report = build_report(session, now=T0 + timedelta(hours=3))
    assert not [a for a in report["anomalies"] if a["kind"] in ("total_mismatch", "partial_sum", "misaligned")]
    assert {s["rows"] for s in report["series"] if s["dataset"] == "pn"} == {6}
    assert not report["gaps"]


def test_transfer_from_sqlite(db_engine, tmp_path):
    path = tmp_path / "sofia.db"
    source = create_engine(f"sqlite:///{path.as_posix()}")
    SQLModel.metadata.create_all(source)
    with Session(source) as session:
        _seed_everything(session)
        session.connection().exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
        session.commit()

    first = transfer(path, db_engine)
    assert first["pn"] == 30 and first["pn_total"] == 6 and first["remit"] == 1
    assert transfer(path, db_engine) == first  # relançable

    with Session(source) as src, Session(db_engine) as dst:
        for model in (PnRecord, PnTotalRecord, AgwsRecord, UouRecord, RemitRecord):
            keys = list(model.__table__.primary_key.columns)
            rows = [[r.model_dump() for r in s.exec(select(model).order_by(*keys))] for s in (src, dst)]
            assert rows[0] == rows[1]
    source.dispose()


def test_transfer_refuses_an_old_schema(db_engine, tmp_path):
    path = tmp_path / "old.db"
    create_engine(f"sqlite:///{path.as_posix()}").connect().exec_driver_sql("PRAGMA user_version = 2")
    with pytest.raises(RuntimeError, match="schema version 2"):
        transfer(path, db_engine)
