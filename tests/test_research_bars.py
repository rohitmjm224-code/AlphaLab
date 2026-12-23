"""Tests for one-minute bar aggregation."""

import hashlib
import zipfile

from research.bars import build_bars, verify_checksum


def make_file(path, rows):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "trades.csv",
            "".join(
                f"{i},{price},{qty},0,{second * 1_000_000},{maker},True\n"
                for i, price, qty, second, maker in rows
            ),
        )
    return path


def test_bar_values_and_taker_side(tmp_path):
    path = make_file(
        tmp_path / "a.zip",
        [(1, 100, 3, 0, False), (2, 110, 1, 30, True), (3, 90, 1, 59, False)],
    )
    bars, stats = build_bars([path])

    assert bars == [[0, 100.0, 110.0, 90.0, 90.0, 5.0, 4.0, 1.0, 3, 100.0, 0.6]]
    assert (stats["id_gaps"], stats["empty_minutes"]) == (0, 0)


def test_gaps_and_empty_minutes_are_counted_across_files(tmp_path):
    first = make_file(tmp_path / "a.zip", [(1, 100, 1, 0, True)])
    second = make_file(tmp_path / "b.zip", [(5, 100, 1, 180, True)])
    bars, stats = build_bars([first, second])

    assert len(bars) == 2
    assert (stats["id_gaps"], stats["missing_ids"]) == (1, 3)
    assert stats["empty_minutes"] == 2


def test_wrong_checksum_is_rejected(tmp_path):
    path = make_file(tmp_path / "a.zip", [(1, 100, 1, 0, True)])
    checksum = tmp_path / "a.zip.CHECKSUM"
    checksum.write_text(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  a.zip\n")
    verify_checksum(path)

    checksum.write_text(f"{'0' * 64}  a.zip\n")
    try:
        verify_checksum(path)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError")
