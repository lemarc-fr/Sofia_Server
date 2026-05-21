from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx
import aiosqlite

from src.database.database import init_remit_db, upsert_remit, DB_PATH
from src.utils import format_iso_z, parse_iso_z, INSIGHTS_BASE, BMU_IDS

log = logging.getLogger(__name__)

_REQUEST_DELAY  = 0.3
_DETAIL_BATCH   = 50   # max messageIds par requête /remit bulk

UnavailabilityType = Literal["Planned", "Unplanned", ""]

# ── Parser ────────────────────────────────────────────────────────────────────

def _parse_remit_detail(rec: dict) -> dict:
    """
    Parse un record tel que retourné par GET /remit ou GET /remit/{id}.
    Champs de référence issus de la vraie réponse Swagger :
      id, mrid, revisionNumber, publishTime, createdTime,
      messageType, messageHeading, eventType, unavailabilityType,
      participantId, assetId, assetType,
      affectedUnit (= BMU), fuelType,
      normalCapacity, availableCapacity, unavailableCapacity,
      eventStatus, eventStartTime, eventEndTime,
      durationUncertainty, cause, relatedInformation,
      outageProfile (list)
    """
    raw_unit = rec.get("affectedUnit") or ""

    return {
        "id":                       int(rec.get("id") or 0),
        "mrid":                     rec.get("mrid") or "",
        "revision_number":          int(rec.get("revisionNumber") or 0),
        "bmu_id": f"T_{raw_unit}" if raw_unit and not raw_unit.startswith("T_") else raw_unit,
        "participant_id":           rec.get("participantId") or "",
        "asset_id":                 rec.get("assetId") or "",
        "asset_type":               rec.get("assetType") or "",
        "unavailability_type":      rec.get("unavailabilityType") or "",
        "event_type":               rec.get("eventType") or "",
        "message_type":             rec.get("messageType") or "",
        "message_heading":          rec.get("messageHeading") or "",
        "fuel_type":                rec.get("fuelType") or "",
        "normal_capacity_mw":       float(rec.get("normalCapacity")     or 0.0),
        "available_capacity_mw":    float(rec.get("availableCapacity")  or 0.0),
        "unavailable_capacity_mw":  float(rec.get("unavailableCapacity") or 0.0),
        "event_status":             rec.get("eventStatus") or "",
        "event_start_time":         rec.get("eventStartTime") or "",
        "event_end_time":           rec.get("eventEndTime") or None,
        "duration_uncertainty":     rec.get("durationUncertainty") or "",
        "cause":                    rec.get("cause") or "",
        "related_information":      rec.get("relatedInformation") or "",
        "publish_time":             rec.get("publishTime") or "",
        "created_time":             rec.get("createdTime") or "",
        "outage_profile":           json.dumps(rec.get("outageProfile") or []),
        "raw_json":                 json.dumps(rec, default=str),
    }



# ── Fetchers ──────────────────────────────────────────────────────────────────

async def _list_remit_ids(
    client: httpx.AsyncClient,
    *,
    from_dt: datetime,
    to_dt: datetime,
    asset_id: str | None = None,
    unavailability_type: UnavailabilityType = "",
    latest_revision_only: bool = True,
) -> list[dict]:
    """
    GET /remit/list/by-publish/stream
    Retourne [{id, mrid, revisionNumber, publishTime, url}, ...]

    Paramètres OBLIGATOIRES : from, to  (format libre, ex: "2026-05-14T00:00:00Z")
    Filtre asset : assetId  (= T_SOFOW-11, pas bmUnit)
    """
    params: dict = {
        "from":               format_iso_z(from_dt),
        "to":                 format_iso_z(to_dt),
        "latestRevisionOnly": str(latest_revision_only).lower(),
    }
    if asset_id:
        params["assetId"] = asset_id
    if unavailability_type:
        params["unavailabilityType"] = unavailability_type

    resp = await client.get(
        f"{INSIGHTS_BASE}/remit/list/by-publish/stream",
        params=params,
        timeout=60.0,
    )
    resp.raise_for_status()
    return resp.json()  # liste de stubs {id, mrid, ...}


async def _fetch_remit_details_bulk(
    client: httpx.AsyncClient,
    message_ids: list[int],
) -> list[dict]:
    """
    GET /remit?messageId=1&messageId=2&...
    Retourne {"data": [...], "metadata": {...}}
    On traite par batch de _DETAIL_BATCH pour éviter les URLs trop longues.
    """
    all_records: list[dict] = []

    for i in range(0, len(message_ids), _DETAIL_BATCH):
        batch = message_ids[i : i + _DETAIL_BATCH]
        # httpx répète le paramètre automatiquement pour les listes
        resp = await client.get(
            f"{INSIGHTS_BASE}/remit",
            params=[("messageId", mid) for mid in batch],
            timeout=30.0,
        )
        resp.raise_for_status()
        body = resp.json()
        all_records.extend(body.get("data", []))
        await asyncio.sleep(_REQUEST_DELAY)

    return all_records


