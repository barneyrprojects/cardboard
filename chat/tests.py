from unittest.mock import patch

from django.test import TestCase, TransactionTestCase, override_settings

import chat.tasks
from chat.management.commands import rundiscordbot
from hunts.models import Hunt
from puzzles.models import Puzzle

from .fake_service import FakeChatService
from .models import ChatRoom, VoiceRoom
from .service import ChatService


@override_settings(
    CHAT_DEFAULT_SERVICE="DEFAULT",
    CHAT_SERVICES={
        "DEFAULT": ChatService,
        "FAKE": FakeChatService,
    },
)
class TestChatRoom(TestCase):
    """Per-puzzle voice channels turned on: the pre-voice-rooms behaviour."""

    def setUp(self):
        hunt = Hunt.objects.create(name="fake hunt", url="google.com")
        hunt.settings.create_voice_channel_per_puzzle = True
        hunt.settings.save()
        self.meta = Puzzle.objects.create(
            name="meta",
            hunt=hunt,
            url="meta.com",
            sheet="sheet.com",
            is_meta=True,
        )

        self.feeder = Puzzle.objects.create(
            name="puzzle",
            hunt=hunt,
            url="url.com",
            sheet="sheet2.com",
            is_meta=False,
        )

        self.room = ChatRoom.objects.create(name="Test Room 🧩", service="FAKE")
        self.room.puzzle = self.feeder
        self.meta_room = ChatRoom.objects.create(name="Meta Room", service="FAKE")
        self.meta_room.puzzle = self.meta
        self.fake_service = FakeChatService.get_instance()

    def test_chat_room_str_uses_name(self):
        self.assertEqual(str(self.room), self.room.name)

    def test_chat_room_default_service(self):
        self.room = ChatRoom.objects.create(name="Default Test Room 🧩")
        self.assertEqual(self.room.service, "DEFAULT")

    def test_chat_room_service(self):
        self.assertEqual(self.room.service, "FAKE")

    def test_chat_room_create_channels_based_on_name(self):
        self.room.create_channels()
        self.assertIn(self.room.text_channel_id, self.fake_service.text_channels)
        self.assertIn(self.room.audio_channel_id, self.fake_service.audio_channels)

    def test_chat_room_delete_channels(self):
        self.room.create_channels()
        self.room.delete_channels()
        self.assertNotIn(self.room.text_channel_id, self.fake_service.text_channels)
        self.assertNotIn(self.room.audio_channel_id, self.fake_service.audio_channels)

    def test_chat_room_object_delete_calls_delete_channels(self):
        self.room.create_channels()
        self.room.delete()
        self.assertNotIn(self.room.text_channel_id, self.fake_service.text_channels)
        self.assertNotIn(self.room.audio_channel_id, self.fake_service.audio_channels)

    def test_chat_room_archive_and_unarchive(self):
        self.room.create_channels()
        self.room.archive_channels()
        self.assertIn(self.room.text_channel_id, self.fake_service.archived_channels)
        self.assertIn(self.room.audio_channel_id, self.fake_service.archived_channels)
        self.room.unarchive_channels()
        self.assertNotIn(self.room.text_channel_id, self.fake_service.archived_channels)
        self.assertNotIn(
            self.room.audio_channel_id, self.fake_service.archived_channels
        )

    def test_metas_category(self):
        meta_category = self.meta_room.puzzle.hunt.settings.discord_metas_category
        self.meta_room.create_channels()
        self.meta_room.update_category()
        self.assertIn(
            self.meta_room.text_channel_id,
            self.fake_service.category_to_channel[meta_category],
        )
        self.assertIn(
            self.meta_room.audio_channel_id,
            self.fake_service.category_to_channel[meta_category],
        )

        self.meta_room.puzzle.is_meta = False
        self.meta_room.puzzle.save()
        self.meta_room.update_category()
        self.assertNotIn(
            self.meta_room.text_channel_id,
            self.fake_service.category_to_channel[meta_category],
        )
        self.assertNotIn(
            self.meta_room.audio_channel_id,
            self.fake_service.category_to_channel[meta_category],
        )

    def test_unassigned_feeder_category(self):
        text_category = (
            self.meta_room.puzzle.hunt.settings.discord_unassigned_text_category
        )
        voice_category = (
            self.meta_room.puzzle.hunt.settings.discord_unassigned_voice_category
        )
        self.room.create_channels()
        self.room.update_category()
        self.assertIn(
            self.room.text_channel_id,
            self.fake_service.category_to_channel[text_category],
        )
        self.assertIn(
            self.room.audio_channel_id,
            self.fake_service.category_to_channel[voice_category],
        )

    def test_meta_feeder_category(self):
        self.room.create_channels()
        self.room.update_category()

        # should be archived after answering
        self.feeder.set_answer("ANSWER")
        archive_category = self.meta_room.puzzle.hunt.settings.discord_archive_category
        self.room.update_category()
        self.assertIn(
            self.room.text_channel_id,
            self.fake_service.category_to_channel[archive_category],
        )
        self.assertIn(
            self.room.audio_channel_id,
            self.fake_service.category_to_channel[archive_category],
        )

        # assigning meta should not unarchive it
        self.feeder.metas.add(self.meta)
        self.room.update_category()
        self.assertIn(
            self.room.text_channel_id,
            self.fake_service.category_to_channel[archive_category],
        )
        self.assertIn(
            self.room.audio_channel_id,
            self.fake_service.category_to_channel[archive_category],
        )

        # should be in metas category after deleting the answer
        self.feeder.clear_answer("ANSWER")
        self.room.update_category()
        self.assertIn(
            self.room.text_channel_id,
            self.fake_service.category_to_channel[self.meta.name],
        )
        self.assertIn(
            self.room.audio_channel_id,
            self.fake_service.category_to_channel[self.meta.name],
        )

    def test_send_message_and_announce(self):
        self.room.create_channels()
        msg = self.room.name
        self.room.send_message(msg)
        self.assertIn(msg, self.fake_service.messages)


