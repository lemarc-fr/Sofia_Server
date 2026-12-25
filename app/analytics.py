"""Statistiques d'usage de l'API dans Umami (site « Sofia API » sur stats.lemarc.fr).

Côté serveur : les apps iOS et Android ne changent pas. Chaque requête GET sur l'API
envoie une page vue à Umami (même machine, 127.0.0.1:3001), en tâche de fond : la
réponse n'attend jamais Umami, et une erreur d'Umami ne touche pas l'API.

- URL : le chemin, sans paramètres (/pn/total, /remit…).
- Titre : le client (« Android app », « iOS app », « Web app », « Other »), pour comparer
  les usages dans le tableau « Title ».
- User-Agent : celui des apps est réécrit pour qu'Umami les reconnaisse. Il prend
  `okhttp/…` (Android) pour un robot et l'ignore, et ne trouve pas d'OS dans
  `Sofia/… CFNetwork/… Darwin/…` (iOS). Les navigateurs gardent le leur.
- IP du client transmise (X-Forwarded-For) : Umami en déduit le pays et un visiteur
  anonyme, sans la stocker.

Ignorés : la page web et ses fichiers (suivis par le site « Sofia »), les requêtes
locales (déploiement, tests) et tout ce qui n'est pas GET. Désactivé si SOFIA_ANALYTICS=0.

Sur Vercel : désactivé tant que SOFIA_UMAMI_URL n'est pas définie (Umami n'est plus sur la même
machine). Les réponses servies par le cache du CDN ne passent pas ici et ne sont pas comptées.
"""

import asyncio
import ipaddress
import logging
import os

import httpx
from fastapi import FastAPI, Request
from starlette.background import BackgroundTask

from app.utils import SERVERLESS

logger = logging.getLogger(__name__)

UMAMI_URL = os.environ.get("SOFIA_UMAMI_URL", "http://127.0.0.1:3001/api/send")
WEBSITE_ID = os.environ.get("SOFIA_UMAMI_WEBSITE_ID", "87ac8755-90a4-4230-9e41-217ac2f3a48b")
ENABLED = os.environ.get("SOFIA_ANALYTICS", "1") != "0" and (not SERVERLESS or "SOFIA_UMAMI_URL" in os.environ)

# Page web et ses fichiers : déjà mesurés par le site Umami « Sofia » (analytics.js)
WEB_PATHS = {"/", "/privacy", "/sw.js", "/favicon.ico"}
WEB_PREFIXES = ("/static/",)

ANDROID_UA = "Mozilla/5.0 (Linux; Android; Mobile) SofiaAndroid"
IOS_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS like Mac OS X) SofiaIOS"

_client: httpx.AsyncClient | None = None
_tasks: set[asyncio.Task] = set()


def classify(user_agent: str) -> tuple[str, str]:
    """(nom du client, User-Agent à transmettre à Umami)."""
    ua = user_agent or ""
    if ua.startswith("okhttp/"):
        return "Android app", ANDROID_UA
    if "CFNetwork/" in ua and "Darwin/" in ua:
        return "iOS app", IOS_UA
    if ua.startswith("Mozilla/"):
        return "Web app", ua
    return "Other", ua


def _client_ip(request: Request) -> str:
    if SERVERLESS:
        # Écrit par le proxy de Vercel, qui remplace la valeur envoyée par le client
        return request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return request.client.host if request.client else ""


def _is_tracked(request: Request) -> bool:
    if request.method != "GET":
        return False
    path = request.url.path
    if path in WEB_PATHS or path.startswith(WEB_PREFIXES):
        return False
    try:
        return not ipaddress.ip_address(_client_ip(request)).is_loopback
    except ValueError:
        return False  # « testclient » des tests


async def _send(payload: dict, headers: dict) -> None:
    global _client
    try:
        if _client is None:
            _client = httpx.AsyncClient(timeout=3.0)
        resp = await _client.post(UMAMI_URL, json={"type": "event", "payload": payload}, headers=headers)
        resp.raise_for_status()
    except Exception as exc:  # Umami arrêté ou lent : l'API n'est pas concernée
        logger.debug("[analytics] Umami: %s", exc)


def install(app: FastAPI) -> None:
    if not ENABLED:
        return

    @app.middleware("http")
    async def umami_pageview(request: Request, call_next):
        response = await call_next(request)
        if response.status_code < 400 and _is_tracked(request):
            client_name, user_agent = classify(request.headers.get("user-agent", ""))
            language = request.headers.get("accept-language", "").split(",")[0].strip()
            payload = {
                "website": WEBSITE_ID,
                "hostname": request.url.hostname or "sofia.lemarc.fr",
                "url": request.url.path,
                "title": client_name,
            }
            if language:
                payload["language"] = language
            headers = {"User-Agent": user_agent, "X-Forwarded-For": _client_ip(request)}
            if SERVERLESS:
                # Rattaché à la réponse : une tâche libre serait gelée avec la fonction.
                response.background = BackgroundTask(_send, payload, headers)
            else:
                task = asyncio.create_task(_send(payload, headers))
                _tasks.add(task)
                task.add_done_callback(_tasks.discard)
        return response
