"""The Discord bot: `!puzzles` commands, and the Discord side of the puzzle
page chat (see chat.mirror) and voice room occupancy (chat.voice_presence).

Run with `python manage.py rundiscordbot` (the `bot` process on Heroku, the
`bot` service in docker-compose). Needs the Message Content intent enabled
for the bot in the Discord developer portal.
"""

import asyncio
import logging

import discord
from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.models import Q

from chat import announcements, mirror, voice_presence
from hunts.models import Hunt
from puzzles.models import Puzzle
from puzzles.puzzle_tag import PuzzleTag

logger = logging.getLogger(__name__)

# How often voice occupancy is republished, so the cached copy (which expires
# after voice_presence.TIMEOUT_SECONDS) stays alive while the bot runs.
VOICE_KEEPALIVE_SECONDS = 60


def make_intents():
    intents = discord.Intents.none()
    intents.guilds = True
    intents.guild_messages = True
    intents.message_content = True
    intents.voice_states = True
    return intents


client = discord.Client(intents=make_intents())


def db(func):
    """Runs Django ORM code from the bot's event loop. The bot runs for days,
    so drop connections the database has closed before and after each call."""

    def wrapped(*args, **kwargs):
        close_old_connections()
        try:
            return func(*args, **kwargs)
        finally:
            close_old_connections()

    return sync_to_async(wrapped, thread_sensitive=True)


# Puzzle queries, kept synchronous so they can be tested directly.
def unsolved_puzzles(hunt):
    """Puzzles in progress: not solved, and not stuck (see stuck_puzzles)."""
    return Puzzle.objects.filter(
        hunt=hunt, status__in=[Puzzle.NEW, Puzzle.SOLVING, Puzzle.PENDING]
    ).select_related("chat_room", "hunt")


def new_puzzles(hunt):
    return Puzzle.objects.filter(hunt=hunt, status=Puzzle.NEW).select_related(
        "chat_room", "hunt"
    )


def priority_puzzles(hunt):
    """Unsolved puzzles marked High or Urgent, most urgent first."""
    return (
        Puzzle.objects.filter(
            hunt=hunt,
            status__in=Puzzle.UNSOLVED_STATUSES,
            priority__gte=Puzzle.Priority.HIGH,
        )
        .order_by("-priority", "name")
        .select_related("chat_room", "hunt")
    )


def solved_puzzles(hunt):
    return Puzzle.objects.filter(hunt=hunt, status=Puzzle.SOLVED).select_related(
        "chat_room", "hunt"
    )


def stuck_puzzles(hunt):
    return Puzzle.objects.filter(
        Q(hunt=hunt), Q(status=Puzzle.STUCK) | Q(status=Puzzle.EXTRACTION)
    ).select_related("chat_room", "hunt")


def tagged_puzzles(hunt, tag_names):
    return (
        Puzzle.objects.filter(hunt=hunt, tags__name__in=tag_names)
        .distinct()
        .select_related("chat_room", "hunt")
    )


def hunt_for_guild(guild_id):
    """The newest hunt set up for this Discord server, else BOT_ACTIVE_HUNT."""
    hunt = None
    if guild_id:
        hunt = (
            Hunt.objects.filter(settings__discord_guild_id=str(guild_id))
            .order_by("-id")
            .first()
        )
    if hunt is None and settings.BOT_ACTIVE_HUNT:
        hunt = Hunt.objects.filter(pk=settings.BOT_ACTIVE_HUNT).first()
    return hunt


def puzzle_links(puzzle):
    """Markdown links for a puzzle line in the bot's replies."""
    links = []
    if puzzle.url:
        links.append(f"[Puzzle]({puzzle.url})")
    links.append(
        f"[Cardboard]({settings.SITE_URL}/hunts/{puzzle.hunt.slug}/puzzles/{puzzle.id}/)"
    )
    if puzzle.sheet:
        links.append(f"[sheet]({settings.SITE_URL}/puzzles/s/{puzzle.id})")
    if puzzle.chat_room and puzzle.chat_room.text_channel_url:
        links.append(f"[chat]({puzzle.chat_room.text_channel_url})")
    return " ".join(links)


