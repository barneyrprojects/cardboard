"""Connection pools that keep Cardboard inside Redis's client limit.

Django makes a separate cache backend, and so a separate connection pool, for
every thread. Under ASGI each request's sync code runs on a thread from a
pool, so with plain pools the cache's connections grew with the number of
threads (5 for two web workers in a short local test). This pool class makes
every cache backend in a process share one capped, blocking pool instead.
"""

import os
import threading

import redis


class SharedBlockingConnectionPool(redis.BlockingConnectionPool):
    """from_url() returns the same pool for the same URL and options within a
    process. Blocking: when all max_connections are busy, callers wait (up to
    `timeout` seconds) instead of opening more."""

    _pools = {}
    _lock = threading.Lock()

    @classmethod
    def from_url(cls, url, **kwargs):
        # The pid is part of the key so a forked child (Celery's workers)
        # builds its own pool rather than sharing the parent's sockets.
        key = (os.getpid(), url, tuple(sorted((k, repr(v)) for k, v in kwargs.items())))
        with cls._lock:
            pool = cls._pools.get(key)
            if pool is None:
                pool = super().from_url(url, **kwargs)
                cls._pools[key] = pool
            return pool
