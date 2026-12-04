"""
Who is looking at which puzzle, kept in Redis so every web process agrees.

Each open puzzle page is one *connection* (a user with two tabs open has two).
For each puzzle we keep:

  presence:puzzle:<id>        ZSET  "<user_id>:<conn_id>" -> last-seen (unix s)
  presence:puzzle:<id>:conns  HASH  "<user_id>:<conn_id>" -> {"u", "n", "a"}

and for each hunt:

  presence:hunt:<id>:puzzles  SET   puzzle ids that may have viewers
  presence:hunt:<id>:dirty    SET   puzzle ids whose viewers changed
  presence:hunt:<id>:throttle STR   held for one broadcast interval
  presence:hunt:<id>:sweep    STR   held while one process sweeps

The page sends a heartbeat every ~20s. A connection not seen for
PRESENCE_TTL_SECONDS (60) is dropped, so a tab that dies without closing its
socket still disappears. Keys get a short EXPIRE on every write, so nothing is
left behind if everyone leaves.

Changes are pushed to the hunt's and the puzzle's channel-layer groups, at
most once per PRESENCE_BROADCAST_INTERVAL_MS per hunt across all processes:
the first change takes the throttle key and broadcasts; later ones mark the
puzzle dirty, and the process schedules one flush for when the key expires.

Redis connections: each web process keeps one small blocking async pool
(PRESENCE_REDIS_MAX_CONNECTIONS, default 1) per event loop, on top of the
channel layer's own connections. See "Redis connection budget" in
settings.py for the totals.
"""

import asyncio
import json
import time

from channels.layers import get_channel_layer
from django.conf import settings
from redis import asyncio as aioredis


def _setting(name, default):
    return getattr(settings, name, default)


def ttl_seconds():
    return _setting("PRESENCE_TTL_SECONDS", 60)


def _prefix():
    return _setting("PRESENCE_KEY_PREFIX", "presence:")


def puzzle_key(puzzle_id):
    return f"{_prefix()}puzzle:{puzzle_id}"


def conns_key(puzzle_id):
    return f"{_prefix()}puzzle:{puzzle_id}:conns"


def hunt_puzzles_key(hunt_id):
    return f"{_prefix()}hunt:{hunt_id}:puzzles"


def dirty_key(hunt_id):
    return f"{_prefix()}hunt:{hunt_id}:dirty"


def throttle_key(hunt_id):
    return f"{_prefix()}hunt:{hunt_id}:throttle"


def sweep_key(hunt_id):
    return f"{_prefix()}hunt:{hunt_id}:sweep"


def hunt_group(hunt_id):
    return f"hunt.{hunt_id}"


def puzzle_group(puzzle_id):
    return f"puzzle.{puzzle_id}"


# --- Redis client: one small pool per event loop ----------------------------

_clients = {}


def redis_client():
    loop = asyncio.get_running_loop()
    client = _clients.get(loop)
    if client is None:
        url = _setting("PRESENCE_REDIS_URL", None) or settings.REDIS_URL
        kwargs = {
            "max_connections": _setting("PRESENCE_REDIS_MAX_CONNECTIONS", 1),
            # Wait for a free connection rather than open more than the cap.
            "timeout": 10,
            "decode_responses": True,
            "client_name": f"{_setting('REDIS_CLIENT_NAME_PREFIX', 'cb')}:presence",
            "health_check_interval": _setting("REDIS_HEALTH_CHECK_INTERVAL", 30),
            "socket_connect_timeout": _setting("REDIS_CONNECT_TIMEOUT", 5),
            "socket_timeout": 10,
        }
        if url.startswith("rediss"):
            kwargs["ssl_cert_reqs"] = None
        pool = aioredis.BlockingConnectionPool.from_url(url, **kwargs)
        # from_pool: the client owns the pool, so aclose() closes it too.
        client = aioredis.Redis.from_pool(pool)
        # Forget clients of loops that have gone away (e.g. between tests).
        for old in [l for l in _clients if l.is_closed()]:
            del _clients[old]
        _clients[loop] = client
    return client


# --- Reading ----------------------------------------------------------------


def _summarize(conn_values):
    """Collapse connections into one entry per user, active if any tab is."""
    by_user = {}
    for raw in conn_values:
        if not raw:
            continue
        info = json.loads(raw)
        viewer = by_user.setdefault(
            info["u"], {"user_id": info["u"], "name": info["n"], "active": False}
        )
        viewer["active"] = viewer["active"] or bool(info["a"])
    return sorted(by_user.values(), key=lambda v: (not v["active"], v["name"].lower()))


async def _prune(r, puzzle_id, now=None):
    """Drop connections not seen within the TTL. Returns how many went."""
    cutoff = (now or time.time()) - ttl_seconds()
    stale = await r.zrangebyscore(puzzle_key(puzzle_id), "-inf", cutoff)
    if not stale:
        return 0
    pipe = r.pipeline()
    pipe.zrem(puzzle_key(puzzle_id), *stale)
    pipe.hdel(conns_key(puzzle_id), *stale)
    await pipe.execute()
    return len(stale)