# Message response handlers
QUERIES = {
    "unsolved": (unsolved_puzzles, "Unsolved puzzles"),
    "new": (new_puzzles, "New puzzles (nobody on them yet)"),
    "priority": (priority_puzzles, "High-priority puzzles"),
    "solved": (solved_puzzles, "Solved puzzles"),
    "stuck": (stuck_puzzles, "Stuck puzzles"),
}


async def send_query(message, command):
    hunt = await db(hunt_for_guild)(message.guild.id if message.guild else None)
    if hunt is None:
        await message.channel.send("No hunt is set up for this Discord server.")
        return
    query, title = QUERIES[command]
    puzzles = await db(lambda: list(query(hunt)))()
    await send_puzzles(message, puzzles, title)


async def send_puzzles_tagged(message):
    tokens = message.content.split()
    if len(tokens) < 3:
        await send_tags(message)
        return
    hunt = await db(hunt_for_guild)(message.guild.id if message.guild else None)
    if hunt is None:
        await message.channel.send("No hunt is set up for this Discord server.")
        return
    tags = [t.replace("_", " ") for t in tokens[2:]]
    puzzles = await db(lambda: list(tagged_puzzles(hunt, tags)))()
    await send_puzzles(message, puzzles, f"Puzzles tagged with {tags}")


async def send_tags(message):
    tags = await db(lambda: list(PuzzleTag.objects.all()))()
    embed = discord.Embed(description="`!puzzles tagged <tag> ...` (use `_` for space)")
    embed.add_field(name="Puzzle Tags", value=f"{tags}", inline=True)
    await message.channel.send(embed=embed)


def puzzle_lines(puzzles):
    """(title, links) per puzzle, most urgent first, then alphabetical."""
    lines = []
    for p in puzzles:
        line_title = ""
        if p.is_solved():
            line_title += f"[{p.answer}] "
        elif p.priority >= Puzzle.Priority.HIGH:
            line_title += f"[{Puzzle.Priority(p.priority).label.upper()}] "
        line_title += p.name
        lines.append((-p.priority, line_title, puzzle_links(p) or "*no data*"))
    return [(t, line) for _, t, line in sorted(lines)]


async def send_puzzles(message, puzzles, title):
    lines_with_titles = await db(puzzle_lines)(puzzles)

    # Discord embeds have a limit of:
    #   * 6000 total characters per embed
    #   * 25 fields per embed
    #   * 1024 characters per field.value
    # See the full limits: https://discord.com/developers/docs/resources/channel#embed-limits
    embed = discord.Embed(title=title)
    field_count = 0
    for line_title, line in lines_with_titles:
        line_length = len(line_title) + len(line)
        if (line_length + len(embed)) >= 6000 or field_count >= 25:
            await message.channel.send(embed=embed)
            embed = discord.Embed(title=title)
            field_count = 0
        embed.add_field(name=line_title, value=line, inline=True)
        field_count += 1
    await message.channel.send(embed=embed)


async def send_help(message):
    embed = discord.Embed(title="Cardi-P", description="Ahoy mateys, puzzle bot here!")
    commands = [f"!puzzles {c}" for c in [*QUERIES, "tagged"]]
    embed.add_field(name="Commands", value=", ".join(f"`{c}`" for c in commands))
    await message.channel.send(embed=embed)


async def handle_command(message):
    tokens = message.content.split()
    command = tokens[1].lstrip("!") if len(tokens) > 1 else None
    if command in QUERIES:
        await send_query(message, command)
    elif command == "tagged":
        await send_puzzles_tagged(message)
    else:
        await send_help(message)


# Chat mirroring: discord.py objects -> Discord's JSON shape for chat.mirror.


def user_to_dict(user):
    return {
        "id": str(user.id),
        "username": user.name,
        "global_name": getattr(user, "global_name", None),
        "avatar": user.avatar.key if user.avatar else None,
        "bot": user.bot,
        "member": {"nick": getattr(user, "nick", None)},
    }


