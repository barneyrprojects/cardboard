"""The team's Discord announcements channel, mirrored into Cardboard.

A hunt names the channel in its settings (discord_team_announcements_channel_id).
The bot passes every post, edit and delete there to these functions; they're
stored as Announcements and pushed to everyone with the hunt open (the
`announcements.<hunt_id>` websocket group), whose pages pop new ones up.
"""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from hunts.models import Hunt

from . import mirror
from .models import Announcement, AnnouncementReadMarker

logger = logging.getLogger(__name__)

HISTORY_LIMIT = 50
BACKFILL_COOLDOWN_SECONDS = 10 * 60


def announcements_group(hunt_id):
    return f"announcements.{hunt_id}"


def hunts_for_channel(channel_id):
    if not channel_id:
        return []
    return list(
        Hunt.objects.filter(
            settings__discord_team_announcements_channel_id=str(channel_id)
        )
    )


def _content_fields(data):
    fields = {}
    if "content" in data:
        fields["content"] = data.get("content") or ""
    if "attachments" in data:
        fields["attachments"] = mirror.parse_attachments(data["attachments"])
    if "embeds" in data:
        fields["embeds"] = mirror.parse_embeds(data["embeds"])
    if "mentions" in data:
        fields["mentions"] = mirror.parse_mentions(data["mentions"])
    if data.get("edited_timestamp"):
        fields["edited_at"] = mirror.parse_timestamp(data["edited_timestamp"])
    return fields


def record_post(data, hunts=None, notify=True):
    """Stores a post in an announcements channel, once per hunt using that
    channel. Returns the Announcements created or updated."""
    if data.get("type", 0) not in mirror.CHAT_MESSAGE_TYPES:
        return []
    hunts = hunts if hunts is not None else hunts_for_channel(data.get("channel_id"))
    author = data.get("author") or {}
    message_id = str(data["id"])
    results = []
    for hunt in hunts:
        existing = Announcement.objects.filter(
            hunt=hunt, discord_message_id=message_id
        ).first()
        if existing:
            results.append(_apply_update(existing, data, notify))
            continue
        try:
            with transaction.atomic():
                announcement = Announcement.objects.create(
                    hunt=hunt,
                    discord_message_id=message_id,
                    author_name=mirror.display_name(author, data.get("member"))[:100],
                    author_avatar_url=mirror.avatar_url(author),
                    created_at=mirror.parse_timestamp(data.get("timestamp"))
                    or timezone.now(),
                    **{
                        "content": "",
                        "attachments": [],
                        "embeds": [],
                        "mentions": {},
                        **_content_fields(data),
                    },
                )
        except IntegrityError:
            existing = Announcement.objects.get(
                hunt=hunt, discord_message_id=message_id
            )
            results.append(_apply_update(existing, data, notify))
            continue
        if notify:
            broadcast(announcement, is_new=True)
        results.append(announcement)
    return results


def _apply_update(announcement, data, notify=True):
    fields = _content_fields(data)
    changed = [k for k, v in fields.items() if getattr(announcement, k) != v]
    if changed:
        for key in changed:
            setattr(announcement, key, fields[key])
        announcement.save(update_fields=changed)
        if notify:
            broadcast(announcement)
    return announcement


def record_edit(data):
    return [
        _apply_update(a, data)
        for a in Announcement.objects.filter(discord_message_id=str(data.get("id")))
    ]


def record_delete(message_id):
    deleted = []
    for announcement in Announcement.objects.filter(
        discord_message_id=str(message_id), deleted_at__isnull=True
    ):
        announcement.deleted_at = timezone.now()
        announcement.save(update_fields=["deleted_at"])
        broadcast(announcement)
        deleted.append(announcement)
    return deleted


def backfill(hunt):
    """The first time a hunt's announcements are asked for, fetches the
    channel's recent posts. Returns how many were stored."""
    channel_id = hunt.settings.discord_team_announcements_channel_id
    if not channel_id or Announcement.objects.filter(hunt=hunt).exists():
        return 0
    if not cache.add(
        f"announcements-backfill:{hunt.id}:{channel_id}",
        1,
        BACKFILL_COOLDOWN_SECONDS,
    ):
        return 0
    if not getattr(settings, "CHAT_DEFAULT_SERVICE", None):
        return 0
    service = settings.CHAT_SERVICES[settings.CHAT_DEFAULT_SERVICE].get_instance()
    history = service.get_channel_messages(channel_id, HISTORY_LIMIT) or []
    stored = 0
    for data in history:
        data = {**data, "channel_id": channel_id}
        stored += len(record_post(data, hunts=[hunt], notify=False))
    return stored


# Read state


def last_read_id(user, hunt):
    marker = AnnouncementReadMarker.objects.filter(user=user, hunt=hunt).first()
    return marker.last_read_id if marker else 0


def mark_read(user, hunt, up_to_id):
    marker, _ = AnnouncementReadMarker.objects.get_or_create(user=user, hunt=hunt)
    if up_to_id > marker.last_read_id:
        marker.last_read_id = up_to_id
        marker.save(update_fields=["last_read_id"])
    return marker.last_read_id


def mark_existing_read(user, hunt):
    """For someone seeing announcements for the first time: don't pop up the
    whole history at them, only what's posted from now on."""
    if AnnouncementReadMarker.objects.filter(user=user, hunt=hunt).exists():
        return
    latest = Announcement.objects.filter(hunt=hunt).order_by("-id").first()
    AnnouncementReadMarker.objects.create(
        user=user, hunt=hunt, last_read_id=latest.id if latest else 0
    )


# Output


def serialize(announcement):
    deleted = announcement.deleted_at is not None
    return {
        "id": announcement.id,
        "hunt_id": announcement.hunt_id,
        "author": {
            "name": announcement.author_name,
            "avatar_url": announcement.author_avatar_url,
        },
        "content": "" if deleted else announcement.content,
        "attachments": [] if deleted else announcement.attachments,
        "embeds": [] if deleted else announcement.embeds,
        "mentions": announcement.mentions,
        "created_at": announcement.created_at.isoformat(),
        "edited_at": (
            announcement.edited_at.isoformat() if announcement.edited_at else None
        ),
        "deleted": deleted,
    }


def broadcast(announcement, is_new=False):
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            announcements_group(announcement.hunt_id),
            {
                "type": "announcement.update",
                "announcement": serialize(announcement),
                "is_new": is_new,
            },
        )
    except Exception:
        logger.exception("Announcement broadcast failed for %s", announcement.id)
