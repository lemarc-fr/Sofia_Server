"""Ce qui remplace, sur Vercel, le processus permanent du Raspberry Pi.

- GET /internal/collect : la collecte, appelée toutes les 30 min par Vercel Schedules (vercel.json) ;
- cache du CDN : les réponses de l'API y restent 30 min, pour réveiller et lire Neon le moins possible.

Sans effet hors de Vercel (app.utils.SERVERLESS).
"""

from datetime import datetime
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.deps import require_cron_secret
from app.scheduler import collect
from app.utils import HALF_HOUR, as_utc, period_start

API_PREFIXES = ("/pn", "/b1610", "/mel", "/uou2t14d", "/agws", "/weather", "/remit", "/quality", "/visual")
# Rapports qui relisent toute la base ou dessinent des graphiques
REPORT_PREFIXES = ("/quality", "/visual")

CACHE_SECONDS = 30 * 60
REPORT_CACHE_SECONDS = 6 * 60 * 60

router = APIRouter(include_in_schema=False)


@router.get("/internal/collect", dependencies=[Depends(require_cron_secret)])
async def run_collection():
    """Répond 500 si un jeu de données a échoué : l'exécution apparaît en erreur dans Vercel."""
    saved = await collect()
    failed = [name for name, count in saved.items() if count is None]
    return JSONResponse({"saved": saved, "failed": failed}, status_code=500 if failed else 200)


def _matches(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixes)


def _round_up(value: str) -> str:
    """Instant arrondi à la demi-heure suivante, ou la valeur telle quelle si elle est illisible."""
    try:
        at = as_utc(datetime.fromisoformat(value))
        start = period_start(at)
        return (start if start == at else start + HALF_HOUR).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, OverflowError):
        return value


def canonical_url(request: Request) -> Optional[str]:
    """URL équivalente aux bornes arrondies, ou None si celles de la requête le sont déjà.

    Les apps demandent l'historique jusqu'à « maintenant », à la milliseconde : chaque URL
    serait unique et rien ne sortirait du cache. Les données commencent toutes à :00 ou :30 et
    les routes renvoient [time_from, time_to[ : arrondir les deux bornes à la demi-heure
    suivante sélectionne exactement les mêmes lignes.
    """
    params = request.query_params.multi_items()
    rounded = [(k, _round_up(v) if k in ("time_from", "time_to") else v) for k, v in params]
    return None if rounded == params else f"{request.url.path}?{urlencode(rounded)}"


def install(app: FastAPI) -> None:
    app.include_router(router)

    @app.middleware("http")
    async def cdn_cache(request: Request, call_next):
        path = request.url.path
        if request.method != "GET" or not _matches(path, API_PREFIXES):
            return await call_next(request)

        url = canonical_url(request)
        if url is not None:
            return RedirectResponse(url, status_code=307, headers={"Cache-Control": "no-store"})

        response = await call_next(request)
        if response.status_code == 200:
            seconds = REPORT_CACHE_SECONDS if _matches(path, REPORT_PREFIXES) else CACHE_SECONDS
            # Lu puis retiré par le CDN de Vercel : les apps et les navigateurs ne gardent rien.
            response.headers["Vercel-CDN-Cache-Control"] = f"public, max-age={seconds}"
        return response
