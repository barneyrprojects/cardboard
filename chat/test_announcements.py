"""The team announcements channel mirrored into Cardboard."""

from django.core.cache import cache
from django.test import TestCase, override_settings
from guardian.shortcuts import assign_perm
from rest_framework.test import APIClient

from accounts.models import Puzzler
from hunts.models import Hunt

from . import announcements
from .fake_service import FakeChatService
from .models import Announcement
from .test_mirror import IN_MEMORY_LAYER, LOCMEM_CACHE, discord_payload

CHANNEL = "777"


@override_settings(
    CHAT_DEFAULT_SERVICE="FAKE",
    CHAT_SERVICES={"FAKE": FakeChatService},
    CACHES=LOCMEM_CACHE,
    CHANNEL_LAYERS=IN_MEMORY_LAYER,
)
class AnnouncementTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.service = FakeChatService.get_instance()
        self.service.reset_chat()
        self.hunt = Hunt.objects.create(name="announce hunt", url="a.test")
        self.hunt.settings.discord_team_announcements_channel_id = CHANNEL
        self.hunt.settings.save()

    def post(self, message_id="1", **overrides):
        return discord_payload(
            message_id,
            channel_id=CHANNEL,
            content=overrides.pop("content", "Meta unlocked! Everyone to Round 2"),
            **overrides,
        )


class AnnouncementMirrorTests(AnnouncementTestBase):
    def test_post_in_announcements_channel_is_stored(self):
        [announcement] = announcements.record_post(self.post())
        self.assertEqual(announcement.hunt, self.hunt)
        self.assertEqual(announcement.author_name, "Robin (team)")
        self.assertEqual(announcement.content, "Meta unlocked! Everyone to Round 2")
        self.assertEqual(len(announcement.attachments), 1)

    def test_other_channels_are_ignored(self):
        self.assertEqual(
            announcements.record_post(discord_payload("2", channel_id="999")), []
        )
        self.assertFalse(Announcement.objects.exists())

    def test_every_hunt_using_the_channel_gets_it(self):
        other = Hunt.objects.create(name="second hunt", url="b.test")
        other.settings.discord_team_announcements_channel_id = CHANNEL
        other.settings.save()
        self.assertEqual(len(announcements.record_post(self.post())), 2)

    def test_edit_and_delete(self):
        announcements.record_post(self.post())
        announcements.record_edit(
            {
                "id": "1",
                "content": "Meta unlocked! Round 3 actually",
                "edited_timestamp": "2026-12-04T11:00:00+00:00",
            }
        )
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.content, "Meta unlocked! Round 3 actually")
        self.assertIsNotNone(announcement.edited_at)

        announcements.record_delete("1")
        announcement.refresh_from_db()
        self.assertIsNotNone(announcement.deleted_at)
        self.assertEqual(announcements.serialize(announcement)["content"], "")

    def test_backfill_once(self):
        self.service.channel_history[CHANNEL] = [self.post("2"), self.post("1")]
        self.assertEqual(announcements.backfill(self.hunt), 2)
        self.assertEqual(announcements.backfill(self.hunt), 0)

    def test_read_markers(self):
        user = Puzzler.objects.create_user(username="u", password="x")
        [first] = announcements.record_post(self.post("1"))
        # First visit: existing history counts as read, so no pop-up flood.
        announcements.mark_existing_read(user, self.hunt)
        self.assertEqual(announcements.last_read_id(user, self.hunt), first.id)
        [second] = announcements.record_post(self.post("2"))
        self.assertLess(announcements.last_read_id(user, self.hunt), second.id)
        announcements.mark_read(user, self.hunt, second.id)
        # Never goes backwards.
        announcements.mark_read(user, self.hunt, first.id)
        self.assertEqual(announcements.last_read_id(user, self.hunt), second.id)


class AnnouncementApiTests(AnnouncementTestBase):
    def setUp(self):
        super().setUp()
        self.user = Puzzler.objects.create_user(username="alice", password="x")
        assign_perm("hunt_access", self.user, self.hunt)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.url = f"/api/v1/hunts/{self.hunt.id}/announcements"

    def test_list_backfills_and_reports_read_position(self):
        self.service.channel_history[CHANNEL] = [self.post("1")]
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["channel_configured"])
        [item] = response.data["announcements"]
        self.assertEqual(item["author"]["name"], "Robin (team)")
        # History from before the first visit doesn't pop up.
        self.assertEqual(response.data["last_read_id"], item["id"])

    def test_new_announcement_is_unread_then_marked_read(self):
        self.client.get(self.url)
        [new] = announcements.record_post(self.post("5"))
        response = self.client.get(self.url)
        self.assertLess(response.data["last_read_id"], new.id)

        response = self.client.post(self.url, {"up_to_id": new.id}, format="json")
        self.assertEqual(response.data["last_read_id"], new.id)
        self.assertEqual(self.client.get(self.url).data["last_read_id"], new.id)

    def test_deleted_are_not_listed(self):
        announcements.record_post(self.post("1"))
        announcements.record_delete("1")
        self.assertEqual(self.client.get(self.url).data["announcements"], [])

    def test_needs_hunt_access(self):
        outsider = Puzzler.objects.create_user(username="eve", password="x")
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(self.url).status_code, 403)
