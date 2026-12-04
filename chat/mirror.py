"""Two-way chat between a puzzle's Discord text channel and its puzzle page.

Everything here is synchronous Django code. The Discord bot calls it through
sync_to_async, Celery and the API call it directly. Incoming messages are in
Discord's own JSON shape (as the REST API and gateway send them), so live
events, history backfill and tests all go through the same parser.

Each change is stored as a ChatMessage and sent to the puzzle's websocket
group (see realtime.consumers.PuzzleConsumer.chat_message).
"""

import logging
import re
import time
from datetime import datetime, timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from puzzles.models import Puzzle

from .models import ChatMessage
from .service import ChatServiceError, RateLimited, WebhookGone

logger = logging.getLogger(__name__)

DISCORD_CDN = "https://cdn.discordapp.com"
# Message types a person (or bot) actually wrote: DEFAULT, REPLY, and slash /
# context-menu command responses. Joins, pin notices etc. are skipped.
CHAT_MESSAGE_TYPES = {0, 19, 20, 23}
HISTORY_LIMIT = 100
# Don't refetch an empty channel's history more than this often.
BACKFILL_COOLDOWN_SECONDS = 10 * 60
MAX_CONTENT_LENGTH = 2000
# A Cardboard message still pending after this long is treated as stuck: the
# page offers "Retry", and the retry endpoint accepts it.
STALE_PENDING_SECONDS = 20
# How long send_chat_message holds its per-message lock (longer than the
# task's time limit, so a killed task's lock still expires).
SEND_LOCK_SECONDS = 90


def chat_group(puzzle_id):
    return f"puzzle-chat.{puzzle_id}"


# Parsing Discord JSON


def parse_timestamp(value):
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def avatar_url(user):
    user_id = user.get("id")
    avatar = user.get("avatar")
    if user_id and avatar:
        ext = "gif" if avatar.startswith("a_") else "png"
        return f"{DISCORD_CDN}/avatars/{user_id}/{avatar}.{ext}?size=64"
    try:
        index = (int(user_id) >> 22) % 6
    except (TypeError, ValueError):
        index = 0
    return f"{DISCORD_CDN}/embed/avatars/{index}.png"


def display_name(user, member=None):
    """Server nickname, then display name, then username."""
    member = member or user.get("member") or {}
    return (
        member.get("nick")
        or user.get("global_name")
        or user.get("username")
        or "Unknown"
    )


def parse_attachments(attachments):
    return [
        {
            "url": a.get("url", ""),
            "filename": a.get("filename", ""),
            "content_type": a.get("content_type", ""),
            "width": a.get("width"),
            "height": a.get("height"),
        }
        for a in attachments or []
        if a.get("url")
    ]


def parse_embeds(embeds):
    parsed = []
    for e in embeds or []:
        embed = {
            "title": e.get("title", ""),
            "description": e.get("description", ""),
            "url": e.get("url", ""),
            "fields": [
                {"name": f.get("name", ""), "value": f.get("value", "")}
                for f in e.get("fields") or []
            ],
        }
        if e.get("type") == "image" and e.get("thumbnail", {}).get("url"):
            embed["image"] = e["thumbnail"]["url"]
        elif e.get("image", {}).get("url"):
            embed["image"] = e["image"]["url"]
        if any(embed.values()):
            parsed.append(embed)
    return parsed


def parse_mentions(mentions):
    return {str(u["id"]): display_name(u) for u in mentions or [] if u.get("id")}


def puzzle_for_channel(channel_id):
    if not channel_id:
        return None
    return (
        Puzzle.objects.select_related("chat_room", "hunt")
        .filter(chat_room__text_channel_id=str(channel_id))
        .first()
    )


def _is_our_webhook(data, puzzle):
    webhook_id = data.get("webhook_id")
    return bool(webhook_id) and str(webhook_id) == (puzzle.chat_room.webhook_id or "")


def _content_fields(data):
    """The fields of a message (create or update) that are present in data."""
    fields = {}
    if "content" in data:
        fields["content"] = data.get("content") or ""
    if "attachments" in data:
        fields["attachments"] = parse_attachments(data["attachments"])
    if "embeds" in data:
        fields["embeds"] = parse_embeds(data["embeds"])
    if "mentions" in data:
        fields["mentions"] = parse_mentions(data["mentions"])
    if "pinned" in data:
        fields["pinned"] = bool(data["pinned"])
    if data.get("edited_timestamp"):
        fields["edited_at"] = parse_timestamp(data["edited_timestamp"])
    return fields


# Discord -> Cardboard


