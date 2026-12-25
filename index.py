"""Point d'entrée Vercel (le Raspberry Pi lance agsi:app avec uvicorn)."""

import os

os.environ["SOFIA_SERVERLESS"] = "1"  # avant l'import : app.utils le lit au chargement

import agsi  # noqa: E402

app = agsi.app
