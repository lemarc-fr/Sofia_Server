from datetime import datetime
import asyncio

from app.fetch import pn as pn_fetch


class _DummyResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self):
        return self.payload


class _DummyClient:
    def __init__(self, payload):
        self.last_params = None
        self.payload = payload

    async def get(self, _url, params=None, timeout=None):
        self.last_params = params
        return _DummyResponse(self.payload)


def test_fetch_period_pn_uses_utc_for_naive_datetime():
    client = _DummyClient({"data": []})
    naive_utc = datetime(2026, 5, 26, 23, 0, 0)

    asyncio.run(pn_fetch.fetch_period_pn(client, naive_utc, 2))

    assert client.last_params is not None
    assert client.last_params["settlementDate"] == "2026-05-27"
    assert client.last_params["settlementPeriod"] == 2


def test_fetch_large_pn_uses_utc_for_naive_datetimes():
    client = _DummyClient([])
    naive_from = datetime(2026, 5, 26, 23, 0, 0)
    naive_to = datetime(2026, 5, 27, 23, 0, 0)

    asyncio.run(pn_fetch.fetch_large_pn(client, naive_from, naive_to))

    assert client.last_params is not None
    assert client.last_params["from"] == "2026-05-27"
    assert client.last_params["to"] == "2026-05-28"
