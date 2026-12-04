import asyncio
import logging
import uuid

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from chat import voice_presence
from chat.announcements import announcements_group
from chat.mirror import chat_group
from hunts.models import Hunt
from puzzles.models import Puzzle

from . import presence

logger = logging.getLogger(__name__)

# Close codes (4000-4999 are ours to use).
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_NOT_FOUND = 4404

# How often an open dashboard sweeps its hunt for timed-out viewers.
SWEEP_INTERVAL_SECONDS = 20


def display_name(user):
    full = f"{user.first_name} {user.last_name}".strip()
    return full or user.username


@database_sync_to_async
def _puzzle_hunt_id_if_allowed(user, puzzle_id):
    """(hunt_id, close_code): close_code is None if the user may view it."""
    puzzle = Puzzle.objects.select_related("hunt").filter(pk=puzzle_id).first()
    if puzzle is None:
        return None, CLOSE_NOT_FOUND
    if not user.has_perm("hunt_access", puzzle.hunt):
        return None, CLOSE_FORBIDDEN
    return puzzle.hunt_id, None


@database_sync_to_async
def _hunt_allowed(user, hunt_id):
    hunt = Hunt.objects.filter(pk=hunt_id).first()
    if hunt is None:
        return CLOSE_NOT_FOUND
    if not user.has_perm("hunt_access", hunt):
        return CLOSE_FORBIDDEN
    return None


_voice_snapshot = database_sync_to_async(voice_presence.for_hunt)


class VoiceOccupancyMixin:
    """Sends who's in each Discord voice channel, as the bot reports it."""

    async def send_voice_snapshot(self):
        await self.send_json(
            {
                "type": "voice_occupancy",
                "channels": await _voice_snapshot(self.hunt_id),
            }
        )

    async def voice_occupancy(self, event):
        await self.send_json({"type": "voice_occupancy", "channels": event["channels"]})

    async def announcement_update(self, event):
        await self.send_json(
            {
                "type": "announcement",
                "announcement": event["announcement"],
                "is_new": event["is_new"],
            }
        )


class PuzzleConsumer(VoiceOccupancyMixin, AsyncJsonWebsocketConsumer):
    """
    /ws/puzzles/<id>/ — one per open puzzle page. Tracks this tab's presence
    (heartbeats carry active/idle) and relays viewer changes for the puzzle.
    Also joins the puzzle's chat group, used by the chat pane.
    """

    hunt_id = None
    conn_id = None

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return
        self.puzzle_id = int(self.scope["url_route"]["kwargs"]["puzzle_id"])
        hunt_id, close_code = await _puzzle_hunt_id_if_allowed(user, self.puzzle_id)
        if close_code:
            await self.close(code=close_code)
            return

        self.hunt_id = hunt_id
        self.user_id = user.pk
        self.name = display_name(user)
        self.conn_id = uuid.uuid4().hex[:12]
        self.groups_joined = [
            presence.puzzle_group(self.puzzle_id),
            chat_group(self.puzzle_id),
            voice_presence.voice_group(self.hunt_id),
            announcements_group(self.hunt_id),
        ]
        for group in self.groups_joined:
            await self.channel_layer.group_add(group, self.channel_name)
        await self.accept()

        await presence.touch(
            self.hunt_id, self.puzzle_id, self.user_id, self.name, self.conn_id
        )
        await self.send_json(
            {
                "type": "viewers",
                "puzzle_id": self.puzzle_id,
                "viewers": await presence.viewers(self.puzzle_id),
            }
        )
        await self.send_voice_snapshot()

    async def receive_json(self, content, **kwargs):
        if content.get("type") == "heartbeat" and self.conn_id:
            await presence.touch(
                self.hunt_id,
                self.puzzle_id,
                self.user_id,
                self.name,
                self.conn_id,
                active=content.get("state", "active") != "idle",
            )

    async def disconnect(self, code):
        if not self.conn_id:
            return
        for group in self.groups_joined:
            await self.channel_layer.group_discard(group, self.channel_name)
        try:
            await presence.leave(
                self.hunt_id, self.puzzle_id, self.user_id, self.conn_id
            )
        except Exception:
            # The entry will time out on its own; don't fail the disconnect.
            logger.exception("Failed to clear presence for %s", self.conn_id)

    async def viewers_update(self, event):
        await self.send_json(
            {
                "type": "viewers",
                "puzzle_id": event["puzzle_id"],
                "viewers": event["viewers"],
            }
        )

    async def chat_message(self, event):
        await self.send_json({"type": "chat", "message": event["message"]})


class HuntConsumer(VoiceOccupancyMixin, AsyncJsonWebsocketConsumer):
    """
    /ws/hunts/<id>/ — one per open dashboard. Sends a snapshot of viewers on
    every puzzle, then each change as it happens.
    """

    sweeper = None

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return
        self.hunt_id = int(self.scope["url_route"]["kwargs"]["hunt_id"])
        close_code = await _hunt_allowed(user, self.hunt_id)
        if close_code:
            await self.close(code=close_code)
            return

        self.groups_joined = [
            presence.hunt_group(self.hunt_id),
            voice_presence.voice_group(self.hunt_id),
            announcements_group(self.hunt_id),
        ]
        for group in self.groups_joined:
            await self.channel_layer.group_add(group, self.channel_name)
        await self.accept()
        snapshot = await presence.hunt_viewers(self.hunt_id)
        await self.send_json(
            {
                "type": "viewers_snapshot",
                "puzzles": {str(k): v for k, v in snapshot.items()},
            }
        )
        await self.send_voice_snapshot()
        self.sweeper = asyncio.ensure_future(self._sweep_forever())

    async def _sweep_forever(self):
        while True:
            await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
            try:
                await presence.sweep_hunt(self.hunt_id)
            except Exception:
                logger.exception("Presence sweep failed for hunt %s", self.hunt_id)

    async def receive_json(self, content, **kwargs):
        # Nothing to receive; clients only listen.
        pass

    async def disconnect(self, code):
        if self.sweeper:
            self.sweeper.cancel()
            for group in self.groups_joined:
                await self.channel_layer.group_discard(group, self.channel_name)

    async def viewers_update(self, event):
        await self.send_json(
            {
                "type": "viewers",
                "puzzle_id": event["puzzle_id"],
                "viewers": event["viewers"],
            }
        )
