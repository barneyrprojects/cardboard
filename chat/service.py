from django.conf import settings


class ChatService:
    """Singleton interface providing Chat channel manipulation methods.

    This abstraction is meant to be used by `models.ChatRoom`, not directly by
    developers. Implementations of this interface must be registered in Django
    settings under a dict named `CHAT_SERVICES` (see `models.ChatRoom` for
    details).
    """

    __instances = {}

    def __init__(self, settings):
        """Constructs the ChatService using a Django settings object.

        ChatService implementations must override this constructor.
        """
        raise NotImplementedError("Can't instantiate abstract ChatService class")

    @classmethod
    def get_instance(cls):
        if cls not in cls.__instances:
            cls.__instances[cls] = cls(settings)
        return cls.__instances[cls]

    def create_text_channel(self, guild_id, name, *args, **kwargs):
        raise NotImplementedError

    def get_text_channel_participants(self, channel_id):
        raise NotImplementedError

    def delete_text_channel(self, channel_id):
        raise NotImplementedError

    def create_audio_channel(self, guild_id, name, *args, **kwargs):
        raise NotImplementedError

    def delete_audio_channel(self, channel_id):
        raise NotImplementedError

    def create_channel_url(self, guild_id, channel_id, is_audio=False):
        raise NotImplementedError

    def categorize_channel(self, guild_id, channel_id, category_name):
        raise NotImplementedError

    def archive_channel(self, guild_id, channel_id, *args, **kwargs):
        raise NotImplementedError

    def unarchive_text_channel(self, guild_id, channel_id, *args, **kwargs):
        raise NotImplementedError

    def unarchive_voice_channel(self, guild_id, channel_id, *args, **kwargs):
        raise NotImplementedError

    def send_message(self, channel_id, msg, embedded_urls={}, pin=False):
        raise NotImplementedError

    def announce(self, channel_id, msg, embedded_urls={}):
        raise NotImplementedError

    def handle_tag_added(self, channel_id, puzzle, tag_name):
        raise NotImplementedError

    def handle_tag_removed(self, channel_id, puzzle, tag_name):
        raise NotImplementedError

    def handle_puzzle_rename(self, channel_id, new_name):
        raise NotImplementedError

    def set_channel_topic(self, channel_id, topic):
        raise NotImplementedError

    def list_voice_channels(self, guild_id, category_name):
        """Returns [{"id", "name", "position"}] for the voice channels in every
        category called category_name (case-insensitive), or None if the
        service couldn't be reached."""
        raise NotImplementedError

    def list_category_names(self, guild_id):
        """Names of all channel categories in the guild, or None if the service
        couldn't be reached. Used to suggest a name when none matches."""
        raise NotImplementedError

    # Two-way chat (see chat.mirror).

    def create_webhook(self, channel_id):
        """Creates a webhook in the text channel; returns {"id", "token"},
        or None if it couldn't."""
        raise NotImplementedError

    def execute_webhook(self, webhook_id, token, content, username, avatar_url=None):
        """Posts content through the webhook as username and returns the
        created message (Discord's JSON). Raises WebhookGone if the webhook no
        longer exists, RateLimited if asked to slow down, and ChatServiceError
        for anything else."""
        raise NotImplementedError

    def get_channel_messages(self, channel_id, limit=100):
        """The channel's latest messages (Discord's JSON, newest first), or
        None if they couldn't be fetched."""
        raise NotImplementedError

    def get_pinned_messages(self, channel_id):
        """The channel's pinned messages (Discord's JSON), or None."""
        raise NotImplementedError


class ChatServiceError(Exception):
    pass


class WebhookGone(ChatServiceError):
    """The webhook was deleted (in Discord, or with its channel)."""


class RateLimited(ChatServiceError):
    def __init__(self, retry_after):
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after
