"""Protects the REST API with keys and a request limit.

KeyGuard checks the key of every request and counts the requests of each
key per minute.
"""

import hashlib
import hmac
from collections import deque
from collections.abc import Callable, Sequence

from pydantic import SecretStr

WINDOW_SECONDS = 60.0


class KeyGuard:
    """Checks API keys and counts the requests of each key."""

    def __init__(
        self, keys: Sequence[SecretStr], requests_per_minute: int, clock: Callable[[], float]
    ) -> None:
        """Keep only hashes of the keys."""
        self._digests = [_digest(key.get_secret_value()) for key in keys]
        self._requests: list[deque[float]] = [deque() for _ in keys]
        self._limit = requests_per_minute
        self._clock = clock

    def find(self, key: str) -> int | None:
        """Return the position of a valid key.

        Compares in constant time.
        """
        digest = _digest(key)
        found = None
        for position, known in enumerate(self._digests):
            if hmac.compare_digest(digest, known):
                found = position
        return found

    def allow(self, position: int) -> bool:
        """Count one request.

        Return False if the key is over its limit.
        """
        now = self._clock()
        requests = self._requests[position]
        while requests and now - requests[0] >= WINDOW_SECONDS:
            requests.popleft()
        if len(requests) >= self._limit:
            return False
        requests.append(now)
        return True


def _digest(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()
