"""Contrôle qualité des données : couverture, trous, retards et anomalies.

Utilisé par GET /quality (JSON) et GET /visual/quality (page HTML).
Toutes les dates sont en UTC ; les jours sont des settlement days (Europe/London).
"""

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Optional

from sqlmodel import Session, select

from app.db.models import B1610Record, B1610TotalRecord, PnRecord, PnTotalRecord, RemitRecord, WeatherRecord
from app.utils import BMU_IDS, HALF_HOUR, SOFIA_BMUS, _UK_TZ, as_utc
HOUR = timedelta(hours=1)

# Capacité normale de chaque unité d'après les avis REMIT (12/10/2026) ;
# les 4 unités Sofia font bien 1 400 MW.
UNIT_CAPACITY_MW = {
    "T_SOFOW-11": 336.0,
    "T_SOFOW-12": 350.0,
    "T_SOFOW-21": 406.0,
    "T_SOFOW-22": 308.0,
    "T_HEYM11": 610.0,
}
CAPACITY_TOLERANCE = 1.05       # au-delà de 105 % de la capacité : anomalie
IMPORT_LIMIT_MW = -10.0         # B1610 plus négatif : la BMU consomme (import)
PN_B1610_GAP_MW = 100.0         # écart PN / B1610 par unité
WIND_MAX_KMH = 200.0

# Retard maximal acceptable entre maintenant et la fin du dernier point.
# PN : publié ~1 h à l'avance. B1610 : publié ~6-7 jours après. Vent : prévision.
LAG_LIMITS = {"pn": timedelta(hours=1), "b1610": timedelta(days=10), "weather": timedelta(hours=1)}


@dataclass
class Series:
    dataset: str
    bmu_id: Optional[str]
    step_minutes: int
    first: Optional[datetime]
    last: Optional[datetime]
    rows: int
    expected: int
    missing: int
    lag_hours: Optional[float]
    lag_limit_hours: float
    lag_ok: bool


@dataclass
class Episode:
    """Suite de pas de temps consécutifs présentant le même problème."""
    dataset: str
    bmu_id: Optional[str]
    kind: str
    label: str
    start: datetime
    end: datetime
    periods: int
    detail: str = ""


@dataclass
class _Run:
    start: datetime
    last: datetime
    periods: int = 1
    values: list = field(default_factory=list)


def _episodes(hits, step: timedelta):
    """Regroupe des (instant, valeur) triés en suites consécutives."""
    runs: list[_Run] = []
    for at, value in hits:
        if runs and at - runs[-1].last == step:
            runs[-1].last = at
            runs[-1].periods += 1
            runs[-1].values.append(value)
        else:
            runs.append(_Run(at, at, 1, [value]))
    return runs


@lru_cache(maxsize=None)
def _settlement_day_of_hour(hour: datetime) -> date:
    return as_utc(hour).astimezone(_UK_TZ).date()


def _settlement_day(at: datetime) -> date:
    # Le jour ne change qu'aux heures pleines : une conversion par heure suffit.
    return _settlement_day_of_hour(at.replace(minute=0, second=0, microsecond=0))


def _periods_in_day(day: date, step: timedelta) -> int:
    start = datetime.combine(day, time(), _UK_TZ)
    end = datetime.combine(day + timedelta(days=1), time(), _UK_TZ)
    return int((end - start) / step)


def _load(session: Session):
    """Séries {(dataset, bmu): {time_from naïf UTC: valeur}}.

    SQL brut : ~100 000 lignes, l'ORM serait 20 fois plus lent ici.
    """
    dbapi = session.connection().connection.dbapi_connection

    def rows(sql):
        return dbapi.execute(sql).fetchall()

    def instant(at) -> datetime:
        # SQLite rend le texte stocké, Postgres un datetime
        return at if isinstance(at, datetime) else datetime.fromisoformat(at)

    series = defaultdict(dict)
    for bmu, at, value in rows(f"SELECT bmu_id, time_from, level_mw FROM {PnRecord.__tablename__}"):
        series[("pn", bmu)][instant(at)] = value
    for bmu, at, value in rows(f"SELECT bmu_id, time_from, quantity FROM {B1610Record.__tablename__}"):
        series[("b1610", bmu)][instant(at)] = value * 2  # MWh par demi-heure -> MW moyens
    for at, value in rows(f"SELECT time_from, wind_speed FROM {WeatherRecord.__tablename__}"):
        series[("weather", None)][instant(at)] = value
    for at, value, units in rows(f"SELECT time_from, level_mw, units FROM {PnTotalRecord.__tablename__}"):
        series[("pn_total", None)][instant(at)] = (value, units)
    for at, value, units in rows(f"SELECT time_from, quantity, units FROM {B1610TotalRecord.__tablename__}"):
        series[("b1610_total", None)][instant(at)] = (value * 2, units)
    return series


