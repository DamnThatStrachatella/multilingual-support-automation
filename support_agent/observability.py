"""Structured processing events without secrets or customer message text."""

from __future__ import annotations

import json
import time
import uuid
from typing import Protocol


class Observer(Protocol):
    def emit(self, event: str, **fields) -> None: ...


class NullObserver:
    def emit(self, event: str, **fields) -> None:
        return None


class ListObserver:
    """Collect events in memory for tests."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def emit(self, event: str, **fields) -> None:
        self.events.append({"event": event, **fields})


class JsonLineObserver:
    """Write one JSON event per line, recording metrics and decisions rather than message text."""

    def __init__(self, path: str) -> None:
        self.path = path

    def emit(self, event: str, **fields) -> None:
        rec = {"ts": round(time.time(), 3), "event": event, **fields}
        with open(self.path, "a", encoding="utf8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]
