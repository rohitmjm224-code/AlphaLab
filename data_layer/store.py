"""Named datasets on disk: a CSV of bars and a JSON description of them.

The description records a checksum, so a data file that was edited or cut off
after saving is rejected instead of being used for research.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from pathlib import Path

import pandas as pd

from data_layer.bars import (
    OPTIONAL,
    REQUIRED,
    TIMEFRAMES,
    BarDataError,
    BarDataset,
)

NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def _paths(directory: str | Path, name: str) -> tuple[Path, Path]:
    if not NAME_PATTERN.fullmatch(name):
        raise ValueError(
            "A dataset name may use letters, digits, '_', '-' and '.', "
            "and must start with a letter or digit."
        )
    directory = Path(directory)
    return directory / f"{name}.csv", directory / f"{name}.json"


def _replace(path: Path, content: bytes) -> None:
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(content)
    partial.replace(path)


def save_dataset(
    dataset: BarDataset,
    directory: str | Path,
    name: str,
    *,
    overwrite: bool = False,
) -> None:
    """Save a dataset. An existing name needs ``overwrite=True``."""
    data_path, info_path = _paths(directory, name)
    if not overwrite and (data_path.exists() or info_path.exists()):
        raise FileExistsError(f"Dataset {name!r} already exists.")

    content = dataset.frame.to_csv(index=False).encode("utf-8")
    info = {
        "name": name,
        "instrument_id": dataset.instrument_id,
        "timeframe": next(
            key for key, value in TIMEFRAMES.items() if value == dataset.timeframe
        ),
        "source": dataset.source,
        "bars": len(dataset.frame),
        "missing_bars": dataset.missing_bars,
        "sha256": hashlib.sha256(content).hexdigest(),
    }
    data_path.parent.mkdir(parents=True, exist_ok=True)
    _replace(data_path, content)
    # Written last: a dataset without its description is not listed.
    _replace(info_path, json.dumps(info, indent=2).encode("utf-8"))


def load_dataset(directory: str | Path, name: str) -> BarDataset:
    """Load a saved dataset, checking and revalidating it."""
    data_path, info_path = _paths(directory, name)
    if not data_path.is_file() or not info_path.is_file():
        raise FileNotFoundError(f"No dataset named {name!r}.")

    info = json.loads(info_path.read_text(encoding="utf-8"))
    content = data_path.read_bytes()
    if hashlib.sha256(content).hexdigest() != info["sha256"]:
        raise BarDataError(f"Dataset {name!r} has changed since it was saved.")

    # Python's float() reads back exactly the value that was written.
    numbers = [c for c in (*REQUIRED, *OPTIONAL) if c != "timestamp"]
    header = pd.read_csv(io.BytesIO(content), nrows=0).columns
    frame = pd.read_csv(
        io.BytesIO(content),
        converters={column: float for column in numbers if column in header},
    )
    return BarDataset.from_frame(
        frame,
        instrument_id=info["instrument_id"],
        timeframe=info["timeframe"],
        source=info["source"],
    )


def list_datasets(directory: str | Path) -> list[dict]:
    """Descriptions of the saved datasets, sorted by name."""
    directory = Path(directory)
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.json"), key=lambda p: p.stem)
    ]
