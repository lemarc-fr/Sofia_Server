"""Tests rapides de la couche DB (pytest).

Utilise une DB SQLite en mémoire — aucun fichier créé sur disque.
"""

import pytest
from datetime import datetime, timedelta, timezone
from sqlmodel import Session, SQLModel, create_engine

# Patch DB_PATH avant import du reste
import app.utils as _config
_config.DB_PATH = ":memory:"

from app.db import crud
from app.db.models import PnRecord, RemitRecord
from app.db.schemas import PnCreate, RemitCreate


@pytest.fixture(name="session")
def session_fixture():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    import app.db.models  # noqa: F401 — enregistre les modèles
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


# ---------------------------------------------------------------------------
# PN tests
# ---------------------------------------------------------------------------

def _pn(bmu_id="T_SOFOW-22", sp=43, level=0.0) -> PnCreate:
    return PnCreate(
        bmu_id=bmu_id,
        time_from=datetime(2026, 5, 23, 20, 0, tzinfo=timezone.utc),
        time_to=datetime(2026, 5, 23, 20, 30, tzinfo=timezone.utc),
        settlement_period=sp,
        level_mw=level,
        source="pn",
    )


def test_upsert_pn_insert(session):
    r = crud.upsert_pn(session, _pn())
    assert r.bmu_id == "T_SOFOW-22"
    assert r.settlement_period == 43


def test_upsert_pn_update(session):
    crud.upsert_pn(session, _pn(level=0.0))
    updated = crud.upsert_pn(session, _pn(level=99.9))
    assert updated.level_mw == 99.9


def test_pn_date_range(session):
    crud.upsert_pn(session, _pn())
    dr = crud.get_pn_date_range(session)
    assert dr.oldest is not None
    assert dr.latest is not None


def test_get_pn_records(session):
    crud.upsert_pn(session, _pn())
    records = crud.get_pn_records(
        session,
        "T_SOFOW-22",
        datetime(2026, 5, 23, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 5, 24, 0, 0, tzinfo=timezone.utc),
    )
    assert len(records) == 1


def test_latest_settlement_period(session):
    crud.upsert_pn(session, _pn(sp=43))
    lsp = crud.get_latest_settlement_period(session, "T_SOFOW-22")
    assert lsp.settlement_period == 43


def test_get_top_production_windows(session):
    sofia_bmus = [b for b in _config.BMU_IDS if b.startswith("T_SOFOW-")]
    t_all_time_peak = datetime(1990, 1, 1, 0, 0, tzinfo=timezone.utc)
    t_mid = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    t_recent_peak = datetime(2026, 5, 23, 20, 0, tzinfo=timezone.utc)

    def _seed_snapshot(at_time: datetime, base_mw: float):
        for idx, bmu in enumerate(sofia_bmus):
            crud.upsert_pn(
                session,
                PnCreate(
                    bmu_id=bmu,
                    time_from=at_time,
                    time_to=at_time + timedelta(minutes=30),
                    settlement_period=1,
                    level_mw=base_mw + idx,
                    source="pn",
                ),
            )

    _seed_snapshot(t_all_time_peak, 300.0)
    _seed_snapshot(t_mid, 150.0)
    _seed_snapshot(t_recent_peak, 220.0)

    result = crud.get_top_production_windows(session, sofia_bmus)

    assert result.all_time.max_date == t_all_time_peak.replace(tzinfo=None)
    assert result.all_time.max_mw == pytest.approx(1206.0)
    assert result.last_30_years.max_date == t_recent_peak.replace(tzinfo=None)
    assert result.last_30_years.max_mw == pytest.approx(886.0)
    assert result.last_90_days.max_date == t_recent_peak.replace(tzinfo=None)
    assert result.last_90_days.max_mw == pytest.approx(886.0)
    assert result.last_7_days.max_date == t_recent_peak.replace(tzinfo=None)
    assert result.last_7_days.max_mw == pytest.approx(886.0)


def test_invalid_bmu_id():
    with pytest.raises(Exception):
        PnCreate(
            bmu_id="T_INVALID",
            time_from=datetime(2026, 5, 23, 20, 0, tzinfo=timezone.utc),
            time_to=datetime(2026, 5, 23, 20, 30, tzinfo=timezone.utc),
            settlement_period=1,
            level_mw=0.0,
        )


# ---------------------------------------------------------------------------
# REMIT tests
# ---------------------------------------------------------------------------

def _remit(remit_id=890301, revision=2, status="Active") -> RemitCreate:
    return RemitCreate(
        id=remit_id,
        mrid="48X000000000022A-ELXP-RMT-00148121",
        revision_number=revision,
        bmu_id="T_HEYM11",
        participant_id="BEGL001",
        asset_id="T_HEYM11",
        event_status=status,
        event_start_time=datetime(2027, 8, 28, 22, 0, tzinfo=timezone.utc),
        event_end_time=datetime(2027, 11, 21, 8, 30, tzinfo=timezone.utc),
        normal_capacity_mw=610.0,
        available_capacity_mw=498.0,
        unavailable_capacity_mw=112.0,
        publish_time=datetime(2026, 5, 15, 13, 37, 52, tzinfo=timezone.utc),
        created_time=datetime(2026, 5, 15, 13, 36, 45, tzinfo=timezone.utc),
    )


def test_insert_remit(session):
    r = crud.insert_remit(session, _remit())
    assert r.id == 890301


def test_insert_remit_revision_update(session):
    crud.insert_remit(session, _remit(revision=1))
    updated = crud.insert_remit(session, _remit(revision=3, status="Dismissed"))
    assert updated.event_status == "Dismissed"
    assert updated.revision_number == 3


def test_insert_remit_older_revision_ignored(session):
    crud.insert_remit(session, _remit(revision=5, status="Dismissed"))
    result = crud.insert_remit(session, _remit(revision=2, status="Active"))
    # La révision plus ancienne ne doit pas écraser
    assert result.event_status == "Dismissed"


def test_get_active_remits(session):
    crud.insert_remit(session, _remit(status="Active"))
    active = crud.get_active_remits(session, "T_HEYM11")
    assert len(active) == 1


def test_list_remits(session):
    crud.insert_remit(session, _remit())
    all_remits = crud.list_remits(session)
    assert len(all_remits) == 1


def test_get_remit_by_id(session):
    crud.insert_remit(session, _remit())
    r = crud.get_remit_by_id(session, 890301)
    assert r is not None
    assert r.mrid == "48X000000000022A-ELXP-RMT-00148121"