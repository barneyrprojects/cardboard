import logging
from datetime import datetime, timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Prefetch

from answers.models import Answer
from cardboard.settings import TaskPriority
from hunts.models import Hunt
from puzzles.models import Puzzle
from puzzles.puzzle_tag import PuzzleTag

logger = logging.getLogger(__name__)


def _get_puzzles_queryset(include_deleted=False):
    if include_deleted:
        manager = Puzzle.global_objects
    else:
        manager = Puzzle.objects

    return manager.select_related("chat_room").select_related("hunt__settings")


@shared_task(rate_limit="6/m", acks_late=True, priority=TaskPriority.HIGH.value)
def announce_puzzle_unlock(puzzle_id):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        msg = f"**{puzzle.name}** has been unlocked!"
        puzzle.chat_room.announce_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"announce_puzzle_unlock failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True, priority=TaskPriority.HIGH.value)
def create_channels_for_puzzle(puzzle_id):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.create_channels()
        msg = f"**{puzzle.name}** has been created!"
        puzzle.chat_room.send_and_pin_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"create_channels_for_puzzle failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def cleanup_puzzle_channels(puzzle_id):
    puzzle = (
        _get_puzzles_queryset(include_deleted=True)
        .prefetch_related(
            Prefetch(
                "guesses",
                queryset=Answer.objects.filter(status=Answer.CORRECT),
            )
        )
        .get(id=puzzle_id)
    )
    # check that puzzle wasn't unsolved between when task was queued and now
    with transaction.atomic():
        solved_time = puzzle.solved_time()
        if solved_time is None and not puzzle.is_deleted:
            return

        puzzle.chat_room.delete_channels(check_if_used=True)


