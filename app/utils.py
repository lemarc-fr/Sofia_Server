from __future__ import annotations

import os
from datetime import datetime, time, timedelta, timezone
import zoneinfo
from typing import Literal

BACKFILL_START_DEFAULT = datetime(2026, 4, 1, tzinfo=timezone.utc)
INSIGHTS_BASE = "https://data.elexon.co.uk/bmrs/api/v1"

BMU_IDS: list[str] = [
    "T_SOFOW-11",
    "T_SOFOW-12",
    "T_SOFOW-21",
    "T_SOFOW-22",
    "T_HEYM11",
]

# Les quatre unités du parc ; leur somme est stockée dans pn_total / b1610_total.
SOFIA_BMUS: list[str] = [b for b in BMU_IDS if b.startswith("T_SOFOW-")]
SOFIA_TOTAL_ID = "SOFIA_TOTAL"

BmuId = Literal[
    "T_SOFOW-11",
    "T_SOFOW-12",
    "T_SOFOW-21",
    "T_SOFOW-22",
    "T_HEYM11",
]

_UK_TZ = zoneinfo.ZoneInfo("Europe/London")
DB_PATH = "sofia.db"

# Sur Vercel (index.py) : ni disque ni processus permanent. La base est Postgres (DATABASE_URL)
# et la collecte passe par /internal/collect au lieu d'APScheduler.
SERVERLESS = os.environ.get("SOFIA_SERVERLESS") == "1"
DATABASE_URL = os.environ.get("DATABASE_URL", "")

HALF_HOUR = timedelta(minutes=30)


def as_utc(dt: datetime) -> datetime:
    """Datetime aware en UTC ; un datetime naïf (base, API) est considéré comme UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_naive(dt: datetime) -> datetime:
    """Datetime naïf en UTC, comme les dates stockées en base.

    SQLite compare les dates comme du texte et ignore le fuseau : une borne
    « 02:00+02:00 » serait lue comme 02:00 UTC si on ne la convertissait pas.
    """
    return as_utc(dt).replace(tzinfo=None)


def period_start(dt: datetime) -> datetime:
    """Début de la demi-heure contenant `dt` (les SP sont alignés sur :00 et :30 UTC)."""
    return dt.replace(minute=dt.minute - dt.minute % 30, second=0, microsecond=0)


def settlement_period(time_from: datetime) -> int:
    """Numéro (1-50) du settlement period qui commence à `time_from`.

    Les SP sont numérotés depuis minuit Europe/London : en heure d'été le SP 1
    commence à 23:00 UTC la veille, et les jours de changement d'heure comptent
    46 ou 50 SP.
    """
    utc = as_utc(time_from)
    midnight = datetime.combine(utc.astimezone(_UK_TZ).date(), time(), _UK_TZ)
    return (utc - midnight) // HALF_HOUR + 1