def _fresh_fake_service():
    service = FakeChatService.get_instance()
    service.__init__(None)  # the instance is a shared singleton: reset its state
    return service


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
)
class TestTextOnlyChannels(TestCase):
    """The default: puzzles get a text channel and no voice channel."""

    def setUp(self):
        self.hunt = Hunt.objects.create(name="fake hunt", url="google.com")
        self.fake_service = _fresh_fake_service()

    def _make_puzzle(self, name="puzzle"):
        room = ChatRoom.objects.create(name=name, service="FAKE")
        return Puzzle.objects.create(
            name=name, hunt=self.hunt, url=f"{name}.com", chat_room=room
        )

    def test_flag_defaults_off(self):
        self.assertFalse(self.hunt.settings.create_voice_channel_per_puzzle)

    def test_creating_puzzle_channels_makes_text_channel_only(self):
        puzzle = self._make_puzzle()
        chat.tasks.create_channels_for_puzzle(puzzle.id)

        puzzle.chat_room.refresh_from_db()
        self.assertIn(puzzle.chat_room.text_channel_id, self.fake_service.text_channels)
        self.assertIsNone(puzzle.chat_room.audio_channel_id)
        self.assertEqual(self.fake_service.audio_channels, set())

    def test_flag_on_restores_voice_channel_per_puzzle(self):
        self.hunt.settings.create_voice_channel_per_puzzle = True
        self.hunt.settings.save()
        puzzle = self._make_puzzle()
        chat.tasks.create_channels_for_puzzle(puzzle.id)

        puzzle.chat_room.refresh_from_db()
        self.assertIn(puzzle.chat_room.text_channel_id, self.fake_service.text_channels)
        self.assertIn(
            puzzle.chat_room.audio_channel_id, self.fake_service.audio_channels
        )

    def test_text_only_room_lifecycle_skips_audio(self):
        puzzle = self._make_puzzle()
        room = puzzle.chat_room
        room.create_channels()
        room.archive_channels()
        room.update_category()
        room.unarchive_channels()
        room.handle_puzzle_rename("renamed")
        self.assertEqual(
            self.fake_service.renamed_channels, {room.text_channel_id: "renamed"}
        )
        room.delete_channels()
        self.assertEqual(self.fake_service.text_channels, set())


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
)
class TestVoiceRooms(TestCase):
    def setUp(self):
        self.hunt = Hunt.objects.create(name="fake hunt", url="google.com")
        self.hunt.settings.discord_guild_id = "guild"
        self.hunt.settings.save()
        self.fake_service = _fresh_fake_service()
        self.fake_service.voice_channels_by_category["voice rooms"] = [
            {"id": "v2", "name": "Room B", "position": 2},
            {"id": "v1", "name": "Room A", "position": 1},
        ]

    def test_sync_creates_rooms_with_invites(self):
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        rooms = list(VoiceRoom.objects.filter(hunt=self.hunt))
        self.assertEqual([r.name for r in rooms], ["Room A", "Room B"])
        self.assertEqual(rooms[0].invite_url, "https://discord.gg/fake-v1")

    def test_sync_updates_and_removes_rooms(self):
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        room_b = VoiceRoom.objects.get(channel_id="v2")
        puzzle = Puzzle.objects.create(
            name="p", hunt=self.hunt, url="p.com", voice_room=room_b
        )

        self.fake_service.voice_channels_by_category["voice rooms"] = [
            {"id": "v1", "name": "Room A renamed", "position": 1},
        ]
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")

        self.assertEqual(
            list(VoiceRoom.objects.values_list("name", flat=True)), ["Room A renamed"]
        )
        puzzle.refresh_from_db()
        self.assertIsNone(puzzle.voice_room)

    def test_sync_without_guild_does_nothing(self):
        self.hunt.settings.discord_guild_id = ""
        self.hunt.settings.save()
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        self.assertFalse(VoiceRoom.objects.exists())

    def test_voice_room_change_posts_message_and_sets_topic(self):
        room = VoiceRoom.objects.create(
            hunt=self.hunt, name="Room A", channel_id="v1", invite_url="https://x.y/z"
        )
        chat_room = ChatRoom.objects.create(
            name="p", service="FAKE", text_channel_id="p-text"
        )
        puzzle = Puzzle.objects.create(
            name="p", hunt=self.hunt, url="p.com", chat_room=chat_room, voice_room=room
        )

        chat.tasks.handle_voice_room_change(puzzle.id)
        self.assertIn(
            "🔊 Now in **Room A** – https://x.y/z", self.fake_service.messages
        )
        self.assertEqual(
            self.fake_service.topics["p-text"], "🔊 Room A – https://x.y/z"
        )

        puzzle.voice_room = None
        puzzle.save()
        chat.tasks.handle_voice_room_change(puzzle.id)
        self.assertEqual(self.fake_service.topics["p-text"], "")


