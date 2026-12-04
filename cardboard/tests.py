from django.test import TestCase
from django.urls import reverse
from guardian.shortcuts import assign_perm

from accounts.models import Puzzler
from cardboard import views
from hunts.models import Hunt


class TestHomePage(TestCase):
    def setUp(self):
        self._user = Puzzler.objects.create_user(
            username="test", email="test@ing.com", password="testingpwd"
        )

        self._test_hunt = Hunt.objects.create(name="hunt1", url="hunt1.com")
        assign_perm("hunt_admin", self._user, self._test_hunt)
        assign_perm("hunt_access", self._user, self._test_hunt)

    def tearDown(self):
        self._test_hunt.delete()
        self._user.delete()

    def testLoggedOutHomePage(self):
        response = self.client.get("/")
        self.assertEqual(response.resolver_match.func, views.home)
        self.assertTemplateUsed(response, "home.html")

    def testLoggedInHomePages(self):
        self.client.login(username="test", password="testingpwd")
        response = self.client.get("/")
        self.assertRedirects(response, "/hunts/")

        Puzzler.objects.filter(pk=self._user.pk).update(
            last_accessed_hunt=self._test_hunt
        )
        response = self.client.get("/")
        self.assertRedirects(response, "/hunts/hunt1/")

    def testLoggedOutToolsPage(self):
        response = self.client.get("/tools")
        self.assertRedirects(response, "/?next=/tools")

    def testLoggedInToolsPage(self):
        self.client.login(username="test", password="testingpwd")
        response = self.client.get("/tools")
        self.assertTemplateUsed(response, "tools.html")


