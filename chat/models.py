from django.conf import settings
from django.db import models
from django.dispatch import receiver
from django_softdelete.models import SoftDeleteModel

from . import crypto


def _get_default_service():
    return settings.CHAT_DEFAULT_SERVICE


SERVICE_CHOICES = ["DISCORD"]


class ChatRoom(SoftDeleteModel):
    """Represents a space for users to communicate about a topic (i.e. puzzle).

    A single ChatRoom object can include multiple channels for different media
    like text and audio. For example, a single ChatRoom instance named "Foo" for
    discussing a puzzle "Foo" might manage both a text and audio channel for
    that topic.

    The backing chat service must be implemented with the
    `chat.service.ChatService` interface. Concrete implementations of
    `ChatService` must be registered in Django settings under a dict named
    `CHAT_SERVICES`, mapping string names to ChatService classes. A
    `Chat_DEFAULT_SERVICE` string setting must also be specified. For example, a
    DiscordChatService implementation of ChatService can be registered like
    this:

        CHAT_DEFAULT_SERVICE = "DISCORD"
        CHAT_SERVICES = {
            "DISCORD": discord_lib.DiscordChatService,
        }

    The example above will let users select "DISCORD" for the ChatRoom.services
    field and will set ChatRooms to use "DISCORD" when left unspecified.
    ChatRoom's channel manipulation methods will automatically use the
    DiscordChatService implementation for objects set to "DISCORD" service.

    Django models and views should interface with this ChatRoom model directly,
    not the underlying ChatService interface.
    """

    service = models.CharField(
        max_length=32,
        choices=[(service, service) for service in SERVICE_CHOICES],
        default=_get_default_service,
    )
    name = models.CharField(max_length=255)

    text_channel_id = models.CharField(max_length=255, null=True, blank=True)
    text_channel_url = models.URLField(null=True, blank=True)

    audio_channel_url = models.URLField(null=True, blank=True)
    audio_channel_id = models.CharField(max_length=255, null=True, blank=True)

    # Webhook in the text channel, used to post Cardboard chat messages under
    # the sender's name. The token is encrypted (see chat.crypto) and never
    # leaves the server.
    webhook_id = models.CharField(max_length=255, null=True, blank=True)
    webhook_token_encrypted = models.TextField(blank=True, default="")

    def __str__(self):
        return self.name

    @property
    def webhook_token(self):
        return crypto.decrypt(self.webhook_token_encrypted)

    def set_webhook(self, webhook_id, token):
        self.webhook_id = webhook_id
        self.webhook_token_encrypted = crypto.encrypt(token)
        self.save(update_fields=["webhook_id", "webhook_token_encrypted"])

    def ensure_webhook(self):
        """Creates the channel's webhook if it has none (or an unreadable one).
        Returns (webhook_id, token), or (None, None) if that isn't possible."""
        if not self.text_channel_id:
            return None, None
        token = self.webhook_token
        if self.webhook_id and token:
            return self.webhook_id, token
        webhook = self.get_service().create_webhook(self.text_channel_id)
        if not webhook:
            return None, None
        self.set_webhook(webhook["id"], webhook["token"])
        return webhook["id"], webhook["token"]

    def get_service(self):
        return settings.CHAT_SERVICES[self.service].get_instance()

    def get_guild_id(self):
        return self.puzzle.hunt.settings.discord_guild_id

    def _get_category_name(self):
        if self.puzzle.is_solved():
            return self.puzzle.hunt.settings.discord_archive_category

        if self.puzzle.is_meta:
            return self.puzzle.hunt.settings.discord_metas_category

        metas = self.puzzle.metas.order_by("created_on").all()
        if len(metas) > 0:
            return metas[0].name  # default to the oldest created meta
        else:
            None

    def _get_text_category_name(self):
        return (
            self._get_category_name()
            or self.puzzle.hunt.settings.discord_unassigned_text_category
        )

    def _get_audio_category_name(self):
        return (
            self._get_category_name()
            or self.puzzle.hunt.settings.discord_unassigned_voice_category
        )

    def create_channels(self):
        service = self.get_service()
        update_fields = []
        if self.text_channel_id is None:
            self.text_channel_id = service.create_text_channel(
                self.get_guild_id(), self.name, self._get_text_category_name()
            )
            self.text_channel_url = service.create_channel_url(
                self.get_guild_id(), self.text_channel_id, is_audio=False
            )
            update_fields.extend(["text_channel_id", "text_channel_url"])
            if self.text_channel_id:
                webhook = service.create_webhook(self.text_channel_id)
                if webhook:
                    self.webhook_id = webhook["id"]
                    self.webhook_token_encrypted = crypto.encrypt(webhook["token"])
                    update_fields.extend(["webhook_id", "webhook_token_encrypted"])

        # By default puzzles are text-only and solvers use the hunt's shared
        # VoiceRooms. Code that touches audio channels already skips when
        # audio_channel_id is None.
        wants_audio = self.puzzle.hunt.settings.create_voice_channel_per_puzzle
        if wants_audio and self.audio_channel_id is None:
            self.audio_channel_id = service.create_audio_channel(
                self.get_guild_id(), self.name, self._get_audio_category_name()
            )
            self.audio_channel_url = service.create_channel_url(
                self.get_guild_id(), self.audio_channel_id, is_audio=True
            )
            update_fields.extend(["audio_channel_id", "audio_channel_url"])

        if update_fields:
            self.save(update_fields=update_fields)

    def archive_channels(self):
        service = self.get_service()
        archive_category = self.puzzle.hunt.settings.discord_archive_category
        if self.text_channel_id:
            service.archive_channel(
                self.get_guild_id(), self.text_channel_id, archive_category
            )
        if self.audio_channel_id:
            service.archive_channel(
                self.get_guild_id(), self.audio_channel_id, archive_category
            )

    def update_category(self):
        service = self.get_service()
        if self.text_channel_id:
            service.categorize_channel(
                self.get_guild_id(),
                self.text_channel_id,
                self._get_text_category_name(),
            )
        if self.audio_channel_id:
            service.categorize_channel(
                self.get_guild_id(),
                self.audio_channel_id,
                self._get_audio_category_name(),
            )

    def unarchive_channels(self):
        service = self.get_service()
        if self.text_channel_id:
            service.unarchive_text_channel(
                self.get_guild_id(),
                self.text_channel_id,
                self._get_text_category_name(),
            )
        if self.audio_channel_id:
            service.unarchive_voice_channel(
                self.get_guild_id(),
                self.audio_channel_id,
                self._get_audio_category_name(),
            )

    def delete_channels(self, check_if_used=False):
        service = self.get_service()
        update_fields = []

        if self.audio_channel_id:
            service.delete_audio_channel(self.audio_channel_id)
            self.audio_channel_id = None
            self.audio_channel_url = ""
            update_fields.extend(["audio_channel_id", "audio_channel_url"])

        if self.text_channel_id:
            if check_if_used:
                participants = service.get_text_channel_participants(
                    self.text_channel_id
                )
                should_delete_text_channel = (
                    participants is not None and len(participants) == 0
                )
            else:
                should_delete_text_channel = True

        else:
            should_delete_text_channel = False

        if should_delete_text_channel:
            service.delete_text_channel(self.text_channel_id)
            self.text_channel_id = None
            self.text_channel_url = ""
            # The webhook went with the channel.
            self.webhook_id = None
            self.webhook_token_encrypted = ""
            update_fields.extend(
                [
                    "text_channel_id",
                    "text_channel_url",
                    "webhook_id",
                    "webhook_token_encrypted",
                ]
            )

        if update_fields:
            self.save(update_fields=update_fields)

    def send_message(self, msg, embedded_urls={}, pin=False):
        """
        Sends msg to text channel.
        embedded_urls is a map mapping display_text to url.
        e.g. { "Join voice channel": "https://discord.gg/XXX" }
        """
        if self.text_channel_id:
            service = self.get_service()
            service.send_message(self.text_channel_id, msg, embedded_urls, pin)

    def send_and_announce_message(self, msg):
        self.get_service().announce(
            self.puzzle.hunt.settings.discord_puzzle_announcements_channel_id, msg
        )
        self.send_message(msg)

    def send_and_announce_message_with_embedded_urls(self, msg, puzzle):
        embedded_urls = {}
        if puzzle:
            embedded_urls = puzzle.create_field_url_map()
        self.get_service().announce(
            self.puzzle.hunt.settings.discord_puzzle_announcements_channel_id,
            msg,
            embedded_urls,
        )
        self.send_message(msg, embedded_urls)

    def announce_message_with_embedded_urls(self, msg, puzzle):
        embedded_urls = {}
        if puzzle:
            embedded_urls = puzzle.create_field_url_map()
        self.get_service().announce(
            self.puzzle.hunt.settings.discord_puzzle_announcements_channel_id,
            msg,
            embedded_urls,
        )

    def send_and_pin_message_with_embedded_urls(self, msg, puzzle):
        embedded_urls = {}
        if puzzle:
            embedded_urls = puzzle.create_field_url_map()
        self.send_message(msg, embedded_urls, pin=True)

    def handle_priority_change(self, old_priority_label, new_priority_label):
        self.send_message(
            f"Priority changed from {old_priority_label} to **{new_priority_label}**."
        )

    def handle_tag_added(self, puzzle, tag_name):
        # Any service-specific logic should go in the handler below
        self.get_service().handle_tag_added(
            self.puzzle.hunt.settings.discord_puzzle_announcements_channel_id,
            puzzle,
            tag_name,
        )

    def handle_tag_removed(self, puzzle, tag_name):
        self.get_service().handle_tag_removed(
            self.puzzle.hunt.settings.discord_puzzle_announcements_channel_id,
            puzzle,
            tag_name,
        )

    def handle_puzzle_rename(self, new_name):
        service = self.get_service()
        if self.text_channel_id:
            service.handle_puzzle_rename(self.text_channel_id, new_name)
        if self.audio_channel_id:
            service.handle_puzzle_rename(self.audio_channel_id, new_name)

    def set_topic(self, topic):
        if self.text_channel_id:
            self.get_service().set_channel_topic(self.text_channel_id, topic)

    def handle_voice_room_change(self, voice_room):
        """Tells the puzzle's text channel which shared voice room it's in."""
        if voice_room:
            link = f" – {voice_room.invite_url}" if voice_room.invite_url else ""
            self.send_message(f"🔊 Now in **{voice_room.name}**{link}")
            self.set_topic(f"🔊 {voice_room.name}{link}")
        else:
            self.send_message("🔇 No longer assigned to a voice room.")
            self.set_topic("")


