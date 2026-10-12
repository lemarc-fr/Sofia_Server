from fastapi import APIRouter

from app.api.deps import SessionDep
from app.quality import build_report

router = APIRouter(prefix="/quality", tags=["Quality"])


@router.get("", summary="Coverage, gaps, delays and anomalies of the stored data")
def quality_report(session: SessionDep):
    """Même contenu que la page /visual/quality, en JSON (dates UTC sans fuseau)."""
    return build_report(session)