class TestLogout(TestCase):
    def setUp(self):
        self._user = Puzzler.objects.create_user(
            username="test", email="test@ing.com", password="testingpwd"
        )

    def tearDown(self):
        self._user.delete()

    def testLogoutRejectsGet(self):
        # Django 5.0 dropped GET support from LogoutView; a GET must not log
        # the user out, and must not 500.
        self.client.login(username="test", password="testingpwd")
        response = self.client.get(reverse("logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def testLogoutAcceptsPost(self):
        self.client.login(username="test", password="testingpwd")
        response = self.client.post(reverse("logout"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def testNavLogoutIsAPostForm(self):
        # Guards against the nav reverting to a plain <a href>, which renders
        # a 405 page on every click.
        self.client.login(username="test", password="testingpwd")
        response = self.client.get("/tools")
        self.assertContains(response, 'action="%s"' % reverse("logout"))
        self.assertNotContains(response, 'href="%s"' % reverse("logout"))


class TestDatabaseConnections(TestCase):
    """Heroku Postgres allows ~20 connections per role (see settings.py)."""

    def test_not_persistent_and_named(self):
        from django.conf import settings

        db = settings.DATABASES["default"]
        self.assertEqual(db["CONN_MAX_AGE"], 0)
        self.assertTrue(db["CONN_HEALTH_CHECKS"])
        self.assertEqual(
            db["OPTIONS"]["application_name"], f"cb:{settings.PROCESS_NAME}"
        )

    def test_request_thread_closes_its_connection(self):
        # Under ASGI each request's sync code runs on its own thread. With
        # persistent connections every such thread kept one open; now the end
        # of the request closes it.
        import threading

        from django.core import signals
        from django.db import connection

        state = {}

        def request_on_a_thread():
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            state["open_during"] = connection.connection is not None
            signals.request_finished.send(sender=self.__class__)
            state["open_after"] = connection.connection is not None

        thread = threading.Thread(target=request_on_a_thread)
        thread.start()
        thread.join()
        self.assertTrue(state["open_during"])
        self.assertFalse(state["open_after"])

    def test_report_runs(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("db_connection_report", stdout=out)
        self.assertIn("database connections", out.getvalue())


class TestRedisConnectionBudget(TestCase):
    """Every Redis client is capped and named (see settings.py)."""

    def test_clients_are_named_and_capped(self):
        from django.conf import settings

        prefix = settings.REDIS_CLIENT_NAME_PREFIX
        self.assertTrue(prefix.startswith("cb:"))
        cache_options = settings.CACHES["default"]["OPTIONS"]
        self.assertEqual(cache_options["client_name"], f"{prefix}:cache")
        self.assertEqual(
            cache_options["pool_class"],
            "cardboard.redis_pools.SharedBlockingConnectionPool",
        )
        self.assertEqual(cache_options["max_connections"], 1)
        self.assertEqual(
            settings.CELERY_BROKER_TRANSPORT_OPTIONS["client_name"], f"{prefix}:celery"
        )
        [host] = settings.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"]
        self.assertEqual(host["client_name"], f"{prefix}:channels")
        self.assertNotIn("socket_timeout", host)  # the subscriber waits on reads
        self.assertEqual(settings.CELERY_WORKER_CONCURRENCY, 2)
        self.assertFalse(settings.CELERY_WORKER_ENABLE_REMOTE_CONTROL)
        self.assertEqual(settings.CELERY_BROKER_POOL_LIMIT, 1)

    def test_cache_backends_in_every_thread_share_one_pool(self):
        # Django makes a cache backend per thread; they must not each open
        # their own connections.
        import threading

        from django.core.cache import caches

        pools = []

        def use_cache():
            cache = caches["default"]
            cache.get("pool-sharing-test")
            pools.append(cache._cache._get_connection_pool(write=True))

        threads = [threading.Thread(target=use_cache) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        use_cache()
        self.assertEqual(len(pools), 5)
        self.assertEqual(len({id(p) for p in pools}), 1)
        self.assertEqual(pools[0].max_connections, 1)

    def test_summarize_groups_by_process_and_name(self):
        from hunts.management.commands.redis_connection_report import summarize

        rows = [
            {"name": "cb:web.1:cache", "cmd": "get"},
            {"name": "cb:web.1:channels", "cmd": "subscribe"},
            {"name": "cb:web.1:channels", "cmd": "publish"},
            {"name": "cb:worker.1:celery", "cmd": "brpop"},
            {"name": "", "cmd": "ping"},
            {"name": "cb:run.1:report", "cmd": "client|list"},
        ]
        total, by_process, by_name = summarize(rows, own_name="cb:run.1:report")
        self.assertEqual(total, 5)
        self.assertEqual(by_process["web.1"], 3)
        self.assertEqual(by_process["worker.1"], 1)
        self.assertEqual(len(by_name["cb:web.1:channels"]), 2)
        self.assertEqual(len(by_name["(unnamed)"]), 1)

    def test_report_against_redis_shows_named_cache_connection(self):
        # Uses the real Redis, as the realtime tests do.
        from io import StringIO

        from django.conf import settings
        from django.core.cache import cache
        from django.core.management import call_command

        cache.set("redis-report-test", 1, 5)
        out = StringIO()
        call_command("redis_connection_report", stdout=out)
        self.assertIn("Redis connections", out.getvalue())
        self.assertIn(f"{settings.REDIS_CLIENT_NAME_PREFIX}:cache", out.getvalue())


class TestTaskPriority(TestCase):
    def testHighPriorityIsConsumedFirstOnRedis(self):
        # kombu's Redis transport stores each priority in its own list and
        # polls them in priority_steps order, so the bucket a priority maps to
        # determines consumption order. Guards against the enum being flipped
        # back to RabbitMQ semantics (higher number = more urgent).
        from kombu.transport.redis import Channel

        from cardboard.settings import TaskPriority

        steps = list(Channel.priority_steps)

        def poll_position(priority):
            return steps.index(Channel.priority(Channel, priority.value))

        self.assertLess(
            poll_position(TaskPriority.HIGH), poll_position(TaskPriority.MED)
        )
        self.assertLess(
            poll_position(TaskPriority.MED), poll_position(TaskPriority.LOW)
        )