async def _fetch_window(
    client: httpx.AsyncClient,
    from_dt: datetime,
    to_dt: datetime,
    *,
    asset_ids: list[str] | None = None,
) -> list[dict]:
    """
    Fetch complet sur une fenêtre : discovery IDs → détails bulk.
    Si asset_ids est fourni, on fait une passe par asset (l'API n'accepte
    qu'un seul assetId à la fois sur le /stream).
    Sinon on récupère tout sans filtre d'asset.
    """
    stubs: list[dict] = []

    if asset_ids:
        for aid in asset_ids:
            try:
                s = await _list_remit_ids(client, from_dt=from_dt, to_dt=to_dt, asset_id=aid)
                stubs.extend(s)
                await asyncio.sleep(_REQUEST_DELAY)
            except httpx.HTTPStatusError as exc:
                log.warning("REMIT list error for %s: %s", aid, exc)
    else:
        stubs = await _list_remit_ids(client, from_dt=from_dt, to_dt=to_dt)

    if not stubs:
        return []

    # Dédoublonnage sur id (plusieurs assets peuvent pointer le même message)
    ids = list({s["id"] for s in stubs})
    log.info("REMIT: %d unique IDs found in [%s, %s]", len(ids), from_dt.date(), to_dt.date())

    records = await _fetch_remit_details_bulk(client, ids)
    return [_parse_remit_detail(r) for r in records]


# ── Tâches publiques ──────────────────────────────────────────────────────────

async def fetch_active_remit() -> None:
    """
    Récupère les notifications actives pour nos assets sur les 30 derniers jours.
    Filtre côté client sur event_end > now pour ne garder que les actifs.
    """
    await init_remit_db()
    now   = datetime.now(timezone.utc)
    since = now - timedelta(days=30)

    async with httpx.AsyncClient() as client:
        rows = await _fetch_window(client, since, now, asset_ids=BMU_IDS)

    active = [
        r for r in rows
        if r["event_status"] not in ("Dismissed", "Inactive")
           and (not r["event_end_time"] or parse_iso_z(r["event_end_time"]) > now)
    ]
    await upsert_remit(active)
    log.info("REMIT active: %d stored (/%d fetched)", len(active), len(rows))


async def backfill_remit(start: datetime | None = None) -> None:
    """
    Backfill par fenêtres de 7 jours pour éviter les timeouts.
    """
    await init_remit_db()
    now   = datetime.now(timezone.utc)
    since = start or (now - timedelta(days=90))

    async with httpx.AsyncClient() as client:
        cursor = since
        while cursor < now:
            window_end = min(cursor + timedelta(days=7), now)
            try:
                rows = await _fetch_window(client, cursor, window_end, asset_ids=BMU_IDS)
                await upsert_remit(rows)
                log.info("REMIT backfill %s→%s: %d rows", cursor.date(), window_end.date(), len(rows))
            except Exception as exc:
                log.warning("REMIT backfill skip %s: %r", cursor.date(), exc)
            cursor = window_end
            await asyncio.sleep(_REQUEST_DELAY)

    log.info("REMIT backfill complete")


async def refresh_remit() -> None:
    """Rafraîchit les 48h passées (révisions récentes)."""
    await init_remit_db()
    now   = datetime.now(timezone.utc)
    since = now - timedelta(hours=48)

    async with httpx.AsyncClient() as client:
        try:
            rows = await _fetch_window(client, since, now, asset_ids=BMU_IDS)
            await upsert_remit(rows)
        except Exception as exc:
            log.error("REMIT refresh error: %r", exc)



# ── Test ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    async def _test() -> None:
        now = datetime.now(timezone.utc)

        print("\n=== TEST 1 : list IDs — 7 jours, T_SOFOW-11 ===")
        async with httpx.AsyncClient() as client:
            try:
                stubs = await _list_remit_ids(
                    client,
                    from_dt=now - timedelta(days=7),
                    to_dt=now,
                    asset_id="T_SOFOW-11",
                )
                print(f"  {len(stubs)} stubs")
                if stubs:
                    print(f"  Exemple: {json.dumps(stubs[0], indent=2)}")
            except Exception as e:
                print(f"  ❌ {e}")

        print("\n=== TEST 2 : list IDs — 7 jours, sans filtre asset ===")
        async with httpx.AsyncClient() as client:
            try:
                stubs = await _list_remit_ids(
                    client,
                    from_dt=now - timedelta(days=7),
                    to_dt=now,
                )
                print(f"  {len(stubs)} stubs (tous assets)")

                if stubs:
                    print("\n=== TEST 3 : generation détails batch (5 premiers) ===")
                    ids = [s["id"] for s in stubs[:5]]
                    records = await _fetch_remit_details_bulk(client, ids)
                    print(f"  {len(records)} records détaillés")
                    if records:
                        r = records[0]
                        print(f"  asset={r.get('assetId')}  unit={r.get('affectedUnit')}")
                        print(f"  type={r.get('unavailabilityType')}  status={r.get('eventStatus')}")
                        print(f"  start={r.get('eventStartTime')}  end={r.get('eventEndTime')}")
                        print(f"  avail={r.get('availableCapacity')}MW / normal={r.get('normalCapacity')}MW")
            except Exception as e:
                print(f"  ❌ {e}")

        print("\n=== TEST 4 : fetch_active_remit pour nos BMUs ===")
        try:
            await fetch_active_remit()
            print("  OK — voir les logs ci-dessus")
        except Exception as e:
            print(f"  ❌ {e}")

    asyncio.run(_test())