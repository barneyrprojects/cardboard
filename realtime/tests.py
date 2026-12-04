import asyncio
import time
import uuid

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase, override_settings
from guardian.shortcuts import assign_perm

from accounts.models import Puzzler
from chat import announcements, mirror, voice_presence
from chat.fake_service import FakeChatService
from chat.models import ChatRoom
from hunts.models import Hunt
from puzzles.models import Puzzle

from . import presence
from .routing import websocket_urlpatterns

# Real Redis (as in development and CI) under a throwaway key prefix, and an
# in-memory channel layer. Broadcasts aren't throttled so tests see every one.
TEST_PREFIX = f"test-presence:{uuid.uuid4().hex[:8]}:"


@override_settings(
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
    PRESENCE_KEY_PREFIX=TEST_PREFIX,
    PRESENCE_BROADCAST_INTERVAL_MS=0,
)
class PresenceTestBase(TransactionTestCase):
    def setUp(self):
        self.hunt = Hunt.objects.create(name="live hunt", url="live.test")
        self.other_hunt = Hunt.objects.create(name="other live", url="o.test")
        self.puzzle = Puzzle.objects.create(
            name="Watched", hunt=self.hunt, url="https://live.test/p"
        )
        self.alice = self.make_user("alice", "Alice", "Adams")
        self.bob = self.make_user("bob", "Bob", "Brown")
        self.eve = Puzzler.objects.create_user(username="eve", password="x")
        assign_perm("hunt_access", self.eve, self.other_hunt)

    def tearDown(self):
        async_to_sync(self._clear_redis)()

    async def _clear_redis(self):
        r = presence.redis_client()
        keys = [k async for k in r.scan_iter(match=f"{TEST_PREFIX}*")]
        if keys:
            await r.delete(*keys)
        await r.aclose()
        presence._clients.clear()

    def make_user(self, username, first, last):
        user = Puzzler.objects.create_user(
            username=username, password="x", first_name=first, last_name=last
        )
        assign_perm("hunt_access", user, self.hunt)
        return user

    def communicator(self, path, user):
        comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), path)
        comm.scope["user"] = user
        return comm

    def puzzle_socket(self, user):
        return self.communicator(f"/ws/puzzles/{self.puzzle.pk}/", user)

    def hunt_socket(self, user):
        return self.communicator(f"/ws/hunts/{self.hunt.pk}/", user)

    async def next_of_type(self, comm, msg_type):
        """The next message of a type, skipping others (e.g. other broadcasts)."""
        while True:
            message = await comm.receive_json_from(timeout=3)
            if message["type"] == msg_type:
                return message

    async def viewers_until(self, comm, names, active=None):
        """
        Read "viewers" messages until one lists exactly `names` (and, if given,
        the activity flags). Joins broadcast just after accept, so a socket may
        first see an update from before the state the test is waiting for.
        """
        while True:
            message = await self.next_of_type(comm, "viewers")
            viewers = message["viewers"]
            if sorted(v["name"] for v in viewers) != sorted(names):
                continue
            if active is not None and [v["active"] for v in viewers] != active:
                continue
            return message

    async def drain(self, comm):
        while not await comm.receive_nothing(timeout=0.2):
            await comm.receive_output()