def build_report(session: Session, now: Optional[datetime] = None) -> dict:
    now = as_utc(now or datetime.now(timezone.utc)).replace(tzinfo=None)
    data = _load(session)
    keys = [("pn", b) for b in BMU_IDS] + [("b1610", b) for b in BMU_IDS] + [("weather", None)]

    summary: list[Series] = []
    gaps: list[Episode] = []
    anomalies: list[Episode] = []

    # ── Couverture, trous et retard de chaque série ─────────────────────────
    for dataset, bmu in keys:
        values = data.get((dataset, bmu), {})
        step = HOUR if dataset == "weather" else HALF_HOUR
        times = sorted(values)
        limit = LAG_LIMITS[dataset]
        if not times:
            summary.append(Series(dataset, bmu, int(step.total_seconds() // 60), None, None, 0, 0, 0,
                                  None, limit.total_seconds() / 3600, False))
            continue
        expected = int((times[-1] - times[0]) / step) + 1
        lag = now - (times[-1] + step)
        summary.append(Series(
            dataset, bmu, int(step.total_seconds() // 60), times[0], times[-1], len(times), expected,
            expected - len(times), round(lag.total_seconds() / 3600, 1), limit.total_seconds() / 3600,
            lag <= limit,
        ))
        for previous, current in zip(times, times[1:]):
            if current - previous > step:
                missing = int((current - previous) / step) - 1
                gaps.append(Episode(dataset, bmu, "gap", "missing data", previous + step, current, missing))

        # Horodatages qui ne tombent pas sur un début de pas de temps
        misaligned = [(t, None) for t in times
                      if t.second or t.microsecond or t.minute % (60 if dataset == "weather" else 30)]
        for run in _episodes(misaligned, step):
            anomalies.append(Episode(dataset, bmu, "misaligned", "timestamp not aligned on a period start",
                                     run.start, run.last + step, run.periods))

    # ── Valeurs hors bornes ─────────────────────────────────────────────────
    for bmu in BMU_IDS:
        capacity = UNIT_CAPACITY_MW[bmu]
        for dataset in ("pn", "b1610"):
            values = data.get((dataset, bmu), {})
            over = [(t, v) for t, v in sorted(values.items()) if v > capacity * CAPACITY_TOLERANCE]
            for run in _episodes(over, HALF_HOUR):
                anomalies.append(Episode(dataset, bmu, "over_capacity", f"above {capacity:.0f} MW capacity",
                                         run.start, run.last + HALF_HOUR, run.periods,
                                         f"max {max(run.values):.1f} MW"))
            low = IMPORT_LIMIT_MW if dataset == "b1610" else 0.0
            under = [(t, v) for t, v in sorted(values.items()) if v < low]
            label = f"import below {IMPORT_LIMIT_MW:.0f} MW" if dataset == "b1610" else "negative PN"
            for run in _episodes(under, HALF_HOUR):
                anomalies.append(Episode(dataset, bmu, "negative", label, run.start, run.last + HALF_HOUR,
                                         run.periods, f"min {min(run.values):.1f} MW"))

        # PN annoncé très différent de la production mesurée
        pn = data.get(("pn", bmu), {})
        b1610 = data.get(("b1610", bmu), {})
        diverging = [(t, pn[t] - b1610[t]) for t in sorted(pn.keys() & b1610.keys())
                     if abs(pn[t] - b1610[t]) > PN_B1610_GAP_MW]
        for run in _episodes(diverging, HALF_HOUR):
            worst = max(run.values, key=abs)
            anomalies.append(Episode("pn/b1610", bmu, "pn_vs_b1610",
                                     f"PN and B1610 differ by more than {PN_B1610_GAP_MW:.0f} MW",
                                     run.start, run.last + HALF_HOUR, run.periods,
                                     f"PN - B1610 up to {worst:+.1f} MW"))

    # ── Somme Sofia partielle : certaines unités présentes, d'autres non ────
    for dataset in ("pn", "b1610"):
        present = defaultdict(set)
        for bmu in SOFIA_BMUS:
            for t in data.get((dataset, bmu), {}):
                present[t].add(bmu)
        partial = [(t, tuple(sorted(set(SOFIA_BMUS) - units)))
                   for t, units in sorted(present.items()) if len(units) < len(SOFIA_BMUS)]
        for run in _episodes(partial, HALF_HOUR):
            missing_units = sorted({u for units in run.values for u in units})
            anomalies.append(Episode(dataset, None, "partial_sum", "Sofia total misses some units",
                                     run.start, run.last + HALF_HOUR, run.periods,
                                     "missing " + ", ".join(missing_units)))

        # La table des sommes doit suivre exactement les unités
        totals = data.get((f"{dataset}_total", None), {})
        wrong = []
        for t, units in sorted(present.items()):
            expected = sum(data[(dataset, bmu)][t] for bmu in units)
            stored = totals.get(t)
            if stored is None or stored[1] != len(units) or abs(stored[0] - expected) > 1e-6:
                wrong.append((t, (expected, stored[0] if stored else None)))
        for run in _episodes(wrong, HALF_HOUR):
            expected, stored = run.values[0]
            anomalies.append(Episode(f"{dataset}_total", None, "total_mismatch",
                                     "stored Sofia total differs from the sum of the units",
                                     run.start, run.last + HALF_HOUR, run.periods,
                                     f"first: sum {expected:.1f} MW, stored {stored if stored is None else round(stored, 1)}"))

    # ── Vent ────────────────────────────────────────────────────────────────
    wind = data.get(("weather", None), {})
    odd = [(t, v) for t, v in sorted(wind.items()) if v < 0 or v > WIND_MAX_KMH]
    for run in _episodes(odd, HOUR):
        anomalies.append(Episode("weather", None, "wind_out_of_range", f"wind outside 0-{WIND_MAX_KMH:.0f} km/h",
                                 run.start, run.last + HOUR, run.periods,
                                 f"{min(run.values):.1f} to {max(run.values):.1f} km/h"))

    # ── REMIT ───────────────────────────────────────────────────────────────
    for r in session.exec(select(RemitRecord)):
        if r.event_status == "Active" and r.event_end_time is not None and r.event_end_time < now:
            anomalies.append(Episode("remit", r.bmu_id, "remit_stale", "notice still Active after its end",
                                     r.event_start_time or r.event_end_time, r.event_end_time, 0, r.mrid))
        caps = (r.normal_capacity_mw, r.available_capacity_mw, r.unavailable_capacity_mw)
        if None not in caps and abs(caps[0] - caps[1] - caps[2]) > 1:
            anomalies.append(Episode("remit", r.bmu_id, "remit_capacity",
                                     "normal != available + unavailable",
                                     r.event_start_time or now, r.event_end_time or now, 0,
                                     f"{r.mrid}: {caps[0]:.0f} != {caps[1]:.0f} + {caps[2]:.0f} MW"))

    # ── Complétude par settlement day (pour la heatmap) ─────────────────────
    first_day = min((s.first for s in summary if s.first), default=now)
    days = []
    day = _settlement_day(first_day)
    while day <= _settlement_day(now):
        days.append(day)
        day += timedelta(days=1)
    daily_rows = []
    for dataset, bmu in keys:
        step = HOUR if dataset == "weather" else HALF_HOUR
        counts = defaultdict(int)
        values = data.get((dataset, bmu), {})
        for t in values:
            counts[_settlement_day(t)] += 1
        last_day = _settlement_day(max(values)) if values else None
        first = _settlement_day(min(values)) if values else None
        completeness = [
            None if last_day is None or d > last_day or d < first
            else round(min(counts[d] / _periods_in_day(d, step), 1.0), 3)
            for d in days
        ]
        daily_rows.append({"dataset": dataset, "bmu_id": bmu, "completeness": completeness})

    anomalies.sort(key=lambda e: (e.dataset, e.bmu_id or "", e.kind, e.start))
    return {
        "generated_at": now,
        "thresholds": {
            "capacity_mw": UNIT_CAPACITY_MW,
            "capacity_tolerance": CAPACITY_TOLERANCE,
            "import_limit_mw": IMPORT_LIMIT_MW,
            "pn_b1610_gap_mw": PN_B1610_GAP_MW,
            "lag_limit_hours": {k: v.total_seconds() / 3600 for k, v in LAG_LIMITS.items()},
        },
        "series": [asdict(s) for s in summary],
        "gaps": [asdict(g) for g in gaps],
        "anomalies": [asdict(a) for a in anomalies],
        "daily": {"days": days, "rows": daily_rows},
    }
