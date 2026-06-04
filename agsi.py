import logging.config

LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "format": "%(asctime)s %(levelname)-8s %(name)s — %(message)s",
            "datefmt": "%H:%M:%S",
        },
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "default",
        },
    },
    "root": {
        "level": "INFO",
        "handlers": ["stdout"],
    },
    # Réduire le bruit uvicorn/watchfiles sans perdre les access logs
    "loggers": {
        "uvicorn": {"level": "INFO", "propagate": True},
        "uvicorn.access": {"level": "INFO", "propagate": True},
        "watchfiles": {"level": "INFO", "propagate": True},
        "apscheduler": {"level": "INFO", "propagate": True},
        "httpx": {"level": "INFO", "propagate": False},
        "app.fetch.pn": {"level": "INFO", "propagate": False},
    },
}

logging.config.dictConfig(LOGGING_CONFIG)

from app import create_app

app = create_app()
