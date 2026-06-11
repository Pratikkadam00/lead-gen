from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict


@dataclass
class RateLimiter:
    default_delay_seconds: float = 3.0
    _last_call_by_key: Dict[str, float] = field(default_factory=dict)

    def wait(self, key: str, delay_seconds: float | None = None) -> None:
        delay = self.default_delay_seconds if delay_seconds is None else delay_seconds
        now = time.monotonic()
        last_call = self._last_call_by_key.get(key)
        if last_call is not None:
            elapsed = now - last_call
            if elapsed < delay:
                time.sleep(delay - elapsed)
        self._last_call_by_key[key] = time.monotonic()