class TestChatService(TestCase):
    def test_base_chat_service_constructor_raises_error(self):
        with self.assertRaises(NotImplementedError):
            ChatService.get_instance()

    def test_base_chat_service_methods_raise_not_implemented_error(self):
        class PartiallyImplementedChatService(ChatService):
            def __init__(self, django_settings):
                pass

        service = PartiallyImplementedChatService.get_instance()
        for f in dir(ChatService):
            # Filter for public interface methods.
            if f.startswith("_") or f == "get_instance":
                continue
            with self.assertRaises(NotImplementedError):
                func = service.__getattribute__(f)
                if f == "send_message" or f == "announce":
                    func("channel-name-or-id", "msg")
                elif f == "handle_tag_added" or f == "handle_tag_removed":
                    func("channel-id", "puzzle", "tag")
                elif f in ["handle_puzzle_rename", "set_channel_topic"]:
                    func("channel", "name")
                elif f == "categorize_channel":
                    func("guild-id", "channel-name-or-id", "category-name")
                elif f in [
                    "get_text_channel_participants",
                    "delete_channel",
                    "delete_audio_channel",
                    "delete_text_channel",
                    "list_category_names",
                    "create_webhook",
                    "get_channel_messages",
                    "get_pinned_messages",
                ]:
                    func("channel-id")
                elif f == "execute_webhook":
                    func("webhook-id", "token", "content", "name")
                else:
                    func("guild-id", "channel-name-or-id")


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
)
class TestPriorityAnnouncements(TestCase):
    def setUp(self):
        self.hunt = Hunt.objects.create(name="fake hunt", url="google.com")
        self.fake_service = _fresh_fake_service()
        chat_room = ChatRoom.objects.create(
            name="p", service="FAKE", text_channel_id="p-text"
        )
        self.puzzle = Puzzle.objects.create(
            name="p", hunt=self.hunt, url="p.com", chat_room=chat_room
        )

    def test_priority_change_posts_in_puzzle_channel(self):
        chat.tasks.handle_priority_change(
            self.puzzle.id, Puzzle.Priority.MEDIUM, Puzzle.Priority.URGENT
        )
        self.assertIn(
            "Priority changed from Medium to **Urgent**.", self.fake_service.messages
        )

    def test_priority_tags_no_longer_announce(self):
        self.puzzle.chat_room.handle_tag_added(self.puzzle, "High priority")
        self.assertEqual(self.fake_service.messages, set())


