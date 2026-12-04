"""Two-way chat: Discord payload handling, the webhook sender and the API."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import requests
from django.test import TestCase, override_settings
from django.utils import timezone
from guardian.shortcuts import assign_perm
from rest_framework.test import APIClient

import chat.tasks
from accounts.models import Puzzler
from api.serializers import PuzzleSerializer
from discord_lib.discord_chat_service import DiscordChatService
from hunts.models import Hunt
from puzzles.models import Puzzle

from . import mirror
from .fake_service import FakeChatService
from .models import ChatMessage, ChatRoom
from .service import ChatServiceError, RateLimited, WebhookGone

CHANNEL = "111"
WEBHOOK = "wh-111"
LOCMEM_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
IN_MEMORY_LAYER = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


def discord_payload(message_id="500", channel_id=CHANNEL, **overrides):
    """A MESSAGE_CREATE as Discord sends it (trimmed to what we read)."""
    payload = {
        "id": message_id,
        "channel_id": channel_id,
        "type": 0,
        "content": "try reading the first letters <@42>",
        "timestamp": "2026-12-04T10:00:00.000000+00:00",
        "edited_timestamp": None,
        "pinned": False,
        "author": {
            "id": "7",
            "username": "robin",
            "global_name": "Robin G",
            "avatar": "abc123",
            "bot": False,
        },
        "member": {"nick": "Robin (team)"},
        "attachments": [
            {
                "id": "1",
                "url": "https://cdn.discordapp.com/attachments/1/2/grid.png",
                "filename": "grid.png",
                "content_type": "image/png",
                "width": 640,
                "height": 480,
                "size": 1234,
            }
        ],
        "embeds": [],
        "mentions": [{"id": "42", "username": "sam", "global_name": "Sam"}],
    }
    payload.update(overrides)
    return payload


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
    CACHES=LOCMEM_CACHE,
    CHANNEL_LAYERS=IN_MEMORY_LAYER,
)
class ChatTestBase(TestCase):
    def setUp(self):
        self.service = FakeChatService.get_instance()
        self.service.reset_chat()
        self.hunt = Hunt.objects.create(name="chat hunt", url="chat.test")
        self.room = ChatRoom.objects.create(
            name="Grid", service="FAKE", text_channel_id=CHANNEL
        )
        self.room.set_webhook(WEBHOOK, "token-111")
        self.puzzle = Puzzle.objects.create(
            name="Grid",
            hunt=self.hunt,
            url="https://chat.test/grid",
            chat_room=self.room,
        )
        from django.core.cache import cache

        cache.clear()


class DiscordToCardboardTests(ChatTestBase):
    def test_message_in_puzzle_channel_is_stored(self):
        message = mirror.record_discord_message(discord_payload())

        self.assertEqual(message.puzzle, self.puzzle)
        self.assertEqual(message.source, ChatMessage.Source.DISCORD)
        self.assertEqual(message.discord_message_id, "500")
        self.assertEqual(message.author_name, "Robin (team)")
        self.assertEqual(
            message.author_avatar_url,
            "https://cdn.discordapp.com/avatars/7/abc123.png?size=64",
        )
        self.assertEqual(message.mentions, {"42": "Sam"})
        self.assertEqual(message.attachments[0]["filename"], "grid.png")
        self.assertEqual(message.created_at.isoformat(), "2026-12-04T10:00:00+00:00")

    def test_display_name_falls_back_to_global_then_username(self):
        payload = discord_payload(member={})
        self.assertEqual(mirror.record_discord_message(payload).author_name, "Robin G")
        payload = discord_payload(
            "501", member={}, author={"id": "8", "username": "plain"}
        )
        message = mirror.record_discord_message(payload)
        self.assertEqual(message.author_name, "plain")
        # No avatar: one of Discord's default ones.
        self.assertIn("/embed/avatars/", message.author_avatar_url)

    def test_other_channels_are_ignored(self):
        self.assertIsNone(
            mirror.record_discord_message(discord_payload(channel_id="999"))
        )
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_system_messages_are_ignored(self):
        # 6 = "X pinned a message"
        self.assertIsNone(mirror.record_discord_message(discord_payload(type=6)))

    def test_our_webhook_echo_is_ignored(self):
        payload = discord_payload(webhook_id=WEBHOOK)
        self.assertIsNone(mirror.record_discord_message(payload))
        self.assertEqual(ChatMessage.objects.count(), 0)

    def test_other_webhooks_and_bots_are_kept(self):
        payload = discord_payload(
            webhook_id="someone-else",
            author={"id": "9", "username": "Hookbot", "bot": True},
        )
        message = mirror.record_discord_message(payload)
        self.assertTrue(message.author_is_bot)

    def test_same_message_twice_is_stored_once(self):
        mirror.record_discord_message(discord_payload())
        mirror.record_discord_message(discord_payload())
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_edit_updates_content_and_edited_time(self):
        mirror.record_discord_message(discord_payload())
        message = mirror.record_discord_edit(
            {
                "id": "500",
                "channel_id": CHANNEL,
                "content": "never mind, it's a cipher",
                "edited_timestamp": "2026-12-04T10:05:00+00:00",
            }
        )
        message.refresh_from_db()
        self.assertEqual(message.content, "never mind, it's a cipher")
        self.assertEqual(message.edited_at.isoformat(), "2026-12-04T10:05:00+00:00")
        # Fields missing from a partial update are left alone.
        self.assertEqual(len(message.attachments), 1)

    def test_embed_only_update_keeps_content(self):
        mirror.record_discord_message(discord_payload())
        mirror.record_discord_edit(
            {
                "id": "500",
                "channel_id": CHANNEL,
                "embeds": [{"type": "link", "title": "Wikipedia", "url": "https://w"}],
            }
        )
        message = ChatMessage.objects.get()
        self.assertEqual(message.content, "try reading the first letters <@42>")
        self.assertIsNone(message.edited_at)
        self.assertEqual(message.embeds[0]["title"], "Wikipedia")

    def test_edit_of_unknown_message_is_ignored(self):
        self.assertIsNone(mirror.record_discord_edit({"id": "404", "content": "x"}))

    def test_delete_marks_deleted_and_hides_content(self):
        mirror.record_discord_message(discord_payload(pinned=True))
        mirror.record_discord_delete("500")
        message = ChatMessage.objects.get()
        self.assertIsNotNone(message.deleted_at)
        self.assertFalse(message.pinned)
        data = mirror.serialize(message)
        self.assertTrue(data["deleted"])
        self.assertEqual(data["content"], "")
        self.assertEqual(data["attachments"], [])

    def test_pins_sync_sets_and_clears(self):
        mirror.record_discord_message(discord_payload("1", pinned=True))
        mirror.record_discord_message(discord_payload("2"))
        mirror.sync_pins(CHANNEL, [discord_payload("2"), discord_payload("3")])
        pinned = set(
            ChatMessage.objects.filter(pinned=True).values_list(
                "discord_message_id", flat=True
            )
        )
        # 3 wasn't stored yet; pinning brings it in.
        self.assertEqual(pinned, {"2", "3"})


class HistoryBackfillTests(ChatTestBase):
    def test_first_open_fetches_history_and_pins(self):
        def at(minute, message_id, **kwargs):
            return discord_payload(
                message_id, timestamp=f"2026-12-04T10:{minute:02}:00+00:00", **kwargs
            )

        # Newest first, as Discord returns them.
        self.service.channel_history[CHANNEL] = [
            at(3, "3", content="newest"),
            at(2, "2", webhook_id=WEBHOOK, content="sent from cardboard"),
            at(1, "1", content="oldest"),
        ]
        self.service.channel_pins[CHANNEL] = [at(0, "0", content="old pin")]

        self.assertEqual(mirror.backfill_history(self.puzzle), 4)
        self.assertEqual(
            [m.content for m in mirror.recent_messages(self.puzzle)],
            ["old pin", "oldest", "sent from cardboard", "newest"],
        )
        self.assertTrue(ChatMessage.objects.get(discord_message_id="0").pinned)
        # Our webhook's messages are history too.
        self.assertTrue(ChatMessage.objects.filter(discord_message_id="2").exists())

    def test_only_when_nothing_is_stored(self):
        mirror.record_discord_message(discord_payload("1"))
        self.service.channel_history[CHANNEL] = [discord_payload("2")]
        self.assertEqual(mirror.backfill_history(self.puzzle), 0)

    def test_empty_channel_isnt_refetched_on_every_open(self):
        with patch.object(
            self.service, "get_channel_messages", return_value=[]
        ) as fetch:
            mirror.backfill_history(self.puzzle)
            mirror.backfill_history(self.puzzle)
        self.assertEqual(fetch.call_count, 1)

    def test_puzzle_without_channel(self):
        self.room.text_channel_id = None
        self.room.save()
        self.assertEqual(mirror.backfill_history(self.puzzle), 0)


class CardboardToDiscordTests(ChatTestBase):
    def setUp(self):
        super().setUp()
        self.user = Puzzler.objects.create_user(
            username="alice", password="x", first_name="Alice", last_name="Adams"
        )

    def test_send_posts_through_webhook_as_the_user(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "is it a pangram?")
        self.assertEqual(message.status, ChatMessage.Status.PENDING)

        mirror.deliver(message)

        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.SENT)
        self.assertIsNotNone(message.discord_message_id)
        post = self.service.webhook_posts[0]
        self.assertEqual(post["webhook_id"], WEBHOOK)
        self.assertEqual(post["token"], "token-111")
        self.assertEqual(post["username"], "Alice Adams")
        self.assertEqual(post["content"], "is it a pangram?")

    def test_gone_webhook_is_recreated_and_retried(self):
        self.service.webhook_error = WebhookGone("deleted")
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        mirror.deliver(message)
        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.SENT)
        self.assertEqual(len(self.service.webhook_posts), 1)
        self.assertIn(CHANNEL, self.service.webhooks)

    def test_rate_limit_waits_and_retries(self):
        self.service.webhook_error = RateLimited(0.01)
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        mirror.deliver(message)
        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.SENT)

    def test_failure_marks_failed(self):
        self.service.webhook_error = ChatServiceError("500")
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        mirror.deliver(message)
        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.FAILED)

    def test_echo_stored_by_backfill_is_merged(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        # The fake service hands out ids from 9001.
        mirror.record_discord_message(
            discord_payload("9001", webhook_id=WEBHOOK), from_history=True
        )
        mirror.deliver(message)
        self.assertEqual(ChatMessage.objects.count(), 1)
        self.assertEqual(ChatMessage.objects.get().source, "cardboard")

    def test_webhook_username_rules(self):
        self.assertEqual(mirror.webhook_username("Discord Dan"), "Dscord Dan")
        self.assertEqual(mirror.webhook_username("clyde"), "Clyd3")
        self.assertEqual(mirror.webhook_username("everyone"), "Cardboard user")
        self.assertEqual(len(mirror.webhook_username("x" * 200)), 80)

    def test_task_skips_messages_already_sent(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        chat.tasks.send_chat_message(message.id)
        chat.tasks.send_chat_message(message.id)
        self.assertEqual(len(self.service.webhook_posts), 1)

    def test_unexpected_error_marks_failed_and_broadcasts(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        for error in [
            requests.ConnectionError("reset"),
            ValueError("bad token"),
            RuntimeError("soft time limit"),
        ]:
            message.status = ChatMessage.Status.PENDING
            message.save()
            self.service.webhook_error = error
            with (
                patch.object(mirror, "broadcast") as broadcast,
                self.assertLogs("chat.mirror", "ERROR"),
            ):
                mirror.deliver(message)
            message.refresh_from_db()
            self.assertEqual(message.status, ChatMessage.Status.FAILED)
            broadcast.assert_called_once()
            self.assertEqual(broadcast.call_args.args[0].status, "failed")

    def test_task_logs_start_and_outcome(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        with self.assertLogs("chat.tasks", "INFO") as logs:
            chat.tasks.send_chat_message(message.id)
        self.assertIn(f"send_chat_message start id={message.id}", logs.output[0])
        self.assertIn("status=sent", logs.output[-1])

    def test_task_marks_failed_on_unexpected_error(self):
        self.service.webhook_error = OSError("broken pipe")
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        with self.assertLogs("chat.mirror", "ERROR"):
            chat.tasks.send_chat_message(message.id)
        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.FAILED)

    def test_task_skips_a_message_another_task_is_sending(self):
        from django.core.cache import cache

        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        cache.add(f"chat-send:{message.id}", 1, 60)
        chat.tasks.send_chat_message(message.id)
        self.assertEqual(self.service.webhook_posts, [])
        cache.delete(f"chat-send:{message.id}")
        chat.tasks.send_chat_message(message.id)
        self.assertEqual(len(self.service.webhook_posts), 1)

    def test_queue_failure_marks_failed(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hello")
        with (
            patch.object(
                chat.tasks.send_chat_message,
                "delay",
                side_effect=ConnectionError("redis"),
            ),
            self.assertLogs("chat.mirror", "ERROR"),
        ):
            mirror.queue_send(message)
        message.refresh_from_db()
        self.assertEqual(message.status, ChatMessage.Status.FAILED)

    def test_new_channel_gets_a_webhook_and_token_is_encrypted(self):
        room = ChatRoom.objects.create(name="New", service="FAKE")
        Puzzle.objects.create(
            name="New", hunt=self.hunt, url="https://chat.test/new", chat_room=room
        )
        room.create_channels()
        room.refresh_from_db()
        self.assertEqual(room.webhook_id, "wh-New-text")
        self.assertEqual(room.webhook_token, "token-New-text")
        self.assertNotIn("token-New-text", room.webhook_token_encrypted)

    def test_token_isnt_in_the_api(self):
        data = str(PuzzleSerializer(self.puzzle).data)
        self.assertNotIn("token", data)
        self.assertNotIn(WEBHOOK, data)


class DiscordWebhookRequestTests(TestCase):
    """DiscordChatService.execute_webhook against a mocked Discord."""

    def setUp(self):
        self.service = DiscordChatService(MagicMock(DISCORD_API_TOKEN="bot-token"))

    def response(self, status, json=None):
        response = MagicMock(status_code=status, ok=200 <= status < 300)
        response.json.return_value = json or {}
        response.text = ""
        return response

    @patch("discord_lib.discord_chat_service.requests.post")
    def test_request_shape(self, post):
        post.return_value = self.response(200, {"id": "77"})
        result = self.service.execute_webhook(
            "wh", "tok", "hi", "Alice", "https://img/a.png"
        )
        self.assertEqual(result["id"], "77")
        url = post.call_args.args[0]
        kwargs = post.call_args.kwargs
        self.assertEqual(url, "https://discord.com/api/webhooks/wh/tok")
        self.assertEqual(kwargs["params"], {"wait": "true"})
        self.assertEqual(kwargs["json"]["username"], "Alice")
        self.assertEqual(kwargs["json"]["avatar_url"], "https://img/a.png")
        self.assertEqual(kwargs["json"]["allowed_mentions"], {"parse": ["users"]})
        # Webhooks authenticate by token; the bot token isn't sent.
        self.assertNotIn("headers", kwargs)

    @patch("discord_lib.discord_chat_service.requests.post")
    def test_errors(self, post):
        post.return_value = self.response(404)
        with self.assertRaises(WebhookGone):
            self.service.execute_webhook("wh", "tok", "hi", "A")
        post.return_value = self.response(429, {"retry_after": 2.5})
        with self.assertRaises(RateLimited) as caught:
            self.service.execute_webhook("wh", "tok", "hi", "A")
        self.assertEqual(caught.exception.retry_after, 2.5)
        post.return_value = self.response(500)
        with self.assertRaises(ChatServiceError):
            self.service.execute_webhook("wh", "tok", "hi", "A")
        post.side_effect = requests.ConnectionError("down")
        with self.assertRaises(ChatServiceError):
            self.service.execute_webhook("wh", "tok", "hi", "A")

    @patch("discord_lib.discord_chat_service.requests.get")
    def test_pins_new_and_old_endpoint_shapes(self, get):
        get.return_value = self.response(200, {"items": [{"message": {"id": "1"}}]})
        self.assertEqual(self.service.get_pinned_messages("c"), [{"id": "1"}])
        get.side_effect = [self.response(404), self.response(200, [{"id": "2"}])]
        get.return_value = None
        self.assertEqual(self.service.get_pinned_messages("c"), [{"id": "2"}])


class ChatApiTests(ChatTestBase):
    def setUp(self):
        super().setUp()
        self.user = Puzzler.objects.create_user(username="alice", password="x")
        assign_perm("hunt_access", self.user, self.hunt)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.url = f"/api/v1/puzzles/{self.puzzle.id}/chat"

    def test_get_lists_messages_and_backfills(self):
        self.service.channel_history[CHANNEL] = [discord_payload("1")]
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["has_channel"])
        self.assertEqual(len(response.data["messages"]), 1)
        self.assertEqual(response.data["messages"][0]["author"]["name"], "Robin (team)")

    def test_post_stores_pending_and_queues_send(self):
        with patch.object(chat.tasks.send_chat_message, "delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    self.url, {"content": " hi team ", "nonce": "n1"}, format="json"
                )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "pending")
        self.assertEqual(response.data["nonce"], "n1")
        self.assertEqual(response.data["content"], "hi team")
        delay.assert_called_once_with(response.data["id"])

    def test_post_validation(self):
        with patch.object(chat.tasks.send_chat_message, "delay"):
            self.assertEqual(
                self.client.post(self.url, {"content": "  "}).status_code, 400
            )
            self.assertEqual(
                self.client.post(self.url, {"content": "x" * 2001}).status_code, 400
            )
            self.room.text_channel_id = None
            self.room.save()
            self.assertEqual(
                self.client.post(self.url, {"content": "hi"}).status_code, 400
            )

    def test_needs_hunt_access(self):
        outsider = Puzzler.objects.create_user(username="eve", password="x")
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"content": "hi"}).status_code, 403)

    def test_post_when_queue_is_down_returns_failed_message(self):
        with patch.object(
            chat.tasks.send_chat_message, "delay", side_effect=OSError("redis")
        ):
            with (
                self.assertLogs("chat.mirror", "ERROR"),
                self.captureOnCommitCallbacks(execute=True),
            ):
                response = self.client.post(self.url, {"content": "hi"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            ChatMessage.objects.get(pk=response.data["id"]).status, "failed"
        )

    def test_get_one_message_status(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hi")
        response = self.client.get(f"{self.url}/{message.id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")
        other = Puzzle.objects.create(
            name="Other", hunt=self.hunt, url="https://chat.test/other"
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/puzzles/{other.id}/chat/{message.id}"
            ).status_code,
            404,
        )

    def test_retry_failed_message_requeues_it(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hi")
        mirror.mark_failed(message)
        with patch.object(chat.tasks.send_chat_message, "delay") as delay:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(f"{self.url}/{message.id}/retry")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")
        delay.assert_called_once_with(message.id)

    def test_retry_stuck_pending_but_not_fresh_or_sent(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hi")
        retry_url = f"{self.url}/{message.id}/retry"
        with patch.object(chat.tasks.send_chat_message, "delay") as delay:
            # Just sent: still on its first try.
            self.assertEqual(self.client.post(retry_url).status_code, 409)
            ChatMessage.objects.filter(pk=message.pk).update(
                created_at=timezone.now() - timedelta(minutes=1)
            )
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.client.post(retry_url).status_code, 200)
            delay.assert_called_once()
            ChatMessage.objects.filter(pk=message.pk).update(status="sent")
            self.assertEqual(self.client.post(retry_url).status_code, 409)

    def test_only_the_sender_can_retry(self):
        bob = Puzzler.objects.create_user(username="bob", password="x")
        message = mirror.create_outgoing(self.puzzle, bob, "hi")
        mirror.mark_failed(message)
        response = self.client.post(f"{self.url}/{message.id}/retry")
        self.assertEqual(response.status_code, 403)

    def test_retry_then_late_original_task_sends_once(self):
        message = mirror.create_outgoing(self.puzzle, self.user, "hi")
        mirror.mark_failed(message)
        mirror.retry(message)
        # The retry's task and the original's late one both run.
        chat.tasks.send_chat_message(message.id)
        chat.tasks.send_chat_message(message.id)
        self.assertEqual(len(self.service.webhook_posts), 1)
