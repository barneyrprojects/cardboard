"""Who is using the Redis connections: CLIENT LIST, grouped by client name.

Every Redis client Cardboard opens is named "cb:<process>:<part>" (see
"Redis connection budget" in settings.py), e.g. "cb:web.1:channels". On
Heroku:

    heroku run python manage.py redis_connection_report

The report's own connection is left out of the counts.
"""

from collections import Counter, defaultdict

import redis
from django.conf import settings
from django.core.management.base import BaseCommand

UNNAMED = "(unnamed)"


def process_of(name):
    """ "cb:web.1:cache" -> "web.1"; anything else as it is."""
    parts = name.split(":")
    if len(parts) >= 3 and parts[0] == "cb":
        return parts[1]
    return name


def summarize(clients, own_name=None):
    """(total, {process: count}, {name: [client, ...]}) for CLIENT LIST rows."""
    clients = [c for c in clients if not own_name or c.get("name") != own_name]
    by_name = defaultdict(list)
    for client in clients:
        by_name[client.get("name") or UNNAMED].append(client)
    by_process = Counter()
    for name, conns in by_name.items():
        by_process[process_of(name)] += len(conns)
    return len(clients), by_process, by_name


class Command(BaseCommand):
    help = "Lists Redis connections grouped by which Cardboard process holds them."

    def add_arguments(self, parser):
        parser.add_argument(
            "--details",
            action="store_true",
            help="Also list each connection's address, idle time and last command.",
        )

    def connect(self):
        own_name = f"{settings.REDIS_CLIENT_NAME_PREFIX}:report"
        kwargs = {
            "client_name": own_name,
            "socket_connect_timeout": 10,
            "socket_timeout": 10,
        }
        if settings.REDIS_URL.startswith("rediss"):
            kwargs["ssl_cert_reqs"] = None
        return redis.Redis.from_url(settings.REDIS_URL, **kwargs), own_name

    def handle(self, *args, **options):
        client, own_name = self.connect()
        try:
            rows = client.client_list()
            try:
                limit = int(client.config_get("maxclients")["maxclients"])
            except Exception:
                limit = None  # Heroku Redis doesn't allow CONFIG.
        finally:
            client.close()

        total, by_process, by_name = summarize(rows, own_name)
        limit_text = f" of {limit} allowed" if limit else ""
        self.stdout.write(
            f"{total} Redis connections{limit_text} (not counting this one)"
        )

        self.stdout.write("\nBy process:")
        for process, count in sorted(
            by_process.items(), key=lambda kv: (-kv[1], kv[0])
        ):
            self.stdout.write(f"  {count:>4}  {process}")

        self.stdout.write("\nBy client name (last command of each):")
        for name, conns in sorted(by_name.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            commands = Counter(c.get("cmd", "?") for c in conns)
            summary = ", ".join(f"{cmd} x{n}" for cmd, n in commands.most_common())
            self.stdout.write(f"  {len(conns):>4}  {name}  ({summary})")
            if options["details"]:
                for c in conns:
                    self.stdout.write(
                        f"          {c.get('addr', '?')} idle={c.get('idle', '?')}s "
                        f"age={c.get('age', '?')}s cmd={c.get('cmd', '?')}"
                    )

        if UNNAMED in by_name:
            self.stdout.write(
                f"\n{UNNAMED}: clients that didn't set a name, such as code from "
                "before named connections, redis-cli, or another app sharing "
                "this Redis."
            )
