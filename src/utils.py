from __future__ import annotations

from datetime import datetime, timedelta, timezone
import zoneinfo

def format_iso_z(dt: datetime) -> str:
    """Formatte un datetime en ISO 8601 avec le suffixe Z pour UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec='seconds').replace("+00:00", "Z")

def parse_iso_z(s: str) -> datetime | None:
    """Parse une chaîne ISO 8601, en gérant le suffixe Z. Retourne un objet aware (UTC par défaut)."""
    if not s:
        return None
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

# ── Shared constants ──────────────────────────────────────────────────────────

INSIGHTS_BASE = "https://data.elexon.co.uk/bmrs/api/v1"

BMU_IDS: list[str] = [
    "T_SOFOW-11",
    "T_SOFOW-12",
    "T_SOFOW-21",
    "T_SOFOW-22",
    "T_HEYM11",
]

# B1610 is only available after ~5 business days (settlement lag).
# PN is used for recent data.
INSIGHTS_LAG_DAYS = 7

_UK_TZ = zoneinfo.ZoneInfo("Europe/London")


# ── Settlement helpers ────────────────────────────────────────────────────────

def settlement_period(dt: datetime) -> int:
    """
    Convert a UTC datetime to a GB electricity market Settlement Period (1-50).

    Settlement periods are based on UK local time (GMT/BST).
    Each period is 30 minutes. Period 1 starts at 00:00 local time.

    On a normal day  : 48 periods
    On long day      : 50 periods (clocks go back, extra hour)
    On short day     : 46 periods (clocks go forward, missing hour)
    """
    dt_local = dt.astimezone(_UK_TZ)
    minutes_since_midnight = dt_local.hour * 60 + (dt_local.minute // 30) * 30
    return (minutes_since_midnight // 30) + 1


def settlement_date(dt: datetime) -> str:
    """
    Return the GB settlement date string (YYYY-MM-DD) for a given UTC datetime.

    The settlement date is the *local UK date* at the start of the settlement
    period, not the UTC date.  For example, SP 1 on 2026-05-17 begins at
    2026-05-16T23:00Z (BST = UTC+1), so the correct settlementDate is
    '2026-05-17', not '2026-05-16'.
    """
    return dt.astimezone(_UK_TZ).strftime("%Y-%m-%d")


def periods_in_day(dt: datetime) -> int:
    """
    Return the number of settlement periods in the UK settlement day that
    contains *dt* (46 on spring-forward day, 48 normally, 50 on fall-back day).
    """
    dt_local = dt.astimezone(_UK_TZ)
    midnight_start = datetime(
        dt_local.year, dt_local.month, dt_local.day,
        tzinfo=_UK_TZ,
    )
    midnight_end = midnight_start + timedelta(days=1)
    minutes = int((midnight_end - midnight_start).total_seconds() / 60)
    return minutes // 30  # 46, 48, or 50