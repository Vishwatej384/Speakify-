"""Security helpers: runtime JWT secret hardening and sliding-window rate limiting."""

from __future__ import annotations

import logging
import os
import secrets
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

logger = logging.getLogger("speakify.security")

DEFAULT_DEV_SECRET = "speakify-local-dev-secret-change-in-production"


def resolve_effective_secret_key(configured_key: str, env_name: str, data_dir_path) -> str:
    """Reject insecure default secrets in production; auto-persist a local random key in dev."""
    if configured_key and configured_key != DEFAULT_DEV_SECRET:
        if len(configured_key) < 16:
            raise RuntimeError("SPEAKIFY_SECRET_KEY must be at least 16 characters.")
        return configured_key

    if env_name.lower() == "production":
        raise RuntimeError(
            "SPEAKIFY_SECRET_KEY cannot use the default placeholder in production. "
            "Set a strong random SPEAKIFY_SECRET_KEY environment variable."
        )

    # Local development convenience: generate and persist a random 256-bit secret in data/.jwt_secret
    secret_file = data_dir_path / ".jwt_secret"
    data_dir_path.mkdir(parents=True, exist_ok=True)
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if len(stored) >= 32:
            return stored

    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    logger.info("Generated local per-installation JWT secret at %s", secret_file)
    return generated


class SlidingWindowRateLimiter:
    """In-memory per-IP/route rate limiter for expensive auth, upload, and inference routes."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        bucket = self._buckets[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait before retrying.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        self._buckets.clear()


auth_rate_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)
expensive_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)


def rate_limit_auth(request: Request) -> None:
    if os.environ.get("SPEAKIFY_DISABLE_RATE_LIMIT") == "1":
        return
    client_ip = request.client.host if request.client else "unknown"
    auth_rate_limiter.check(f"auth:{client_ip}")


def rate_limit_expensive(request: Request) -> None:
    if os.environ.get("SPEAKIFY_DISABLE_RATE_LIMIT") == "1":
        return
    client_ip = request.client.host if request.client else "unknown"
    expensive_rate_limiter.check(f"exp:{client_ip}:{request.url.path}")
