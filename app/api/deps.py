import hmac
import os
from typing import Annotated, Optional

from fastapi import Depends, Header, HTTPException
from sqlmodel import Session

from app.db.database import get_session
from app.utils import SERVERLESS

SessionDep = Annotated[Session, Depends(get_session)]


def require_cron_secret(authorization: Annotated[Optional[str], Header()] = None) -> None:
    """Vercel envoie « Authorization: Bearer <CRON_SECRET> » avec chaque tâche planifiée."""
    secret = os.environ.get("CRON_SECRET", "")
    if not secret or not hmac.compare_digest((authorization or "").encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Unauthorized")


# POST …/refresh : libre sur le Raspberry Pi. Sur Vercel, chaque appel consomme le quota gratuit.
REFRESH_GUARD = [Depends(require_cron_secret)] if SERVERLESS else []
