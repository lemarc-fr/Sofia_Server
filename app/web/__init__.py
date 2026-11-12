"""Version web de l'app : page servie à la racine, fichiers sous /static.

La page n'appelle que les endpoints de l'API déjà utilisés par les apps Android et iOS.
C'est une PWA installable : manifeste (static/manifest.webmanifest), icônes et service worker
(/sw.js) qui garde la page et les dernières données pour une consultation hors ligne.
"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

STATIC_DIR = Path(__file__).parent / "static"

# Revalidation à chaque chargement (ETag / Last-Modified → 304) : après un déploiement,
# le navigateur ne mélange pas l'ancien JavaScript et la nouvelle page.
_NO_CACHE = {"Cache-Control": "no-cache"}

router = APIRouter(include_in_schema=False)


@router.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers=_NO_CACHE)


# Politique de confidentialité des apps (lien dans l'app iOS et sur l'App Store)
@router.get("/privacy")
def privacy():
    return FileResponse(STATIC_DIR / "privacy.html", headers=_NO_CACHE)


@router.get("/sw.js")
def service_worker():
    """Service worker de la PWA, servi à la racine : sa portée (scope) couvre toute l'origine.

    Sous /static/, il ne pourrait contrôler que /static/ et la page ne serait pas installable.
    """
    return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript", headers=_NO_CACHE)


class _RevalidatedStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers.update(_NO_CACHE)
        return response


static_files = _RevalidatedStaticFiles(directory=STATIC_DIR)