def message_to_dict(message):
    author = user_to_dict(message.author)
    return {
        "id": str(message.id),
        "channel_id": str(message.channel.id),
        "type": message.type.value,
        "content": message.content,
        "webhook_id": str(message.webhook_id) if message.webhook_id else None,
        "pinned": message.pinned,
        "timestamp": message.created_at.isoformat(),
        "edited_timestamp": (
            message.edited_at.isoformat() if message.edited_at else None
        ),
        "author": author,
        "member": author.pop("member"),
        "attachments": [a.to_dict() for a in message.attachments],
        "embeds": [e.to_dict() for e in message.embeds],
        "mentions": [user_to_dict(u) for u in message.mentions],
    }


def record_any_message(data):
    """A post in a puzzle channel or a team announcements channel."""
    mirror.record_discord_message(data)
    announcements.record_post(data)


def record_any_edit(data):
    mirror.record_discord_edit(data)
    announcements.record_edit(data)


def record_any_delete(message_id):
    mirror.record_discord_delete(message_id)
    announcements.record_delete(message_id)


record_message = db(record_any_message)
record_edit = db(record_any_edit)
record_delete = db(record_any_delete)
sync_pins = db(mirror.sync_pins)
publish_voice = db(voice_presence.publish)


def guild_voice_occupancy(guild):
    return {
        str(channel.id): [m.display_name for m in channel.members]
        for channel in guild.voice_channels
        if channel.members
    }


async def publish_all_voice(notify=True):
    for guild in client.guilds:
        try:
            await publish_voice(guild.id, guild_voice_occupancy(guild), notify)
        except Exception:
            logger.exception("Couldn't publish voice occupancy for %s", guild.id)


async def voice_keepalive():
    while True:
        await asyncio.sleep(VOICE_KEEPALIVE_SECONDS)
        await publish_all_voice()


@client.event
async def on_ready():
    print(f'Logged in as "{client.user}" in {len(client.guilds)} server(s)')
    await publish_all_voice()
    if not getattr(client, "_voice_keepalive", None):
        client._voice_keepalive = asyncio.ensure_future(voice_keepalive())


@client.event
async def on_message(message):
    # Our own replies are mirrored too (they're part of the channel), but only
    # people can run commands.
    if message.content.startswith("!puzzles") and not message.author.bot:
        await handle_command(message)
    if message.guild is None:
        return
    try:
        await record_message(message_to_dict(message))
    except Exception:
        logger.exception("Couldn't mirror message %s", message.id)


@client.event
async def on_raw_message_edit(payload):
    try:
        await record_edit({**payload.data, "id": str(payload.message_id)})
    except Exception:
        logger.exception("Couldn't mirror edit of %s", payload.message_id)


@client.event
async def on_raw_message_delete(payload):
    try:
        await record_delete(payload.message_id)
    except Exception:
        logger.exception("Couldn't mirror delete of %s", payload.message_id)


@client.event
async def on_raw_bulk_message_delete(payload):
    for message_id in payload.message_ids:
        try:
            await record_delete(message_id)
        except Exception:
            logger.exception("Couldn't mirror delete of %s", message_id)


@client.event
async def on_guild_channel_pins_update(channel, last_pin):
    try:
        result = channel.pins()
        # discord.py 2.6+ returns an async iterator; older versions a list.
        if hasattr(result, "__aiter__"):
            pins = [m async for m in result]
        else:
            pins = await result
        await sync_pins(str(channel.id), [message_to_dict(m) for m in pins])
    except Exception:
        logger.exception("Couldn't sync pins in %s", channel.id)


@client.event
async def on_voice_state_update(member, before, after):
    if before.channel == after.channel:
        return  # mute/deafen etc.
    try:
        await publish_voice(member.guild.id, guild_voice_occupancy(member.guild))
    except Exception:
        logger.exception("Couldn't publish voice occupancy")


class Command(BaseCommand):
    help = "Starts a Discord chat bot for interacting with Cardboard."

    def handle(self, *args, **options):
        self.stdout.write("Starting Discord bot")
        client.run(settings.DISCORD_API_TOKEN)
