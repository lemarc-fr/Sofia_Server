import pytest
from fastapi.testclient import TestClient

import app as app_module


class _DummyScheduler:
    def start(self):
        return None

    def shutdown(self, wait: bool = False):
        return None

    def get_jobs(self):
        return []


@pytest.fixture(name="client")
def client_fixture(monkeypatch):
    async def _noop_backfill():
        return None

    monkeypatch.setattr(app_module, "run_backfill", _noop_backfill)
    monkeypatch.setattr(app_module, "create_scheduler", lambda: _DummyScheduler())
    monkeypatch.setattr(app_module, "init_db", lambda: None)

    with TestClient(app_module.create_app()) as client:
        yield client


def test_index_serves_web_app(client):
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert '<script type="module" src="/static/app.js">' in response.text


def test_privacy_policy(client):
    response = client.get("/privacy")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Privacy policy" in response.text


@pytest.mark.parametrize(
    ("path", "content_type"),
    [
        ("/static/app.js", "text/javascript"),
        ("/static/chart.js", "text/javascript"),
        ("/static/sofia.css", "text/css"),
        ("/static/icon.svg", "image/svg+xml"),
        ("/static/manifest.webmanifest", "application/manifest+json"),
    ],
)
def test_static_files(client, path, content_type):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(content_type)
    assert response.headers["cache-control"] == "no-cache"


def test_static_files_stay_in_their_directory(client):
    assert client.get("/static/missing.js").status_code == 404
    assert client.get("/static/%2e%2e/%2e%2e/agsi.py").status_code == 404


def test_web_routes_are_not_in_the_api_schema(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert "/" not in paths
    assert "/privacy" not in paths
    assert not any(path.startswith("/static") for path in paths)