def record_discord_message(data, puzzle=None, from_history=False, notify=True):
    """Stores a message posted in Discord. Returns the ChatMessage, or None if
    it isn't one we mirror (not a puzzle channel, a system message, or our own
    webhook's echo of a message sent from Cardboard).

    from_history: the message comes from a REST fetch (backfill or pins), so
    our own webhook's messages are kept too; they're real history.
    """
    puzzle = puzzle or puzzle_for_channel(data.get("channel_id"))
    if puzzle is None or puzzle.chat_room is None:
        return None
    if data.get("type", 0) not in CHAT_MESSAGE_TYPES:
        return None
    if _is_our_webhook(data, puzzle) and not from_history:
        # Sent from Cardboard; send_chat_message stores the id itself.
        return None

    message_id = str(data["id"])
    existing = ChatMessage.objects.filter(discord_message_id=message_id).first()
    if existing:
        return _apply_update(existing, data, notify=notify)

    author = data.get("author") or {}
    is_ours = _is_our_webhook(data, puzzle)
    try:
        with transaction.atomic():
            message = ChatMessage.objects.create(
                puzzle=puzzle,
                source=ChatMessage.Source.DISCORD,
                status=ChatMessage.Status.SENT,
                discord_message_id=message_id,
                author_discord_id=str(author.get("id", "")),
                author_name=display_name(author, data.get("member"))[:100],
                author_avatar_url=avatar_url(author),
                # Our webhook speaks for people.
                author_is_bot=bool(author.get("bot")) and not is_ours,
                created_at=parse_timestamp(data.get("timestamp")) or timezone.now(),
                **{
                    "content": "",
                    "attachments": [],
                    "embeds": [],
                    "mentions": {},
                    **_content_fields(data),
                },
            )
    except IntegrityError:
        # Stored meanwhile by another path (e.g. live event during backfill).
        existing = ChatMessage.objects.get(discord_message_id=message_id)
        return _apply_update(existing, data, notify=notify)

    if notify:
        broadcast(message)
    return message


def _apply_update(message, data, notify=True):
    fields = _content_fields(data)
    changed = [k for k, v in fields.items() if getattr(message, k) != v]
    if not changed:
        return message
    for key in changed:
        setattr(message, key, fields[key])
    message.save(update_fields=changed)
    if notify:
        broadcast(message)
    return message


def record_discord_edit(data):
    """A MESSAGE_UPDATE (possibly partial). Only updates stored messages."""
    message = (
        ChatMessage.objects.select_related("puzzle")
        .filter(discord_message_id=str(data.get("id")))
        .first()
    )
    if message is None:
        return None
    return _apply_update(message, data)


def record_discord_delete(message_id):
    message = ChatMessage.objects.filter(
        discord_message_id=str(message_id), deleted_at__isnull=True
    ).first()
    if message is None:
        return None
    message.deleted_at = timezone.now()
    message.pinned = False
    message.save(update_fields=["deleted_at", "pinned"])
    broadcast(message)
    return message


def sync_pins(channel_id, pinned_messages):
    """Makes the stored pinned flags match Discord's list of pins."""
    puzzle = puzzle_for_channel(channel_id)
    if puzzle is None:
        return
    pinned_ids = set()
    for data in pinned_messages:
        data = {**data, "pinned": True, "channel_id": str(channel_id)}
        if record_discord_message(data, puzzle=puzzle, from_history=True):
            pinned_ids.add(str(data["id"]))
    for message in ChatMessage.objects.filter(puzzle=puzzle, pinned=True).exclude(
        discord_message_id__in=pinned_ids
    ):
        message.pinned = False
        message.save(update_fields=["pinned"])
        broadcast(message)


def backfill_history(puzzle):
    """If nothing is stored for the puzzle yet, fetches the channel's last 100
    messages and its pins from Discord. Returns how many were stored."""
    room = puzzle.chat_room
    if room is None or not room.text_channel_id:
        return 0
    if ChatMessage.objects.filter(puzzle=puzzle).exists():
        return 0
    if not cache.add(f"chat-backfill:{puzzle.id}", 1, BACKFILL_COOLDOWN_SECONDS):
        return 0

    service = room.get_service()
    history = service.get_channel_messages(room.text_channel_id, HISTORY_LIMIT) or []
    pins = service.get_pinned_messages(room.text_channel_id) or []
    pinned_ids = {str(p["id"]) for p in pins}
    by_id = {str(m["id"]): m for m in history}
    for pin in pins:
        by_id.setdefault(str(pin["id"]), pin)

    stored = 0
    for data in by_id.values():
        data = {
            **data,
            "channel_id": room.text_channel_id,
            "pinned": str(data["id"]) in pinned_ids,
        }
        if record_discord_message(data, puzzle=puzzle, from_history=True, notify=False):
            stored += 1
    return stored


# Cardboard -> Discord


def google_avatar(user):
    social = user.social_auth.filter(provider="google-oauth2").first()
    if social and isinstance(social.extra_data, dict):
        return social.extra_data.get("picture") or ""
    return ""


def user_display_name(user):
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.username


def webhook_username(name):
    """Discord rejects webhook names containing "discord" or "clyde", or
    that are "everyone"/"here", and caps them at 80 characters."""
    name = re.sub(r"(?i)discord", "Dscord", name or "")
    name = re.sub(r"(?i)clyde", "Clyd3", name).strip()
    if not name or name.lower() in ("everyone", "here"):
        name = "Cardboard user"
    return name[:80]