# Disco-py actually kills the process when it is rate limited instead of throwing an exception
# acks_late=True and CELERY_TASK_REJECT_ON_WORKER_LOST in settings requeues those tasks
# the rate limit makes it wait. This is indeed really jank.
# TODO(#565): replace this rate limiting with global discord API rate limit
@shared_task(rate_limit="6/m", acks_late=True, priority=TaskPriority.LOW.value)
def handle_puzzle_meta_change(puzzle_id):
    """
    handles when the set of a puzzle's metas has changed OR the puzzle itself has toggled its is_meta state.
    """
    puzzle = _get_puzzles_queryset().prefetch_related("metas").get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.update_category()
    except Exception as e:
        logger.exception(f"handle_puzzle_meta_change failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_puzzle_solved(puzzle_id, answer_text):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.archive_channels()
        msg = f"**{puzzle.name}** has been solved with `{answer_text}`!"
        puzzle.chat_room.send_and_announce_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"handle_puzzle_solved failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_puzzle_unsolved(puzzle_id):
    puzzle = _get_puzzles_queryset().prefetch_related("metas").get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.unarchive_channels()
        puzzle.chat_room.create_channels()
        msg = f"**{puzzle.name}** is no longer solved!"
        puzzle.chat_room.send_and_announce_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"handle_puzzle_unsolved failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_tag_added(puzzle_id, tag_name):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.handle_tag_added(puzzle, tag_name)
    except Exception as e:
        logger.exception(f"handle_tag_added failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_tag_removed(puzzle_id, tag_name):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.handle_tag_removed(puzzle, tag_name)
    except Exception as e:
        logger.exception(f"handle_tag_removed failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_answer_change(puzzle_id, old_answer, new_answer):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        msg = (
            f"**{puzzle.name}**'s answer changed from `{old_answer}` to `{new_answer}`."
        )
        puzzle.chat_room.send_and_announce_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"handle_answer_change failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_puzzle_rename(puzzle_id, old_name, new_name):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.handle_puzzle_rename(new_name)
        msg = f"**{old_name}** has been renamed to **{new_name}**."
        puzzle.chat_room.send_and_announce_message_with_embedded_urls(msg, puzzle)
    except Exception as e:
        logger.exception(f"handle_puzzle_rename failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_sheet_created(puzzle_id):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        msg = "Sheet has been created!"
        puzzle.chat_room.send_message(
            msg, embedded_urls={"Sheet": puzzle.sheet}, pin=True
        )
    except Exception as e:
        logger.exception(f"handle_sheet_created failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_priority_change(puzzle_id, old_priority, new_priority):
    puzzle = _get_puzzles_queryset().get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.handle_priority_change(
            Puzzle.Priority(old_priority).label, Puzzle.Priority(new_priority).label
        )
    except Exception as e:
        logger.exception(f"handle_priority_change failed with error: {e}")


@shared_task(rate_limit="6/m", acks_late=True)
def handle_voice_room_change(puzzle_id):
    puzzle = _get_puzzles_queryset().select_related("voice_room").get(id=puzzle_id)
    if not puzzle.chat_room:
        return
    try:
        puzzle.chat_room.handle_voice_room_change(puzzle.voice_room)
    except Exception as e:
        logger.exception(f"handle_voice_room_change failed with error: {e}")


@shared_task(acks_late=True)
def sync_voice_rooms(hunt_id, service_name):
    """Mirrors the voice channels in the hunt's voice rooms category into
    VoiceRoom rows: adds new ones (with a permanent invite), renames and
    reorders existing ones, and removes rooms whose channel is gone."""
    from django.conf import settings

    from chat import voice_sync_status
    from chat.models import VoiceRoom

    hunt = Hunt.objects.select_related("settings").get(pk=hunt_id)
    guild_id = hunt.settings.discord_guild_id
    category = hunt.settings.discord_voice_rooms_category
    if not guild_id:
        logger.warning(f"Can't sync voice rooms for {hunt}: no Discord guild ID set")
        voice_sync_status.set_status(
            hunt_id, voice_sync_status.ERROR, "No Discord guild ID is set."
        )
        return

    service = settings.CHAT_SERVICES[service_name].get_instance()
    channels = service.list_voice_channels(guild_id, category)
    if channels is None:
        logger.warning(f"Couldn't list Discord voice channels for {hunt}")
        voice_sync_status.set_status(
            hunt_id,
            voice_sync_status.ERROR,
            "Discord didn't return this server's channels. Check the guild ID, "
            "and that the bot has been added to that server.",
        )
        return

    if not channels:
        # Most likely the category name doesn't match. Keep the rooms we have
        # rather than wiping them, and say which categories do exist.
        try:
            categories = service.list_category_names(guild_id)
        except NotImplementedError:
            categories = None
        hint = (
            " Categories in that server: "
            + ", ".join(f'"{name}"' for name in categories)
            + "."
            if categories
            else ""
        )
        voice_sync_status.set_status(
            hunt_id,
            voice_sync_status.ERROR,
            f'No voice channels found in a category named "{category}" '
            f"(case doesn't matter), so nothing was changed.{hint}",
        )
        return

    with transaction.atomic():
        # One sync per hunt at a time. Several queued clicks used to run in
        # parallel, each try to create the same rooms, and all but one fail
        # on the unique (hunt, channel_id) constraint.
        Hunt.objects.select_for_update().filter(pk=hunt_id).first()
        existing = {r.channel_id: r for r in VoiceRoom.objects.filter(hunt=hunt)}
        seen = set()
        for channel in channels:
            seen.add(channel["id"])
            room = existing.get(channel["id"])
            if room is None:
                room = VoiceRoom(
                    hunt=hunt, service=service_name, channel_id=channel["id"]
                )
            room.name = channel["name"]
            room.position = channel.get("position", 0)
            if not room.invite_url:
                room.invite_url = (
                    service.create_channel_url(guild_id, channel["id"], is_audio=True)
                    or ""
                )
            room.save()

        # Puzzles in a deleted room fall back to no room (on_delete=SET_NULL).
        VoiceRoom.objects.filter(hunt=hunt).exclude(channel_id__in=seen).delete()

    voice_sync_status.set_status(
        hunt_id,
        voice_sync_status.OK,
        f'Found {len(seen)} voice channel{"" if len(seen) == 1 else "s"} '
        f'in the "{category}" category.',
    )
    logger.info(f"Synced {len(seen)} voice rooms for {hunt}")


@shared_task(rate_limit="6/m", acks_late=True)
def sync_roles(hunt_slug, service_name):
    from django.conf import settings

    from chat.models import ChatRole

    hunt = Hunt.get_object_or_404(slug=hunt_slug)

    chat_service = settings.CHAT_SERVICES[service_name].get_instance()
    guild_id = hunt.settings.discord_guild_id

    discord_roles_by_name = {r["name"]: r for r in chat_service.get_all_roles(guild_id)}

    cardboard_tags = PuzzleTag.objects.filter(hunt=hunt)
    existing_chat_roles = ChatRole.objects.filter(hunt=hunt)

    default_tag_names = {n[0] for n in PuzzleTag.DEFAULT_TAGS}
    excluded_role_tags = set(PuzzleTag.RESERVED_TAG_COLORS.keys()) | {
        "slog",
        "grunt work",
    }

    for tag in cardboard_tags:
        if tag.name not in default_tag_names or tag.name.lower() in excluded_role_tags:
            continue

        # Create corresponding Discord tag, if needed
        if tag.name not in discord_roles_by_name:
            discord_tag_color = int(tag.color.lstrip("#"), 16)
            new_role_info = chat_service.create_role(
                guild_id, tag.name, discord_tag_color
            )
            discord_roles_by_name[tag.name] = new_role_info
            logger.info(f"Created new Discord role {tag.name}")

        # Copy tag info into a ChatRole
        existing_chat_role = existing_chat_roles.filter(name=tag.name)
        if existing_chat_role.exists():
            obj = existing_chat_role.first()
            if obj.role_id != discord_roles_by_name[tag.name]["id"]:
                obj.role_id = discord_roles_by_name[tag.name]["id"]
                obj.save()
        else:
            obj = ChatRole(
                hunt=hunt,
                name=tag.name,
                role_id=discord_roles_by_name[tag.name]["id"],
            )
            obj.save()


# Not rate limited like the channel tasks above: people are waiting for these,
# and Discord's webhook limit (about 5 per 2s per webhook) is handled in
# chat.mirror.deliver.
# The soft limit (under CELERY_TASK_TIME_LIMIT's hard kill) raises inside
# deliver, which then marks the message FAILED instead of leaving it pending.
@shared_task(acks_late=True, priority=TaskPriority.HIGH.value, soft_time_limit=45)
def send_chat_message(message_id):
    from django.core.cache import cache

    from chat import mirror
    from chat.models import ChatMessage

    # One line per pickup, so the worker's logs show whether it got the task.
    logger.info("send_chat_message start id=%s", message_id)

    # A retried message can have two tasks queued (the original, late, and
    # the retry). Only one sends; the other sees it's no longer pending.
    lock = f"chat-send:{message_id}"
    try:
        locked = cache.add(lock, 1, mirror.SEND_LOCK_SECONDS)
    except Exception:
        logger.exception("send_chat_message id=%s: cache unavailable", message_id)
        locked = None  # Send anyway; a rare duplicate beats never sending.
    if locked is False:
        logger.info("send_chat_message id=%s: already being sent", message_id)
        return
    try:
        message = (
            ChatMessage.objects.select_related("puzzle__chat_room")
            .filter(
                pk=message_id,
                source=ChatMessage.Source.CARDBOARD,
                status=ChatMessage.Status.PENDING,
            )
            .first()
        )
        if message is None:
            logger.info("send_chat_message id=%s: not pending, skipped", message_id)
            return
        mirror.deliver(message)
        logger.info(
            "send_chat_message done id=%s status=%s", message_id, message.status
        )
    finally:
        if locked:
            try:
                cache.delete(lock)
            except Exception:
                pass  # Expires by itself.
