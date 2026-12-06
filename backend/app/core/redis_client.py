"""Redis client wrapper for JWT revocation, short-TTL caching, and rate limiting."""

import logging
from typing import Any

import redis

from app.core.config import get_settings

logger = logging.getLogger("voxguard.redis")

_redis_override: Any = None


def set_redis_client_override(client: Any | None) -> None:
    """Allow tests to inject an in-memory/fake Redis client cleanly."""
    global _redis_override
    _redis_override = client


def get_redis_client() -> Any | None:
    """Return a configured Redis client or None if REDIS_URL is unset."""
    if _redis_override is not None:
        return _redis_override
    settings = get_settings()
    if not settings.REDIS_URL:
        return None
    return redis.Redis.from_url(settings.REDIS_URL, decode_responses=True, socket_timeout=2.0)


def check_redis_connectivity() -> str:
    """Probe Redis reachability for /health."""
    client = get_redis_client()
    if client is None:
        return "not_configured"
    try:
        client.ping()
        return "connected"
    except Exception:
        return "unavailable"


def revoke_token_jti(jti: str, ttl_seconds: int) -> bool:
    """Store a revoked JWT jti in Redis until natural token expiration."""
    client = get_redis_client()
    if client is None or ttl_seconds <= 0:
        return False
    try:
        client.setex(f"revoked_jti:{jti}", ttl_seconds, "1")
        return True
    except Exception as exc:
        logger.warning("Failed to write revoked token JTI to Redis: %s", type(exc).__name__)
        return False


def is_token_revoked(jti: str | None) -> bool:
    """Check whether a JWT jti has been explicitly revoked."""
    if not jti:
        return False
    client = get_redis_client()
    if client is None:
        return False
    try:
        return bool(client.exists(f"revoked_jti:{jti}"))
    except Exception:
        return False


def check_rate_limit(key: str, limit_per_minute: int) -> bool:
    """Fixed-window per-minute rate limiter backed by Redis (True = allowed)."""
    if limit_per_minute <= 0:
        return True
    client = get_redis_client()
    if client is None:
        return True
    try:
        redis_key = f"rl:{key}"
        count = int(client.incr(redis_key))
        if count == 1:
            client.expire(redis_key, 60)
        return count <= limit_per_minute
    except Exception:
        return True
