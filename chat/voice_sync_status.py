"""
The outcome of the last "Sync voice rooms from Discord" for a hunt, kept in
the cache so the hunt's edit page can say what happened. The sync runs in
Celery, so without this a failure (or a worker that isn't running) looks
exactly like success: the page just shows the old rooms.
"""

from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime

QUEUED = "queued"
OK = "ok"
ERROR = "error"

# A sync still "queued" after this long means no worker picked it up.
STUCK_AFTER = timedelta(seconds=30)
_KEEP_FOR = 7 * 24 * 3600


def _key(hunt_id):
    return f"voice-rooms-sync:{hunt_id}"


def set_status(hunt_id, state, message=""):
    cache.set(
        _key(hunt_id),
        {"state": state, "message": message, "at": timezone.now().isoformat()},
        _KEEP_FOR,
    )


def get_status(hunt_id):
    """{"state", "message", "at": datetime, "stuck": bool} or None."""
    status = cache.get(_key(hunt_id))
    if not status:
        return None
    at = parse_datetime(status["at"])
    return {
        **status,
        "at": at,
        "stuck": status["state"] == QUEUED and timezone.now() - at > STUCK_AFTER,
    }