def create_outgoing(puzzle, user, content, nonce=""):
    message = ChatMessage.objects.create(
        puzzle=puzzle,
        source=ChatMessage.Source.CARDBOARD,
        status=ChatMessage.Status.PENDING,
        client_nonce=nonce[:64],
        author=user,
        author_name=user_display_name(user)[:100],
        author_avatar_url=google_avatar(user)[:500],
        content=content,
        created_at=timezone.now(),
    )
    broadcast(message)
    return message


def mark_failed(message):
    message.status = ChatMessage.Status.FAILED
    message.save(update_fields=["status"])
    broadcast(message)
    return message


def queue_send(message):
    """Queues the Discord send. If the task queue can't be reached, the
    message fails now rather than sitting at "Sending…" forever."""
    from chat.tasks import send_chat_message

    try:
        send_chat_message.delay(message.id)
    except Exception:
        logger.exception("Couldn't queue chat message %s for sending", message.id)
        mark_failed(message)


def can_retry(message):
    """Failed messages, and ones stuck pending (say a lost task), can be
    sent again. send_chat_message's lock and status check keep a late
    original task and the retry from both posting."""
    if message.source != ChatMessage.Source.CARDBOARD:
        return False
    if message.status == ChatMessage.Status.FAILED:
        return True
    return (
        message.status == ChatMessage.Status.PENDING
        and timezone.now() - message.created_at
        >= timedelta(seconds=STALE_PENDING_SECONDS)
    )


def retry(message):
    message.status = ChatMessage.Status.PENDING
    message.save(update_fields=["status"])
    broadcast(message)
    transaction.on_commit(lambda: queue_send(message))
    return message


def deliver(message):
    """Posts a pending Cardboard message to Discord through the channel's
    webhook (making one if needed, and once more if Discord says it's gone).
    Marks the message SENT or FAILED and broadcasts it. Never raises: any
    error at all ends in FAILED, so the page shows "Not sent. Retry"."""
    room = message.puzzle.chat_room
    try:
        if room is None or not room.text_channel_id:
            raise ChatServiceError("puzzle has no Discord channel")
        result = _execute(room, message)
    except ChatServiceError as e:
        logger.warning("Chat message %s not sent: %s", message.id, e)
        return mark_failed(message)
    except Exception:
        # Network errors outside the service's handling, an unreadable token,
        # Celery's soft time limit, bugs: still fail visibly.
        logger.exception("Chat message %s not sent: unexpected error", message.id)
        return mark_failed(message)

    discord_id = str(result["id"])
    with transaction.atomic():
        # A history backfill may have stored the echo already; ours wins.
        ChatMessage.objects.filter(discord_message_id=discord_id).exclude(
            pk=message.pk
        ).delete()
        message.discord_message_id = discord_id
        message.status = ChatMessage.Status.SENT
        message.save(update_fields=["discord_message_id", "status"])
    broadcast(message)
    return message


def _execute(room, message, attempts=3):
    service = room.get_service()
    username = webhook_username(message.author_name)
    for attempt in range(attempts):
        webhook_id, token = room.ensure_webhook()
        if not webhook_id:
            raise ChatServiceError("couldn't create a webhook (Manage Webhooks?)")
        try:
            return service.execute_webhook(
                webhook_id,
                token,
                message.content,
                username,
                message.author_avatar_url or None,
            )
        except WebhookGone:
            room.webhook_id = None
            room.webhook_token_encrypted = ""
            room.save(update_fields=["webhook_id", "webhook_token_encrypted"])
        except RateLimited as e:
            if attempt == attempts - 1 or e.retry_after > 10:
                raise
            time.sleep(e.retry_after)
    raise ChatServiceError("gave up after retries")


# Output


def serialize(message):
    deleted = message.deleted_at is not None
    return {
        "id": message.id,
        "nonce": message.client_nonce,
        "source": message.source,
        "status": message.status,
        "discord_message_id": message.discord_message_id,
        "author": {
            "name": message.author_name,
            "avatar_url": message.author_avatar_url,
            "user_id": message.author_id,
            "is_bot": message.author_is_bot,
        },
        "content": "" if deleted else message.content,
        "attachments": [] if deleted else message.attachments,
        "embeds": [] if deleted else message.embeds,
        "mentions": message.mentions,
        "pinned": message.pinned,
        "created_at": message.created_at.isoformat(),
        "edited_at": message.edited_at.isoformat() if message.edited_at else None,
        "deleted": deleted,
    }


def recent_messages(puzzle, limit=200):
    """The latest messages, oldest first, plus any older pinned ones."""
    latest = list(
        ChatMessage.objects.filter(puzzle=puzzle).order_by("-created_at", "-id")[:limit]
    )
    ids = {m.id for m in latest}
    older_pins = ChatMessage.objects.filter(
        puzzle=puzzle, pinned=True, deleted_at__isnull=True
    ).exclude(id__in=ids)
    messages = sorted([*latest, *older_pins], key=lambda m: (m.created_at, m.id))
    return messages


def broadcast(message):
    """Sends the message to everyone with the puzzle page open."""
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            chat_group(message.puzzle_id),
            {"type": "chat.message", "message": serialize(message)},
        )
    except Exception:
        # The message is stored; open pages will see it on their next load.
        logger.exception("Chat broadcast failed for message %s", message.id)
