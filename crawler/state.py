"""Persistent device state and letter-shard assignment."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("abadis.crawler.state")


@dataclass
class DeviceState:
    device_id: str
    shard_index: int
    shard_count: int
    aimd_min: float
    aimd_max: float
    success_streak: int
    consecutive_429: int
    total_requests: int
    total_words_done: int

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DeviceState":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def _shard_index(device_id: str, shard_count: int) -> int:
    h = hashlib.sha256(device_id.encode("utf-8")).hexdigest()
    return int(h, 16) % max(shard_count, 1)


def load_or_create_state(
    state_path: Path,
    device_id: Optional[str] = None,
    shard_count: int = 1,
) -> DeviceState:
    if state_path.exists():
        state = None
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError:
            ts = int(time.time() * 1000)
            corrupt_path = state_path.with_name(
                f"{state_path.name}.corrupt.{ts}"
            )
            state_path.replace(corrupt_path)
            logger.warning(
                "Corrupt state file %s quarantined as %s; starting fresh",
                state_path,
                corrupt_path,
            )
        else:
            state = DeviceState.from_dict(data)
        if state is not None:
            if state.shard_count != shard_count:
                state.shard_count = shard_count
                state.shard_index = _shard_index(state.device_id, shard_count)
            return state

    if not device_id:
        device_id = str(uuid.uuid4())
    return DeviceState(
        device_id=device_id,
        shard_index=_shard_index(device_id, shard_count),
        shard_count=shard_count,
        aimd_min=2.0,
        aimd_max=5.0,
        success_streak=0,
        consecutive_429=0,
        total_requests=0,
        total_words_done=0,
    )


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically: tmpfile in the target directory, fsync, replace.

    A crash before os.replace leaves the previous file untouched; a crash
    after it leaves the new file fully written. tmp residue is removed on
    any pre-replace failure.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=path.name + ".tmp-", suffix=".json"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def save_state(state: DeviceState, state_path: Path) -> None:
    _atomic_write_json(state_path, state.to_dict())


def should_process_letter(state: DeviceState, letter: str) -> bool:
    if state.shard_count <= 1:
        return True
    h = hashlib.sha256(letter.encode("utf-8")).hexdigest()
    return int(h, 16) % state.shard_count == state.shard_index