class PuzzleSocketAccessTests(PresenceTestBase):
    def test_unauthenticated_rejected(self):
        async def run():
            comm = self.puzzle_socket(AnonymousUser())
            connected, code = await comm.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4401)

        async_to_sync(run)()

    def test_no_hunt_access_rejected(self):
        async def run():
            comm = self.puzzle_socket(self.eve)
            connected, code = await comm.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4403)

        async_to_sync(run)()

    def test_missing_puzzle_rejected(self):
        async def run():
            comm = self.communicator("/ws/puzzles/999999/", self.alice)
            connected, code = await comm.connect()
            self.assertFalse(connected)
            self.assertEqual(code, 4404)

        async_to_sync(run)()

    def test_hunt_socket_requires_access(self):
        async def run():
            comm = self.hunt_socket(AnonymousUser())
            self.assertEqual(await comm.connect(), (False, 4401))
            comm = self.hunt_socket(self.eve)
            self.assertEqual(await comm.connect(), (False, 4403))

        async_to_sync(run)()

    def test_full_stack_rejects_anonymous(self):
        # Through asgi.application: origin check, session auth, routing.
        from cardboard.asgi import application

        async def run():
            comm = WebsocketCommunicator(
                application,
                f"/ws/puzzles/{self.puzzle.pk}/",
                headers=[(b"origin", b"http://localhost"), (b"host", b"localhost")],
            )
            connected, _ = await comm.connect()
            self.assertFalse(connected)

        async_to_sync(run)()


class PresenceRedisClientTests(PresenceTestBase):
    def test_named_capped_blocking_pool(self):
        from django.conf import settings
        from redis.asyncio import BlockingConnectionPool

        async def run():
            r = presence.redis_client()
            pool = r.connection_pool
            self.assertIsInstance(pool, BlockingConnectionPool)
            self.assertEqual(pool.max_connections, 1)
            self.assertEqual(
                await r.client_getname(),
                f"{settings.REDIS_CLIENT_NAME_PREFIX}:presence",
            )
            await r.aclose()
            presence._clients.clear()

        async_to_sync(run)()


class PresenceCountTests(PresenceTestBase):
    def test_open_second_user_then_disconnect(self):
        async def run():
            dashboard = self.hunt_socket(self.bob)
            self.assertTrue((await dashboard.connect())[0])
            snapshot = await self.next_of_type(dashboard, "viewers_snapshot")
            self.assertEqual(snapshot["puzzles"], {})

            # Alice opens the puzzle: 1 viewer, on her page and the dashboard.
            alice = self.puzzle_socket(self.alice)
            self.assertTrue((await alice.connect())[0])
            await self.viewers_until(alice, ["Alice Adams"])
            update = await self.viewers_until(dashboard, ["Alice Adams"])
            self.assertEqual(update["puzzle_id"], self.puzzle.pk)

            # Bob opens it too: 2, and Alice's page hears about it.
            bob = self.puzzle_socket(self.bob)
            self.assertTrue((await bob.connect())[0])
            both = ["Alice Adams", "Bob Brown"]
            await self.viewers_until(dashboard, both)
            await self.viewers_until(alice, both)

            # Bob leaves: back to 1.
            await bob.disconnect()
            await self.viewers_until(dashboard, ["Alice Adams"])
            await self.viewers_until(alice, ["Alice Adams"])

            # Alice leaves: 0, and the hunt snapshot is empty again.
            await alice.disconnect()
            await self.viewers_until(dashboard, [])
            self.assertEqual(await presence.hunt_viewers(self.hunt.pk), {})
            await dashboard.disconnect()

        async_to_sync(run)()

    def test_two_tabs_count_once(self):
        async def run():
            tab1 = self.puzzle_socket(self.alice)
            tab2 = self.puzzle_socket(self.alice)
            await tab1.connect()
            await tab2.connect()
            await self.drain(tab2)  # both joins recorded
            r = presence.redis_client()
            self.assertEqual(await r.zcard(presence.puzzle_key(self.puzzle.pk)), 2)
            self.assertEqual(
                [v["name"] for v in await presence.viewers(self.puzzle.pk)],
                ["Alice Adams"],
            )
            # Closing one tab keeps her listed.
            await tab1.disconnect()
            self.assertEqual(len(await presence.viewers(self.puzzle.pk)), 1)
            await tab2.disconnect()
            self.assertEqual(await presence.viewers(self.puzzle.pk), [])

        async_to_sync(run)()

    def test_idle_heartbeat(self):
        async def run():
            alice = self.puzzle_socket(self.alice)
            await alice.connect()
            await self.drain(alice)
            await alice.send_json_to({"type": "heartbeat", "state": "idle"})
            await self.viewers_until(alice, ["Alice Adams"], active=[False])
            await alice.send_json_to({"type": "heartbeat", "state": "active"})
            await self.viewers_until(alice, ["Alice Adams"], active=[True])
            await alice.disconnect()

        async_to_sync(run)()

    def test_unchanged_heartbeat_does_not_broadcast(self):
        async def run():
            alice = self.puzzle_socket(self.alice)
            await alice.connect()
            await self.drain(alice)
            await alice.send_json_to({"type": "heartbeat", "state": "active"})
            self.assertTrue(await alice.receive_nothing(timeout=0.3))
            await alice.disconnect()

        async_to_sync(run)()

    def test_timed_out_viewer_is_dropped(self):
        async def run():
            alice = self.puzzle_socket(self.alice)
            await alice.connect()
            bob = self.puzzle_socket(self.bob)
            await bob.connect()
            await self.viewers_until(bob, ["Alice Adams", "Bob Brown"])
            await self.drain(bob)
            dashboard = self.hunt_socket(self.bob)
            await dashboard.connect()
            snapshot = await self.next_of_type(dashboard, "viewers_snapshot")
            self.assertEqual(len(snapshot["puzzles"][str(self.puzzle.pk)]), 2)

            # Bob's tab goes silent (no heartbeat, no close): age his entry
            # past the TTL, as if 60s had passed.
            r = presence.redis_client()
            key = presence.puzzle_key(self.puzzle.pk)
            for member in await r.zrange(key, 0, -1):
                if member.startswith(f"{self.bob.pk}:"):
                    await r.zadd(key, {member: time.time() - 3600})

            await presence.sweep_hunt(self.hunt.pk)
            update = await self.next_of_type(dashboard, "viewers")
            self.assertEqual([v["name"] for v in update["viewers"]], ["Alice Adams"])
            # Bob's silent tab hears it too (it's still connected).
            await self.viewers_until(bob, ["Alice Adams"])
            for comm in (alice, bob, dashboard):
                await comm.disconnect()

        async_to_sync(run)()


