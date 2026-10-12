import asyncio
import json
import logging
from datetime import datetime, timezone
import httpx

from app.fetch.stream import fetch_stream, london_day_start
from app.utils import BMU_IDS, BACKFILL_START_DEFAULT, HALF_HOUR, as_utc, period_start, settlement_period

logger = logging.getLogger(__name__)

def _level(value, fallback) -> float:
    return float(value if value is not None else fallback)

def _parse_pn(data: list[dict], since: datetime) -> list[dict]:
    """Une valeur par (BMU, settlement period) : la moyenne des segments du SP.

    Un PN est une courbe par segments [timeFrom, timeTo] allant de levelFrom à
    levelTo. Le plus souvent il y a un seul segment plat de 30 min, mais un SP
    peut en contenir plusieurs (ex. 16:30-16:34 puis 16:34-17:00) : on garde la
    moyenne pondérée par la durée, comparable au B1610 (énergie du SP).

    Les SP qui commencent avant `since` sont ignorés : Elexon renvoie aussi le
    segment qui touche la borne `from`, qui ne représente qu'une partie de son SP.
    """
    since = period_start(as_utc(since))
    segments = {}
    for rec in data:
        bmu = rec.get("bmUnit", "")
        if bmu not in BMU_IDS:
            continue
        # Les tranches de fetch_stream se chevauchent à leurs bornes : un même
        # segment peut arriver deux fois.
        segments[(bmu, rec["timeFrom"], rec["timeTo"])] = rec

    sums: dict[tuple[str, datetime], list[float]] = {}
    for (bmu, time_from, time_to), rec in segments.items():
        start = datetime.fromisoformat(time_from.replace("Z", "+00:00"))
        end = datetime.fromisoformat(time_to.replace("Z", "+00:00"))
        period = period_start(start)
        if period < since:
            continue
        level_from = _level(rec.get("levelFrom"), rec.get("levelTo"))
        level_to = _level(rec.get("levelTo"), level_from)
        seconds = (end - start).total_seconds()
        acc = sums.setdefault((bmu, period), [0.0, 0.0, level_to])
        acc[0] += (level_from + level_to) / 2 * seconds
        acc[1] += seconds
        acc[2] = level_to

    slots: list[dict] = []
    for (bmu, period), (energy, seconds, last_level) in sums.items():
        slots.append({
            "bmu_id":    bmu,
            "time_from": period,
            "time_to":   period + HALF_HOUR,
            "settlement_period": settlement_period(period),
            "level_mw":  energy / seconds if seconds > 0 else last_level,
            "source":    "pn",
        })
    return slots


# ── Fetchers ──────────────────────────────────────────────────────────────────

async def fetch_pn(
        client: httpx.AsyncClient,
        time_from: datetime,
        time_to: datetime,
) -> list[dict]:
    """PN de tous les BMU entre time_from et time_to (UTC), via /stream.

    time_to peut être dans le futur : Elexon renvoie les PN déjà publiés.
    """
    data = await fetch_stream(client, "PN", time_from, time_to)
    logger.debug("[pn] %s -> %s : %d lignes", time_from, time_to, len(data))
    return _parse_pn(data, since=time_from)

async def fetch_pn_backfill(
        client: httpx.AsyncClient,
        dateTo: datetime,
        dateFrom: datetime = BACKFILL_START_DEFAULT,
) -> list[dict]:
    slots = await fetch_pn(client, london_day_start(dateFrom), dateTo)
    slots.sort(key=lambda x: x["bmu_id"])
    slots.sort(key=lambda x: x["time_from"])
    return slots

if __name__ == "__main__":
    import httpx

    async def main():
        date = datetime(2026, 5, 23, tzinfo=timezone.utc)

        async with httpx.AsyncClient() as client:
            slots = await fetch_pn_backfill(client, date)
        print(json.dumps(slots[-1], indent=2))

    asyncio.run(main())
