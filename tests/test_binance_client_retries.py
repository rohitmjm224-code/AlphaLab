"""Unit tests for bounded Binance HTTP retries."""

import asyncio
import io
from email.message import Message
from urllib.error import HTTPError

from market_data.recovery.binance_historical import (
    BinanceHistoricalTradeClient,
    BinanceHistoricalTradeError,
    BinanceRateLimitError,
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


def _run_failing_request(monkeypatch, code, retry_after):
    import market_data.recovery.binance_historical as module

    calls = []
    delays = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        headers = Message()
        headers["Retry-After"] = retry_after
        raise HTTPError(request.full_url, code, "error", headers, io.BytesIO(b""))

    monkeypatch.setattr(module, "urlopen", fake_urlopen)
    client = BinanceHistoricalTradeClient(
        api_key="test",
        max_retries=3,
        sleep=delays.append,
    )

    try:
        asyncio.run(client.fetch_trades("BTCUSDT", 123, 1))
    except BinanceHistoricalTradeError as exc:
        assert f"HTTP {code}" in str(exc)
    else:
        raise AssertionError("Expected BinanceHistoricalTradeError")

    return len(calls), delays


def test_client_never_retries_http_418(monkeypatch):
    assert _run_failing_request(monkeypatch, 418, "5") == (1, [])


def test_client_does_not_retry_early_when_retry_after_exceeds_cap(monkeypatch):
    assert _run_failing_request(monkeypatch, 429, "600") == (1, [])


def test_client_waits_full_retry_after_within_cap(monkeypatch):
    assert _run_failing_request(monkeypatch, 429, "20") == (4, [20.0, 20.0, 20.0])


def test_client_reports_rate_limits_and_bans_distinctly(monkeypatch):
    import market_data.recovery.binance_historical as module

    for code, retry_after in ((418, "5"), (429, "600"), (429, "0")):

        def fake_urlopen(request, timeout):
            headers = Message()
            headers["Retry-After"] = retry_after
            raise HTTPError(request.full_url, code, "error", headers, io.BytesIO(b""))

        monkeypatch.setattr(module, "urlopen", fake_urlopen)
        client = BinanceHistoricalTradeClient(api_key="test", sleep=lambda delay: None)

        try:
            asyncio.run(client.fetch_trades("BTCUSDT", 123, 1))
        except BinanceRateLimitError:
            pass
        else:
            raise AssertionError("Expected BinanceRateLimitError")
