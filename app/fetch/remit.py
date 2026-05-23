from __future__ import annotations
"""
{
    "id": 890301,
    "mrid": "48X000000000022A-ELXP-RMT-00148121",
    "revision_number": 2,
    "bmu_id": "T_HEYM11",
    "participant_id": "BEGL001",
    "asset_id": "T_HEYM11",
    "asset_type": "",
    "unavailability_type": "Planned",
    "event_type": "Production unavailability",
    "message_type": "UnavailabilitiesOfElectricityFacilities",
    "message_heading": "REMIT Event ID 51367",
    "fuel_type": "Nuclear",
    "normal_capacity_mw": 610.0,
    "available_capacity_mw": 498.0,
    "unavailable_capacity_mw": 112.0,
    "event_status": "Active",
    "event_start_time": "2027-08-28T22:00:00Z",
    "event_end_time": "2027-11-21T08:30:00Z",
    "duration_uncertainty": "",
    "cause": "Operational",
    "related_information": "51367 : De-load for operational reasons",
    "publish_time": "2026-05-15T13:37:52Z",
    "created_time": "2026-05-15T13:36:45Z",
    "outage_profile": "[{\"startTime\": \"2027-08-28T22:00:00Z\", \"endTime\": \"2027-11-21T08:30:00Z\", \"capacity\": 498.0}]",
    "raw_json": "{\"id\": 890301, \"dataset\": \"REMIT\", \"mrid\": \"48X000000000022A-ELXP-RMT-00148121\", \"revisionNumber\": 2, \"publishTime\": \"2026-05-15T13:37:52Z\", \"createdTime\": \"2026-05-15T13:36:45Z\", \"messageType\": \"UnavailabilitiesOfElectricityFacilities\", \"messageHeading\": \"REMIT Event ID 51367\", \"eventType\": \"Production unavailability\", \"unavailabilityType\": \"Planned\", \"participantId\": \"BEGL001\", \"registrationCode\": \"48X000000000022A\", \"assetId\": \"T_HEYM11\", \"affectedUnit\": \"T_HEYM11\", \"affectedUnitEIC\": \"48W000000HEYM11C\", \"affectedArea\": \"N\", \"biddingZone\": \"10YGB----------A\", \"fuelType\": \"Nuclear\", \"normalCapacity\": 610.0, \"availableCapacity\": 498.0, \"unavailableCapacity\": 112.0, \"eventStatus\": \"Active\", \"eventStartTime\": \"2027-08-28T22:00:00Z\", \"eventEndTime\": \"2027-11-21T08:30:00Z\", \"cause\": \"Operational\", \"relatedInformation\": \"51367 : De-load for operational reasons\", \"outageProfile\": [{\"startTime\": \"2027-08-28T22:00:00Z\", \"endTime\": \"2027-11-21T08:30:00Z\", \"capacity\": 498.0}]}"
  }
"""
import asyncio
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from typing import Literal

import httpx

from app.utils import  INSIGHTS_BASE, BMU_IDS

log = logging.getLogger(__name__)

_REQUEST_DELAY  = 0.3
_DETAIL_BATCH   = 50   # max messageIds par requête /remit bulk

UnavailabilityType = Literal["Planned", "Unplanned", ""]

MAP_BMU_TO_BMUT = {
    "SOFWO-22": "T_SOFOW-22",
    "SOFWO-21": "T_SOFOW-21",
    "SOFWO-12": "T_SOFOW-12",
    "SOFWO-11": "T_SOFOW-11",
    "HEYM11":   "T_HEYM11",
}
def _parse_remit_detail(rec: dict) -> dict:
    raw_unit = rec.get("affectedUnit") or ""
    return {
        "id":                       int(rec.get("id") or 0),
        "mrid":                     rec.get("mrid") or "",
        "revision_number":          int(rec.get("revisionNumber") or 0),
        "bmu_id":              MAP_BMU_TO_BMUT.get(rec.get("bmuId") or "", rec.get("bmuId") or ""),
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


async def _list_remit_ids(
    client: httpx.AsyncClient,
    *,
    from_dt: datetime,
    to_dt: datetime,
    asset_id: str | None = None,
    unavailability_type: UnavailabilityType = "",
    latest_revision_only: bool = True,
) -> list[dict]:
    params: dict = {
        "from":               from_dt,
        "to":                 to_dt,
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
    return resp.json()

async def _fetch_remit_details_bulk(
    client: httpx.AsyncClient,
    message_ids: list[int],
) -> list[dict]:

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
    ids = list({s["id"] for s in stubs})
    log.info("REMIT: %d unique IDs found in [%s, %s]", len(ids), from_dt.date(), to_dt.date())
    records = await _fetch_remit_details_bulk(client, ids)
    return [_parse_remit_detail(r) for r in records]

async def fetch_active_remit() -> list[dict]:
    """
    Récupère les notifications actives pour nos assets sur les 30 derniers jours.
    Filtre côté client sur event_end > now pour ne garder que les actifs.
    """
    now   = datetime.now(timezone.utc)
    since = now - timedelta(days=30)

    async with httpx.AsyncClient() as client:
        rows = await _fetch_window(client, since, now, asset_ids=BMU_IDS)

    active = [
        r for r in rows
        if r["event_status"] not in ("Dismissed", "Inactive")
           and (not r["event_end_time"] or r["event_end_time"] > now.strftime("%Y-%m-%d"))
    ]
    log.info("REMIT active: %d stored (/%d fetched)", len(active), len(rows))
    return active

# ── Test ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    async def _test() -> None:
        a = None
        try:
            a = await fetch_active_remit()
        except Exception as e:
            print(f"  ❌ {e}")
        a.sort(key=lambda r: r["event_start_time"])
        json.dump(a, sys.stdout, indent=2, ensure_ascii=False)
    asyncio.run(_test())