class VoiceRoom(models.Model):
    """A shared Discord voice channel that puzzles can be pointed at.

    Voice rooms are created by hand in Discord (in the hunt's
    `discord_voice_rooms_category`) and imported with "Sync voice rooms".
    """

    hunt = models.ForeignKey(
        "hunts.Hunt", on_delete=models.CASCADE, related_name="voice_rooms"
    )
    service = models.CharField(
        max_length=32,
        choices=[(service, service) for service in SERVICE_CHOICES],
        default=_get_default_service,
    )
    name = models.CharField(max_length=100)
    channel_id = models.CharField(max_length=255)
    invite_url = models.URLField(blank=True)
    position = models.IntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["hunt", "channel_id"], name="unique_voice_room_per_hunt"
            ),
        ]

    def __str__(self):
        return self.name


class ChatRole(models.Model):
    """Represents group permissions on a chat platform (like a Discord role)."""

    hunt = models.ForeignKey(
        "hunts.Hunt", on_delete=models.CASCADE, related_name="chat_roles"
    )
    service = models.CharField(
        max_length=32,
        choices=[(service, service) for service in SERVICE_CHOICES],
        default=_get_default_service,
    )

    name = models.CharField(max_length=100)
    role_id = models.CharField(max_length=255)

    def __str__(self):
        return self.name


