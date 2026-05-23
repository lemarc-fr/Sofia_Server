from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

def create_app() -> FastAPI:
    app = FastAPI(
        title="Sofia Wind Farm API",
        description=(
            "Aggregated generation data for Sofia Offshore Wind Farm, "
            "cached from the Elexon BMRS API."
        ),
        version="1.0.0",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    return app