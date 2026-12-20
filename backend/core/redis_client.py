from contextlib import contextmanager
from functools import lru_cache

import redis
from django.conf import settings
from redis.backoff import NoBackoff
from redis.retry import Retry

from events.errors import DependencyUnavailable


class RedisUnavailable(DependencyUnavailable):
    pass


@contextmanager
def redis_outage_reported():
    """Turn a lost connection into one error that callers can handle. Also works as a decorator."""
    try:
        yield
    except (redis.ConnectionError, redis.TimeoutError) as exc:
        raise RedisUnavailable("Redis is not reachable.") from exc


@lru_cache(maxsize=1)
def get_redis():
    """Return the shared Redis client. It connects on first use, and threads may share it."""
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=settings.REDIS_TIMEOUT_SECONDS,
        socket_timeout=settings.REDIS_TIMEOUT_SECONDS,
        # One quick retry covers a connection that was closed while idle. Longer waits are up to
        # the caller, who either has a fallback or tries the whole step again.
        retry=Retry(NoBackoff(), 1),
    )