class ChatMessage(models.Model):
    """One message in a puzzle's chat, mirrored between Discord and Cardboard.

    Messages written in Discord arrive through the bot (source DISCORD).
    Messages written on the puzzle page are stored first (source CARDBOARD,
    status PENDING), then posted to Discord through the channel's webhook,
    which fills in discord_message_id.
    """

    class Source(models.TextChoices):
        DISCORD = "discord"
        CARDBOARD = "cardboard"

    class Status(models.TextChoices):
        PENDING = "pending"
        SENT = "sent"
        FAILED = "failed"

    puzzle = models.ForeignKey(
        "puzzles.Puzzle", on_delete=models.CASCADE, related_name="chat_messages"
    )
    source = models.CharField(max_length=16, choices=Source.choices)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.SENT
    )
    # Unique once known; null while a Cardboard message is still on its way.
    discord_message_id = models.CharField(
        max_length=32, unique=True, null=True, blank=True
    )
    # Set by the sending tab so it can match its optimistic copy.
    client_nonce = models.CharField(max_length=64, blank=True, default="")

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="chat_messages",
    )
    author_discord_id = models.CharField(max_length=32, blank=True, default="")
    author_name = models.CharField(max_length=100)
    author_avatar_url = models.URLField(max_length=500, blank=True, default="")
    author_is_bot = models.BooleanField(default=False)

    content = models.TextField(blank=True, default="")
    # [{"url", "filename", "content_type", "width", "height"}]
    attachments = models.JSONField(default=list, blank=True)
    # Simplified embeds: [{"title", "description", "url", "fields": [...]}]
    embeds = models.JSONField(default=list, blank=True)
    # Discord user id -> display name, for rendering <@id> mentions.
    mentions = models.JSONField(default=dict, blank=True)
    pinned = models.BooleanField(default=False)

    created_at = models.DateTimeField()
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["puzzle", "created_at"])]

    def __str__(self):
        return f"{self.author_name}: {self.content[:40]}"


@receiver(models.signals.pre_delete, sender=ChatRoom)
def delete_chat_room_channels(sender, instance, using, **kwargs):
    instance.delete_channels()


class Announcement(models.Model):
    """A post in the team's Discord announcements channel, mirrored into
    Cardboard (see chat.announcements)."""

    hunt = models.ForeignKey(
        "hunts.Hunt", on_delete=models.CASCADE, related_name="announcements"
    )
    discord_message_id = models.CharField(max_length=32)
    author_name = models.CharField(max_length=100)
    author_avatar_url = models.URLField(max_length=500, blank=True, default="")
    content = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    embeds = models.JSONField(default=list, blank=True)
    mentions = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField()
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["hunt", "discord_message_id"],
                name="unique_announcement_per_hunt",
            ),
        ]

    def __str__(self):
        return f"{self.author_name}: {self.content[:40]}"


class AnnouncementReadMarker(models.Model):
    """How far a user has read a hunt's announcements: everything up to and
    including `last_read_id` (an Announcement id) has been seen."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="announcement_read_markers",
    )
    hunt = models.ForeignKey("hunts.Hunt", on_delete=models.CASCADE)
    last_read_id = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "hunt"], name="unique_announcement_marker"
            ),
        ]