async def viewers(puzzle_id):
    r = redis_client()
    await _prune(r, puzzle_id)
    members = await r.zrange(puzzle_key(puzzle_id), 0, -1)
    if not members:
        return []
    return _summarize(await r.hmget(conns_key(puzzle_id), members))


async def hunt_viewers(hunt_id):
    """{puzzle_id: [viewer, ...]} for every puzzle in the hunt with viewers."""
    r = redis_client()
    result = {}
    for puzzle_id in await r.smembers(hunt_puzzles_key(hunt_id)):
        puzzle_viewers = await viewers(puzzle_id)
        if puzzle_viewers:
            result[int(puzzle_id)] = puzzle_viewers
        else:
            await r.srem(hunt_puzzles_key(hunt_id), puzzle_id)
    return result


# --- Writing ----------------------------------------------------------------


def member_id(user_id, conn_id):
    return f"{user_id}:{conn_id}"


async def touch(hunt_id, puzzle_id, user_id, name, conn_id, active=True):
    """
    Record that a connection is on a puzzle (a join or a heartbeat). Broadcasts
    only if the set of viewers or someone's active/idle state changed.
    """
    r = redis_client()
    member = member_id(user_id, conn_id)
    value = json.dumps({"u": user_id, "n": name, "a": 1 if active else 0})
    expire = ttl_seconds() * 2
    pipe = r.pipeline()
    pipe.hget(conns_key(puzzle_id), member)
    pipe.zadd(puzzle_key(puzzle_id), {member: time.time()})
    pipe.hset(conns_key(puzzle_id), member, value)
    pipe.expire(puzzle_key(puzzle_id), expire)
    pipe.expire(conns_key(puzzle_id), expire)
    pipe.sadd(hunt_puzzles_key(hunt_id), puzzle_id)
    pipe.expire(hunt_puzzles_key(hunt_id), 24 * 3600)
    previous = (await pipe.execute())[0]
    pruned = await _prune(r, puzzle_id)
    if previous != value or pruned:
        await request_broadcast(hunt_id, puzzle_id)


async def leave(hunt_id, puzzle_id, user_id, conn_id):
    r = redis_client()
    member = member_id(user_id, conn_id)
    pipe = r.pipeline()
    pipe.zrem(puzzle_key(puzzle_id), member)
    pipe.hdel(conns_key(puzzle_id), member)
    removed = (await pipe.execute())[0]
    if removed:
        await request_broadcast(hunt_id, puzzle_id)


async def sweep_hunt(hunt_id):
    """
    Drop timed-out connections across a hunt and broadcast what changed. Run
    periodically by open dashboards, so a puzzle nobody is heartbeating on
    still counts down. Only one process sweeps a hunt at a time.
    """
    r = redis_client()
    if not await r.set(sweep_key(hunt_id), 1, nx=True, ex=ttl_seconds() // 3 or 1):
        return
    for puzzle_id in await r.smembers(hunt_puzzles_key(hunt_id)):
        if await _prune(r, puzzle_id):
            await request_broadcast(hunt_id, puzzle_id)


# --- Broadcasting -----------------------------------------------------------

# Hunts with a delayed flush scheduled in this process, and the tasks
# themselves (kept referenced so they aren't garbage-collected mid-sleep).
_scheduled = set()
_tasks = set()


async def request_broadcast(hunt_id, puzzle_id):
    r = redis_client()
    pipe = r.pipeline()
    pipe.sadd(dirty_key(hunt_id), puzzle_id)
    pipe.expire(dirty_key(hunt_id), 60)
    await pipe.execute()
    await _flush_or_schedule(hunt_id)


async def _flush_or_schedule(hunt_id):
    r = redis_client()
    interval_ms = _setting("PRESENCE_BROADCAST_INTERVAL_MS", 1000)
    if interval_ms <= 0 or await r.set(
        throttle_key(hunt_id), 1, nx=True, px=interval_ms
    ):
        await flush(hunt_id)
        return
    if hunt_id in _scheduled:
        return
    _scheduled.add(hunt_id)
    task = asyncio.ensure_future(_delayed_flush(hunt_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _delayed_flush(hunt_id):
    r = redis_client()
    try:
        wait_ms = await r.pttl(throttle_key(hunt_id))
        await asyncio.sleep(max(wait_ms, 20) / 1000)
    finally:
        _scheduled.discard(hunt_id)
    if await r.scard(dirty_key(hunt_id)):
        await _flush_or_schedule(hunt_id)


async def flush(hunt_id):
    """Send the current viewers of every dirty puzzle in the hunt."""
    r = redis_client()
    pipe = r.pipeline()
    pipe.smembers(dirty_key(hunt_id))
    pipe.delete(dirty_key(hunt_id))
    dirty = (await pipe.execute())[0]
    layer = get_channel_layer()
    for puzzle_id in dirty:
        puzzle_viewers = await viewers(puzzle_id)
        if not puzzle_viewers:
            await r.srem(hunt_puzzles_key(hunt_id), puzzle_id)
        message = {
            "type": "viewers.update",
            "puzzle_id": int(puzzle_id),
            "viewers": puzzle_viewers,
        }
        await layer.group_send(hunt_group(hunt_id), message)
        await layer.group_send(puzzle_group(puzzle_id), message)
