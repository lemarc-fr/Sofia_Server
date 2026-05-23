"""these are misplaced functions"""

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