class TestBotQueries(TestCase):
    def setUp(self):
        self.hunt = Hunt.objects.create(name="bot hunt", url="b.com")

        def make(name, status, priority=Puzzle.Priority.MEDIUM):
            return Puzzle.objects.create(
                name=name,
                hunt=self.hunt,
                url=f"{name}.com",
                status=status,
                priority=priority,
            )

        self.new = make("new", Puzzle.NEW, Puzzle.Priority.HIGH)
        self.solving = make("solving", Puzzle.SOLVING, Puzzle.Priority.URGENT)
        self.stuck = make("stuck", Puzzle.STUCK, Puzzle.Priority.HIGH)
        self.solved = make("solved", Puzzle.SOLVED, Puzzle.Priority.URGENT)
        self.low = make("low", Puzzle.SOLVING, Puzzle.Priority.LOW)

    def test_unsolved_includes_new(self):
        names = {p.name for p in rundiscordbot.unsolved_puzzles(self.hunt)}
        self.assertEqual(names, {"new", "solving", "low"})

    def test_new(self):
        self.assertEqual(
            [p.name for p in rundiscordbot.new_puzzles(self.hunt)], ["new"]
        )

    def test_priority_is_unsolved_high_or_urgent_most_urgent_first(self):
        self.assertEqual(
            [p.name for p in rundiscordbot.priority_puzzles(self.hunt)],
            ["solving", "new", "stuck"],
        )


LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
    CACHES=LOCMEM_CACHE,
)
class TestVoiceRoomSyncStatus(TestCase):
    def setUp(self):
        from chat import voice_sync_status

        self.status = voice_sync_status
        self.hunt = Hunt.objects.create(name="status hunt", url="s.com")
        self.hunt.settings.discord_guild_id = "guild"
        self.hunt.settings.discord_voice_rooms_category = "Voice Rooms"
        self.hunt.settings.save()
        self.fake_service = _fresh_fake_service()

    def test_success_is_reported(self):
        self.fake_service.voice_channels_by_category["voice rooms"] = [
            {"id": "v1", "name": "Room A", "position": 1},
        ]
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        status = self.status.get_status(self.hunt.id)
        self.assertEqual(status["state"], self.status.OK)
        self.assertIn("Found 1 voice channel", status["message"])

    def test_no_matching_category_keeps_rooms_and_lists_categories(self):
        VoiceRoom.objects.create(
            hunt=self.hunt, service="FAKE", name="Kept", channel_id="old"
        )
        self.fake_service.voice_channels_by_category["general voice"] = [
            {"id": "v9", "name": "Somewhere", "position": 0},
        ]
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        self.assertEqual(
            list(VoiceRoom.objects.values_list("name", flat=True)), ["Kept"]
        )
        status = self.status.get_status(self.hunt.id)
        self.assertEqual(status["state"], self.status.ERROR)
        self.assertIn('"Voice Rooms"', status["message"])
        self.assertIn('"general voice"', status["message"])

    def test_unreachable_discord_is_reported(self):
        with patch.object(FakeChatService, "list_voice_channels", return_value=None):
            chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        status = self.status.get_status(self.hunt.id)
        self.assertEqual(status["state"], self.status.ERROR)
        self.assertIn("bot has been added", status["message"])

    def test_missing_guild_is_reported(self):
        self.hunt.settings.discord_guild_id = ""
        self.hunt.settings.save()
        chat.tasks.sync_voice_rooms(self.hunt.id, "FAKE")
        self.assertEqual(
            self.status.get_status(self.hunt.id)["state"], self.status.ERROR
        )


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
    CACHES=LOCMEM_CACHE,
)
class TestConcurrentVoiceRoomSync(TransactionTestCase):
    """Several queued "Sync" clicks run at once in Celery's worker pool."""

    def test_parallel_syncs_do_not_collide(self):
        import threading

        from django.db import connection

        hunt = Hunt.objects.create(name="race hunt", url="r.com")
        hunt.settings.discord_guild_id = "guild"
        hunt.settings.save()
        fake = _fresh_fake_service()
        fake.voice_channels_by_category["voice rooms"] = [
            {"id": "v1", "name": "Room A", "position": 1},
            {"id": "v2", "name": "Room B", "position": 2},
        ]

        # Both syncs fetch the channel list, then wait for each other, so
        # they reach the database writes together.
        barrier = threading.Barrier(2, timeout=10)
        real_list = FakeChatService.list_voice_channels

        def list_then_wait(service, guild_id, category):
            result = real_list(service, guild_id, category)
            barrier.wait()
            return result

        errors = []

        def run_sync():
            try:
                chat.tasks.sync_voice_rooms(hunt.id, "FAKE")
            except Exception as e:  # pragma: no cover - reported below
                errors.append(e)
            finally:
                connection.close()

        with patch.object(FakeChatService, "list_voice_channels", list_then_wait):
            threads = [threading.Thread(target=run_sync) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=20)

        self.assertEqual(errors, [])
        self.assertEqual(
            sorted(VoiceRoom.objects.filter(hunt=hunt).values_list("name", flat=True)),
            ["Room A", "Room B"],
        )