@override_settings(PRESENCE_BROADCAST_INTERVAL_MS=300)
class PresenceThrottleTests(PresenceTestBase):
    def test_bursts_are_coalesced(self):
        async def run():
            dashboard = self.hunt_socket(self.bob)
            await dashboard.connect()
            await self.next_of_type(dashboard, "viewers_snapshot")

            alice = self.puzzle_socket(self.alice)
            bob = self.puzzle_socket(self.bob)
            await alice.connect()  # first change: sent at once
            first = await self.next_of_type(dashboard, "viewers")
            self.assertEqual(len(first["viewers"]), 1)
            await bob.connect()  # inside the interval: held back...
            self.assertTrue(await dashboard.receive_nothing(timeout=0.1))
            # ...and delivered once the interval is up, as one update.
            second = await self.next_of_type(dashboard, "viewers")
            self.assertEqual(len(second["viewers"]), 2)
            self.assertTrue(await dashboard.receive_nothing(timeout=0.4))
            for comm in (alice, bob, dashboard):
                await comm.disconnect()
            await asyncio.sleep(0.4)  # let the last delayed flush finish

        async_to_sync(run)()


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
)
class ChatFanOutTests(PresenceTestBase):
    """Chat changes reach every open page of the puzzle, and only those."""

    def setUp(self):
        super().setUp()
        room = ChatRoom.objects.create(name="Watched", service="FAKE")
        room.text_channel_id = "c-1"
        room.save()
        self.puzzle.chat_room = room
        self.puzzle.save()
        self.other_puzzle = Puzzle.objects.create(
            name="Elsewhere", hunt=self.hunt, url="https://live.test/q"
        )

    def test_discord_message_reaches_open_pages(self):
        async def run():
            alice = self.puzzle_socket(self.alice)
            bob = self.puzzle_socket(self.bob)
            elsewhere = self.communicator(
                f"/ws/puzzles/{self.other_puzzle.pk}/", self.alice
            )
            for comm in (alice, bob, elsewhere):
                self.assertTrue((await comm.connect())[0])

            await database_sync_to_async(mirror.record_discord_message)(
                {
                    "id": "8000",
                    "channel_id": "c-1",
                    "content": "found it",
                    "timestamp": "2026-12-04T10:00:00+00:00",
                    "author": {"id": "5", "username": "robin"},
                }
            )
            for comm in (alice, bob):
                message = await self.next_of_type(comm, "chat")
                self.assertEqual(message["message"]["content"], "found it")
                self.assertEqual(message["message"]["author"]["name"], "robin")

            await database_sync_to_async(mirror.record_discord_delete)("8000")
            message = await self.next_of_type(alice, "chat")
            self.assertTrue(message["message"]["deleted"])

            # The other puzzle's page heard none of it.
            while not await elsewhere.receive_nothing(timeout=0.3):
                self.assertNotEqual(
                    (await elsewhere.receive_json_from())["type"], "chat"
                )
            for comm in (alice, bob, elsewhere):
                await comm.disconnect()

        async_to_sync(run)()

    def test_voice_occupancy_snapshot_and_updates(self):
        guild = f"g-{uuid.uuid4().hex[:8]}"  # cached in the real Redis
        self.hunt.settings.discord_guild_id = guild
        self.hunt.settings.save()

        async def run():
            await database_sync_to_async(voice_presence.publish)(
                guild, {"v-1": ["Robin"]}, notify=False
            )
            dashboard = self.hunt_socket(self.alice)
            self.assertTrue((await dashboard.connect())[0])
            snapshot = await self.next_of_type(dashboard, "voice_occupancy")
            self.assertEqual(snapshot["channels"], {"v-1": ["Robin"]})

            page = self.puzzle_socket(self.bob)
            self.assertTrue((await page.connect())[0])
            await self.next_of_type(page, "voice_occupancy")

            await database_sync_to_async(voice_presence.publish)(
                guild, {"v-1": ["Robin", "Sam"], "v-2": []}
            )
            for comm in (dashboard, page):
                update = await self.next_of_type(comm, "voice_occupancy")
                self.assertEqual(update["channels"], {"v-1": ["Robin", "Sam"]})
                await comm.disconnect()

        async_to_sync(run)()

    def test_announcement_reaches_dashboards_and_puzzle_pages(self):
        self.hunt.settings.discord_team_announcements_channel_id = "ann-1"
        self.hunt.settings.save()

        async def run():
            dashboard = self.hunt_socket(self.alice)
            page = self.puzzle_socket(self.bob)
            outsider = self.communicator(f"/ws/hunts/{self.other_hunt.pk}/", self.eve)
            for comm in (dashboard, page, outsider):
                self.assertTrue((await comm.connect())[0])

            await database_sync_to_async(announcements.record_post)(
                {
                    "id": "a-1",
                    "channel_id": "ann-1",
                    "content": "Lunch is here",
                    "timestamp": "2026-12-04T12:00:00+00:00",
                    "author": {"id": "5", "username": "captain"},
                }
            )
            for comm in (dashboard, page):
                message = await self.next_of_type(comm, "announcement")
                self.assertTrue(message["is_new"])
                self.assertEqual(message["announcement"]["content"], "Lunch is here")

            await database_sync_to_async(announcements.record_delete)("a-1")
            message = await self.next_of_type(dashboard, "announcement")
            self.assertFalse(message["is_new"])
            self.assertTrue(message["announcement"]["deleted"])

            # Another hunt's pages hear nothing.
            while not await outsider.receive_nothing(timeout=0.3):
                self.assertNotEqual(
                    (await outsider.receive_json_from())["type"], "announcement"
                )
            for comm in (dashboard, page, outsider):
                await comm.disconnect()

        async_to_sync(run)()
