from collections import defaultdict, deque
import ipaddress
import logging
import time
from typing import Any, Deque, Dict, List, Optional
import uuid

from fastapi import HTTPException, Request, status

from ..config import AutumSettings, get_settings
from ..i18n import t

logger = logging.getLogger("autum.security.rate_limit")


def _parse_trusted_proxies(raw: str) -> List[ipaddress._BaseNetwork]:
    networks: List[ipaddress._BaseNetwork] = []
    for item in raw.split(","):
        entry = item.strip()
        if not entry:
            continue
        try:
            networks.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("Ignoring invalid TRUSTED_PROXIES entry: %s", entry)
    return networks


def is_trusted_proxy(
    host: Optional[str],
    *,
    trusted_proxies: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> bool:
    """Return True if ``host`` belongs to the configured trusted proxy CIDRs."""
    if not host:
        return False
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    raw = (
        trusted_proxies
        if trusted_proxies is not None
        else (settings or get_settings()).TRUSTED_PROXIES
    )
    for net in _parse_trusted_proxies(raw):
        if addr in net:
            return True
    return False


def get_client_ip(
    request: Request,
    *,
    trusted_proxies: Optional[str] = None,
    settings: Optional[AutumSettings] = None,
) -> str:
    """Resolve client IP, trusting X-Forwarded-For only from configured trusted proxies."""
    peer_host = request.client.host if request.client else None
    if peer_host and is_trusted_proxy(
        peer_host, trusted_proxies=trusted_proxies, settings=settings
    ):
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            candidate = forwarded_for.split(",")[0].strip()
            if candidate:
                return candidate
        real_ip = request.headers.get("X-Real-IP")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    return peer_host or "unknown"


class InMemoryRateLimiter:
    """Simple sliding-window rate limiter keyed by client IP and route scope."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        self._hits.clear()

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(bucket[0] + window_seconds - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=t("auth.rate_limit_exceeded"),
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)


class HybridRateLimiter:
    """Uses Redis sliding window when REDIS_URL is configured; falls back to in-memory."""

    def __init__(self, settings: Optional[AutumSettings] = None) -> None:
        self._settings = settings
        self._memory = InMemoryRateLimiter()
        self._redis_client: Any = None
        self._redis_url: str = ""

    def _cfg(self) -> AutumSettings:
        return self._settings or get_settings()

    def reset(self) -> None:
        self._memory.reset()

    def _get_redis(self) -> Any:
        redis_url = self._cfg().REDIS_URL
        if not redis_url:
            return None
        if self._redis_client is not None and self._redis_url == redis_url:
            return self._redis_client
        import redis  # type: ignore

        self._redis_client = redis.from_url(redis_url, decode_responses=True)
        self._redis_url = redis_url
        return self._redis_client

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        if self._cfg().REDIS_URL:
            try:
                client = self._get_redis()
                if client is not None:
                    self._check_redis(client, key, max_requests, window_seconds)
                    return
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning(
                    "Redis rate limiter unavailable (%s); falling back to in-memory.",
                    exc,
                )
        self._memory.check(key, max_requests, window_seconds)

    @staticmethod
    def _check_redis(
        client: Any, key: str, max_requests: int, window_seconds: int
    ) -> None:
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        cutoff_ms = now_ms - window_ms
        redis_key = f"autum:rl:{key}"
        member = f"{now_ms}:{uuid.uuid4().hex}"

        pipe = client.pipeline()
        pipe.zremrangebyscore(redis_key, 0, cutoff_ms)
        pipe.zcard(redis_key)
        pipe.zadd(redis_key, {member: now_ms})
        pipe.expire(redis_key, window_seconds + 1)
        _, current_count, _, _ = pipe.execute()

        if int(current_count) >= max_requests:
            client.zrem(redis_key, member)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=t("auth.rate_limit_exceeded"),
                headers={"Retry-After": str(max(1, window_seconds))},
            )


rate_limiter = HybridRateLimiter()


class AccountLockoutTracker:
    """Tracks consecutive failed login attempts per account identifier."""

    def __init__(self, settings: Optional[AutumSettings] = None) -> None:
        self._settings = settings
        self._failures: Dict[str, Deque[float]] = defaultdict(deque)
        self._locked_until: Dict[str, float] = {}

    def _cfg(self) -> AutumSettings:
        return self._settings or get_settings()

    def reset(self) -> None:
        self._failures.clear()
        self._locked_until.clear()

    def _normalize(self, identifier: str) -> str:
        return identifier.strip().lower()

    def check_locked(self, identifier: str) -> None:
        cfg = self._cfg()
        if not cfg.ACCOUNT_LOCKOUT_ENABLED:
            return
        key = self._normalize(identifier)
        now = time.monotonic()
        locked_until = self._locked_until.get(key)
        if locked_until and locked_until > now:
            retry_after = max(1, int(locked_until - now))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=t("auth.account_locked"),
                headers={"Retry-After": str(retry_after)},
            )
        if locked_until and locked_until <= now:
            self._locked_until.pop(key, None)

    def record_failure(self, identifier: str) -> None:
        cfg = self._cfg()
        if not cfg.ACCOUNT_LOCKOUT_ENABLED:
            return
        key = self._normalize(identifier)
        now = time.monotonic()
        bucket = self._failures[key]
        cutoff = now - cfg.ACCOUNT_LOCKOUT_WINDOW_SECONDS
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        bucket.append(now)
        if len(bucket) >= cfg.ACCOUNT_LOCKOUT_MAX_ATTEMPTS:
            self._locked_until[key] = now + cfg.ACCOUNT_LOCKOUT_DURATION_SECONDS
            bucket.clear()

    def clear(self, identifier: str) -> None:
        key = self._normalize(identifier)
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)


account_lockout = AccountLockoutTracker()


def rate_limit(
    scope: str,
    max_requests: int,
    window_seconds: int,
    *,
    settings: Optional[AutumSettings] = None,
    limiter: Optional[HybridRateLimiter] = None,
):
    """Generic FastAPI dependency that enforces sliding-window rate limiting."""

    def _dependency(request: Request) -> None:
        cfg = settings or get_settings()
        if not cfg.RATE_LIMIT_ENABLED:
            return
        client_ip = get_client_ip(request, settings=cfg)
        (limiter or rate_limiter).check(
            key=f"{scope}:{client_ip}",
            max_requests=max_requests,
            window_seconds=window_seconds,
        )

    return _dependency


def rate_limit_auth(
    scope: str,
    *,
    settings: Optional[AutumSettings] = None,
    limiter: Optional[HybridRateLimiter] = None,
):
    """FastAPI dependency that enforces auth endpoint rate limiting."""

    def _dependency(request: Request) -> None:
        cfg = settings or get_settings()
        if not cfg.RATE_LIMIT_ENABLED:
            return
        client_ip = get_client_ip(request, settings=cfg)
        (limiter or rate_limiter).check(
            key=f"{scope}:{client_ip}",
            max_requests=cfg.RATE_LIMIT_AUTH_MAX_REQUESTS,
            window_seconds=cfg.RATE_LIMIT_AUTH_WINDOW_SECONDS,
        )

    return _dependency


def rate_limit_logs(
    scope: str = "frontend_logs",
    *,
    settings: Optional[AutumSettings] = None,
    limiter: Optional[HybridRateLimiter] = None,
):
    """FastAPI dependency that enforces frontend log ingestion rate limiting."""

    def _dependency(request: Request) -> None:
        cfg = settings or get_settings()
        if not cfg.RATE_LIMIT_ENABLED:
            return
        client_ip = get_client_ip(request, settings=cfg)
        (limiter or rate_limiter).check(
            key=f"{scope}:{client_ip}",
            max_requests=cfg.RATE_LIMIT_LOGS_MAX_REQUESTS,
            window_seconds=cfg.RATE_LIMIT_LOGS_WINDOW_SECONDS,
        )

    return _dependency


def rate_limit_api(
    scope: str = "api_v1",
    *,
    settings: Optional[AutumSettings] = None,
    limiter: Optional[HybridRateLimiter] = None,
):
    """FastAPI dependency that enforces external API rate limiting."""

    def _dependency(request: Request) -> None:
        cfg = settings or get_settings()
        if not cfg.RATE_LIMIT_ENABLED:
            return
        client_ip = get_client_ip(request, settings=cfg)
        (limiter or rate_limiter).check(
            key=f"{scope}:{client_ip}",
            max_requests=cfg.RATE_LIMIT_API_MAX_REQUESTS,
            window_seconds=cfg.RATE_LIMIT_API_WINDOW_SECONDS,
        )

    return _dependency
