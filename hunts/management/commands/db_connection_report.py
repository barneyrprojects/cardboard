"""Who is using the database connections: pg_stat_activity, grouped.

Every database connection Cardboard opens is named "cb:<process>" (Postgres's
application_name, see DATABASES in settings.py), e.g. "cb:web.1". On Heroku:

    heroku run python manage.py db_connection_report

Counts only this app's database user, which is what Heroku's per-role limit
("too many connections for role") applies to. The report's own connection is
left out.
"""

from collections import Counter

from django.core.management.base import BaseCommand
from django.db import connection

UNNAMED = "(unnamed)"

QUERY = """
    SELECT coalesce(nullif(application_name, ''), %s), coalesce(state, '?'),
           count(*)
    FROM pg_stat_activity
    WHERE usename = current_user AND pid <> pg_backend_pid()
    GROUP BY 1, 2
"""


def role_limit(cursor):
    """The per-role connection limit, or None if unlimited or unreadable."""
    try:
        cursor.execute("SELECT rolconnlimit FROM pg_roles WHERE rolname = current_user")
        row = cursor.fetchone()
    except Exception:
        return None
    return row[0] if row and row[0] is not None and row[0] >= 0 else None


class Command(BaseCommand):
    help = "Lists database connections grouped by which Cardboard process holds them."

    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute(QUERY, [UNNAMED])
            rows = cursor.fetchall()
            limit = role_limit(cursor)

        by_name = Counter()
        states = {}
        for name, state, count in rows:
            by_name[name] += count
            states.setdefault(name, Counter())[state] += count
        total = sum(by_name.values())

        limit_text = f" of {limit} allowed" if limit else ""
        self.stdout.write(
            f"{total} database connections{limit_text} (not counting this one)"
        )
        for name, count in sorted(by_name.items(), key=lambda kv: (-kv[1], kv[0])):
            detail = ", ".join(f"{s} x{n}" for s, n in states[name].most_common())
            self.stdout.write(f"  {count:>4}  {name}  ({detail})")
        if UNNAMED in by_name:
            self.stdout.write(
                f"\n{UNNAMED}: connections that didn't set a name, such as code "
                "from before named connections, or a psql session."
            )
