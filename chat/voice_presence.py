"""Who is in which Discord voice channel, as reported by the bot.

The bot (see rundiscordbot) publishes a guild's occupancy whenever a voice
state changes, and every minute as a keepalive. It's kept in the cache with a
short timeout, so if the bot stops, the counts disappear instead of going
stale. Open dashboards and puzzle pages get changes through the
`voice.<hunt_id>` websocket group.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache

from hunts.models import Hunt

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 3 * 60


def voice_group(hunt_id):
    return f"voice.{hunt_id}"


def _key(guild_id):
    return f"voice-occupancy:{guild_id}"


def hunt_ids_for_guild(guild_id):
    return list(
        Hunt.objects.filter(settings__discord_guild_id=str(guild_id)).values_list(
            "id", flat=True
        )
    )


def publish(guild_id, occupancy, notify=True):
    """occupancy: {voice channel id: [display names]} for non-empty channels."""
    occupancy = {str(k): sorted(v) for k, v in occupancy.items() if v}
    previous = cache.get(_key(guild_id))
    cache.set(_key(guild_id), occupancy, TIMEOUT_SECONDS)
    if not notify or previous == occupancy:
        return
    layer = get_channel_layer()
    if layer is None:
        return
    for hunt_id in hunt_ids_for_guild(guild_id):
        try:
            async_to_sync(layer.group_send)(
                voice_group(hunt_id),
                {"type": "voice.occupancy", "channels": occupancy},
            )
        except Exception:
            logger.exception("Voice occupancy broadcast failed for %s", hunt_id)


def for_hunt(hunt_id):
    guild_id = (
        Hunt.objects.filter(pk=hunt_id)
        .values_list("settings__discord_guild_id", flat=True)
        .first()
    )
    if not guild_id:
        return {}
    return cache.get(_key(guild_id)) or {}
