"""Simple in-memory IP-based login rate limiter.

Tracks failed login attempts per IP. After MAX_ATTEMPTS failures
within the window, the IP is blocked for the window duration.

Ref: fastapi/full-stack-fastapi-template rate limiting pattern
"""

import threading
import time
from collections import defaultdict

from starlette.requests import Request

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60  # 15 minutes


class LoginRateLimiter:
    """In-memory rate limiter for login endpoints."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # {ip: [timestamp, timestamp, ...]}
        self._attempts: dict[str, list[float]] = defaultdict(list)

    def _prune(self, ip: str, now: float) -> None:
        cutoff = now - WINDOW_SECONDS
        self._attempts[ip] = [t for t in self._attempts[ip] if t > cutoff]
        if not self._attempts[ip]:
            del self._attempts[ip]

    def record_failure(self, ip: str) -> int:
        """Record a failed attempt and return remaining attempts."""
        now = time.time()
        with self._lock:
            self._attempts[ip].append(now)
            self._prune(ip, now)
            return max(0, MAX_ATTEMPTS - len(self._attempts[ip]))

    def record_success(self, ip: str) -> None:
        """Clear attempts on successful login."""
        with self._lock:
            self._attempts.pop(ip, None)

    def is_blocked(self, ip: str) -> bool:
        """Check if an IP is currently blocked."""
        now = time.time()
        with self._lock:
            self._prune(ip, now)
            return len(self._attempts.get(ip, [])) >= MAX_ATTEMPTS


# Module-level singleton
login_limiter = LoginRateLimiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP from the request, honouring X-Forwarded-For.

    Used by both /auth/login and /admin/login to derive a consistent
    client identity for rate limiting.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client is not None:
        return request.client.host
    return "unknown"
