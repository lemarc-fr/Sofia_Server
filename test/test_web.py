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
        ("/static/favicon-64.png", "image/png"),
        ("/static/manifest.webmanifest", "application/manifest+json"),
        ("/static/pwa.js", "text/javascript"),
        ("/static/icon-192.png", "image/png"),
        ("/static/icon-512.png", "image/png"),
        ("/static/icon-maskable-512.png", "image/png"),
    ],
)
def test_static_files(client, path, content_type):
    response = client.get(path)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(content_type)
    assert response.headers["cache-control"] == "no-cache"


def test_service_worker_is_served_at_the_root(client):
    """À la racine, la portée du service worker couvre la page ; sous /static/ elle ne le pourrait pas."""
    response = client.get("/sw.js")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert response.headers["cache-control"] == "no-cache"
    assert 'addEventListener("fetch"' in response.text


def test_service_worker_precaches_existing_files(client):
    import re

    source = client.get("/sw.js").text
    shell = re.search(r"const SHELL = \[(.*?)\];", source, re.S).group(1)
    urls = re.findall(r'"([^"]+)"', shell)

    assert "/" in urls and "/static/app.js" in urls
    for url in urls:
        assert client.get(url).status_code == 200, url


def test_manifest_makes_the_page_installable(client):
    """Critères d'installation : nom, start_url, affichage autonome, icônes PNG 192 et 512."""
    manifest = client.get("/static/manifest.webmanifest").json()

    assert manifest["name"] and manifest["short_name"]
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    png_sizes = {icon["sizes"] for icon in manifest["icons"] if icon["type"] == "image/png"}
    assert {"192x192", "512x512"} <= png_sizes
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        assert client.get(icon["src"]).status_code == 200, icon["src"]


def test_index_links_the_manifest_and_the_install_ui(client):
    page = client.get("/").text

    assert '<link rel="manifest" href="/static/manifest.webmanifest">' in page
    assert 'data-action="install"' in page
    assert 'id="install-banner"' in page


def test_static_files_stay_in_their_directory(client):
    assert client.get("/static/missing.js").status_code == 404
    assert client.get("/static/%2e%2e/%2e%2e/agsi.py").status_code == 404


def test_web_routes_are_not_in_the_api_schema(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert "/" not in paths
    assert "/privacy" not in paths
    assert "/sw.js" not in paths
    assert not any(path.startswith("/static") for path in paths)
