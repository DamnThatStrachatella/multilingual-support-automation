"""Bounded process-local exact-answer cache; never an operation/result cache.

Callers supply trusted scope and version namespaces. No persistence or model
calls. A hit is allowed only after fresh retrieval and policy checks.
"""

import hashlib
import json
import math
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock

from .domain import RetrievedDoc


@dataclass(frozen=True)
class CachedAnswer:
    text: str
    sources: tuple[str, ...]


def evidence_digest(docs: list[RetrievedDoc]) -> str:
    payload = [(d.id, d.content, d.metadata) for d in docs]
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()


class AnswerCache:
    def __init__(
        self,
        ttl_seconds: float = 300,
        max_entries: int = 128,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not math.isfinite(ttl_seconds) or ttl_seconds <= 0:
            raise ValueError("cache TTL must be finite and positive")
        if type(max_entries) is not int or max_entries < 1:
            raise ValueError("cache capacity must be a positive integer")
        self.ttl = ttl_seconds
        self.capacity = max_entries
        self.clock = clock
        self._items = OrderedDict()
        self._lock = RLock()

    def get(self, key: tuple) -> CachedAnswer | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            expires, value = item
            if self.clock() >= expires:
                del self._items[key]
                return None
            self._items.move_to_end(key)
            return value

    def put(self, key: tuple, value: CachedAnswer) -> None:
        with self._lock:
            now = self.clock()
            for stale in [k for k, (expiry, _) in self._items.items() if expiry <= now]:
                del self._items[stale]
            self._items[key] = (now + self.ttl, value)
            self._items.move_to_end(key)
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)

    def clear(self) -> None:
        """Explicit invalidation on policy, model or knowledge rollout."""
        with self._lock:
            self._items.clear()
