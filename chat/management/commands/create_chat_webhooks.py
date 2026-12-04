from django.core.management.base import BaseCommand

from chat.models import ChatRoom


class Command(BaseCommand):
    help = (
        "Creates the Discord webhook used to send Cardboard chat messages for "
        "every puzzle text channel that doesn't have one yet."
    )

    def add_arguments(self, parser):
        parser.add_argument("--hunt", help="Only this hunt (slug).")

    def handle(self, *args, hunt=None, **options):
        rooms = ChatRoom.objects.filter(text_channel_id__isnull=False).exclude(
            text_channel_id=""
        )
        if hunt:
            rooms = rooms.filter(puzzle__hunt__slug=hunt)
        created = failed = skipped = 0
        for room in rooms.select_related("puzzle"):
            if room.webhook_id and room.webhook_token:
                skipped += 1
                continue
            room.webhook_id = None
            webhook_id, _ = room.ensure_webhook()
            if webhook_id:
                created += 1
            else:
                failed += 1
                self.stderr.write(f"Couldn't create a webhook for {room.name}")
        self.stdout.write(
            f"Webhooks created: {created}, already present: {skipped}, "
            f"failed: {failed}"
        )
