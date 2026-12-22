"""Unit tests for bounded Binance HTTP retries."""

import asyncio
import io
from email.message import Message
from urllib.error import HTTPError

from market_data.recovery.binance_historical import (
    BinanceHistoricalTradeClient,
    BinanceHistoricalTradeError,
)


class FakeResponse:
    def __init__(self, payload: bytes):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return self.payload


def test_client_retries_http_429_and_then_succeeds(monkeypatch):
    import market_data.recovery.binance_historical as module

    calls = []
    delays = []

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        if len(calls) == 1:
            headers = Message()
            headers["Retry-After"] = "0"
            raise HTTPError(
                request.full_url,
                429,
                "Too Many Requests",
                headers,
                io.BytesIO(b'{"code":-1003,"msg":"rate limit"}'),
            )
        return FakeResponse(b'[{"id":123,"price":"1","qty":"1","time":1,"isBuyerMaker":true}]')

    monkeypatch.setattr(module, "urlopen", fake_urlopen)
    client = BinanceHistoricalTradeClient(
        api_key="test",
        max_retries=2,
        sleep=delays.append,
    )

    result = asyncio.run(client.fetch_trades("BTCUSDT", 123, 1))

    assert len(calls) == 2
    assert delays == [0.0]
    assert result[0]["id"] == 123


def test_client_does_not_retry_permanent_http_400(monkeypatch):
    import market_data.recovery.binance_historical as module

    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        headers = Message()
        raise HTTPError(
            request.full_url,
            400,
            "Bad Request",
            headers,
            io.BytesIO(b'{"code":-1100,"msg":"bad parameter"}'),
        )

    monkeypatch.setattr(module, "urlopen", fake_urlopen)
    client = BinanceHistoricalTradeClient(
        api_key="test",
        max_retries=3,
        sleep=lambda delay: None,
    )

    try:
        asyncio.run(client.fetch_trades("BTCUSDT", 123, 1))
    except BinanceHistoricalTradeError as exc:
        assert "HTTP 400" in str(exc)
    else:
        raise AssertionError("Expected BinanceHistoricalTradeError")

    assert len(calls) == 1
