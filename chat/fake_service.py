from .service import ChatService


class FakeChatService(ChatService):
    def __init__(self, django_settings):
        self.text_channels = set()
        self.audio_channels = set()
        self.archived_channels = set()
        self.category_to_channel = dict()
        self.messages = set()
        self.topics = dict()
        self.renamed_channels = dict()
        # category name -> [{"id", "name", "position"}], set up by tests
        self.voice_channels_by_category = dict()
        self.reset_chat()

    def reset_chat(self):
        """Two-way chat state; tests call this in setUp (this is a singleton)."""
        self.webhooks = dict()  # channel id -> {"id", "token"}
        self.webhook_posts = []  # kwargs of each execute_webhook call
        self.webhook_error = None  # exception to raise from execute_webhook
        self.channel_history = dict()  # channel id -> [message JSON]
        self.channel_pins = dict()  # channel id -> [message JSON]
        self._next_message_id = 9000

    def create_webhook(self, channel_id):
        webhook = {"id": f"wh-{channel_id}", "token": f"token-{channel_id}"}
        self.webhooks[channel_id] = webhook
        return webhook

    def execute_webhook(self, webhook_id, token, content, username, avatar_url=None):
        if self.webhook_error:
            error, self.webhook_error = self.webhook_error, None
            raise error
        self.webhook_posts.append(
            {
                "webhook_id": webhook_id,
                "token": token,
                "content": content,
                "username": username,
                "avatar_url": avatar_url,
            }
        )
        self._next_message_id += 1
        return {
            "id": str(self._next_message_id),
            "webhook_id": webhook_id,
            "content": content,
            "timestamp": "2026-01-01T00:00:00+00:00",
            "author": {"id": webhook_id, "username": username, "bot": True},
        }

    def get_channel_messages(self, channel_id, limit=100):
        return self.channel_history.get(channel_id, [])[:limit]

    def get_pinned_messages(self, channel_id):
        return self.channel_pins.get(channel_id, [])

    def create_text_channel(self, guild_id, name, *args, **kwargs):
        channel_id = name + "-text"
        self.text_channels.add(channel_id)
        return channel_id

    def create_audio_channel(self, guild_id, name, *args, **kwargs):
        channel_id = name + "-audio"
        self.audio_channels.add(channel_id)
        return channel_id

    def delete_text_channel(self, channel_id):
        self.text_channels.remove(channel_id)

    def delete_audio_channel(self, channel_id):
        self.audio_channels.remove(channel_id)

    def archive_channel(self, guild_id, channel_id, *args, **kwargs):
        self.archived_channels.add(channel_id)

    def unarchive_text_channel(self, guild_id, channel_id, *args, **kwargs):
        if channel_id in self.archived_channels:
            self.archived_channels.remove(channel_id)

    def unarchive_voice_channel(self, guild_id, channel_id, *args, **kwargs):
        if channel_id in self.archived_channels:
            self.archived_channels.remove(channel_id)

    def categorize_channel(self, guild_id, channel_id, category_name):
        if channel_id in self.archived_channels:
            self.archived_channels.remove(channel_id)

        for category in self.category_to_channel.keys():
            if (
                category != category_name
                and channel_id in self.category_to_channel[category]
            ):
                self.category_to_channel[category].remove(channel_id)

        if category_name not in self.category_to_channel:
            self.category_to_channel[category_name] = set()

        self.category_to_channel[category_name].add(channel_id)

    def create_channel_url(self, guild_id, channel_id, is_audio=False):
        if is_audio:
            return f"https://discord.gg/fake-{channel_id}"
        return ""

    def send_message(self, channel_id, msg, embedded_urls={}, pin=False):
        self.messages.add(msg)

    def announce(self, channel_id, msg, embedded_urls={}):
        self.messages.add(msg)

    def handle_puzzle_rename(self, channel_id, new_name):
        self.renamed_channels[channel_id] = new_name

    def handle_tag_added(self, channel_id, puzzle, tag_name):
        pass

    def handle_tag_removed(self, channel_id, puzzle, tag_name):
        pass

    def set_channel_topic(self, channel_id, topic):
        self.topics[channel_id] = topic

    def list_voice_channels(self, guild_id, category_name):
        return list(self.voice_channels_by_category.get(category_name.lower(), []))

    def list_category_names(self, guild_id):
        return sorted(self.voice_channels_by_category)
