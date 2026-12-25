"""Downloading, verifying and loading Binance public candle files."""

import hashlib
import io
import zipfile

import pandas as pd
import pytest

from data_layer.bars import BarDataError
from data_layer.binance_klines import (
    ChecksumError,
    day_urls,
    download_verified,
    load_klines,
    month_urls,
)

BASE = "https://data.binance.vision/data/spot"
HOUR_US = 3_600_000_000
START_US = 1_767_225_600_000_000  # 2026-01-01T00:00:00Z


def kline(hour, volume="10", taker_buy="6", quote="1020", trades="7"):
    opened = START_US + hour * HOUR_US
    return (
        f"{opened},100,110,90,105,{volume},{opened + HOUR_US - 1},"
        f"{quote},{trades},{taker_buy},612,0\n"
    )


def zip_bytes(*lines):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("klines.csv", "".join(lines))
    return buffer.getvalue()


def write_zip(path, *lines):
    path.write_bytes(zip_bytes(*lines))
    return path


def server(payload, digest=None):
    """A stand-in for the download site that records what was requested."""
    calls = []
    digest = digest or hashlib.sha256(payload).hexdigest()

    def fetch(url):
        calls.append(url)
        if url.endswith(".CHECKSUM"):
            return f"{digest}  file.zip\n".encode()
        return payload

    return fetch, calls


def test_month_urls_cross_the_year():
    assert month_urls("BTCUSDT", "1h", "2025-12", "2026-01") == [
        f"{BASE}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2025-12.zip",
        f"{BASE}/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2026-01.zip",
    ]


def test_day_urls():
    assert day_urls("BTCUSDT", "1h", "2026-12-09", "2026-12-10") == [
        f"{BASE}/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2026-12-09.zip",
        f"{BASE}/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2026-12-10.zip",
    ]


def test_backwards_range_is_rejected():
    with pytest.raises(ValueError):
        month_urls("BTCUSDT", "1h", "2026-02", "2026-01")


def test_download_is_verified_and_not_repeated(tmp_path):
    fetch, calls = server(zip_bytes(kline(0)))
    url = "https://example.test/a.zip"

    first = download_verified(url, tmp_path, fetch)
    second = download_verified(url, tmp_path, fetch)

    assert first == second == tmp_path / "a.zip"
    assert calls.count(url) == 1


def test_damaged_download_is_not_saved(tmp_path):
    fetch, _ = server(b"damaged", digest="0" * 64)

    with pytest.raises(ChecksumError):
        download_verified("https://example.test/a.zip", tmp_path, fetch)

    assert not (tmp_path / "a.zip").exists()


def test_klines_become_bars(tmp_path):
    later = write_zip(tmp_path / "b.zip", kline(1, volume="0", taker_buy="0", quote="0"))
    earlier = write_zip(tmp_path / "a.zip", kline(0))

    dataset = load_klines(
        [later, earlier], instrument_id="BINANCE:BTCUSDT", timeframe="1h"
    )

    frame = dataset.frame
    assert frame.loc[0, "timestamp"] == pd.Timestamp("2026-01-01T00:00:00Z")
    assert (frame.loc[0, "buy_volume"], frame.loc[0, "sell_volume"]) == (6.0, 4.0)
    assert (frame.loc[0, "trades"], frame.loc[0, "vwap"]) == (7.0, 102.0)
    assert frame.loc[1, "vwap"] == 105.0  # no volume: fall back to the close
    assert dataset.missing_bars == 0


def test_overlapping_files_are_rejected(tmp_path):
    first = write_zip(tmp_path / "a.zip", kline(0))
    second = write_zip(tmp_path / "b.zip", kline(0))

    with pytest.raises(BarDataError):
        load_klines([first, second], instrument_id="X", timeframe="1h")
