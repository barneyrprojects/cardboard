from unittest.mock import patch

from django.test import TestCase
from guardian.shortcuts import assign_perm

import chat.tasks
from accounts.models import Puzzler
from chat.models import ChatRoom
from hunts.models import Hunt
from puzzles.models import Puzzle

from .models import Answer


class TestAnswers(TestCase):
    def setUp(self):
        self._user = Puzzler.objects.create_user(
            username="test", email="test@ing.com", password="testingpwd"
        )
        self.client.login(username="test", password="testingpwd")

        self._test_hunt = Hunt.objects.create(name="fake hunt", url="google.com")
        assign_perm("hunt_admin", self._user, self._test_hunt)
        assign_perm("hunt_access", self._user, self._test_hunt)

        self._puzzle = Puzzle.objects.create(
            name="test",
            hunt=self._test_hunt,
            url="fake_url.com",
            sheet="fakesheet.com",
            is_meta=False,
        )

    def tearDown(self):
        self._puzzle.delete()
        self._test_hunt.delete()
        self._user.delete()

    def test_answer_queue_page(self):
        response = self.client.get("/answers/queue/" + str(self._test_hunt.slug))
        self.assertEqual(response.status_code, 200)

    def test_answer_from_cardboard(self):
        self.assertEqual(list(self._puzzle.guesses.all()), [])
        self.assertEqual(self._puzzle.status, Puzzle.NEW)

        guess = "a!@#1$%^&*() b  \t C \n d[2]{}\\'\"/?<>,. e~`"
        self.client.post(
            "/api/v1/puzzles/{}/answers".format(self._puzzle.pk),
            {"text": guess},
        )

        sanitized = "A!@#1$%^&*()BCD[2]{}\\'\"/?<>,.E~`"
        self.assertEqual([a.text for a in self._puzzle.guesses.all()], [sanitized])
        self._puzzle.refresh_from_db()
        # By default, answer_queue_enabled is false. In such a case, submitting
        # an answer will change the status to SOLVED.
        self.assertEqual(self._puzzle.status, Puzzle.SOLVED)

    def test_answer_queue_status(self):
        guess = Answer.objects.create(puzzle=self._puzzle, text="guess")
        self.assertEqual(guess.status, Answer.NEW)

        self.client.post(
            "/answers/queue/{}/{}".format(self._test_hunt.slug, guess.pk),
            {"status": Answer.SUBMITTED},
        )
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.PENDING)

        self.client.post(
            "/answers/queue/{}/{}".format(self._test_hunt.slug, guess.pk),
            {"status": Answer.PARTIAL},
        )
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVING)

        note = "test puzzle note"
        self.client.post("/answers/update_note/{}".format(guess.pk), {"text": note})
        guess.refresh_from_db()
        self.assertEqual(guess.response, note)

        self.client.post(
            "/answers/queue/{}/{}".format(self._test_hunt.slug, guess.pk),
            {"status": Answer.INCORRECT},
        )
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVING)

        self.client.post(
            "/answers/queue/{}/{}".format(self._test_hunt.slug, guess.pk),
            {"status": Answer.CORRECT},
        )
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVED)
        self.assertEqual(self._puzzle.answer, guess.text)

        self.client.post(
            "/answers/queue/{}/{}".format(self._test_hunt.slug, guess.pk),
            {"status": Answer.INCORRECT},
        )
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVING)
        self.assertEqual(self._puzzle.answer, "")

    def test_deleting_puzzle(self):
        deleted_puzzle = Puzzle.objects.create(
            name="delete",
            hunt=self._test_hunt,
            url="delete.com",
            sheet="delete.com",
            is_meta=False,
        )
        guess = Answer.objects.create(puzzle=deleted_puzzle, text="guess")
        self.assertEqual(Answer.objects.filter(pk=guess.pk).exists(), True)
        deleted_puzzle.delete()
        self.assertEqual(Answer.objects.filter(pk=guess.pk).exists(), False)

    def test_multiple_answers(self):
        guess1 = Answer.objects.create(puzzle=self._puzzle, text="guess1")
        guess2 = Answer.objects.create(puzzle=self._puzzle, text="guess2")

        guess1.set_status(Answer.CORRECT)
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVED)
        self.assertEqual(self._puzzle.answer, guess1.text)

        # this should not affect puzzle status if it is already solved
        guess2.set_status(Answer.INCORRECT)
        self._puzzle.refresh_from_db()
        self.assertEqual(self._puzzle.status, Puzzle.SOLVED)
        self.assertEqual(self._puzzle.answer, guess1.text)


class TestAnswerQueueEndToEnd(TestCase):
    """Submit on the puzzle page -> waits in the queue -> marked there."""

    def setUp(self):
        self.user = Puzzler.objects.create_user(username="q", password="pw")
        self.client.login(username="q", password="pw")
        self.hunt = Hunt.objects.create(name="queue hunt", url="queue.test")
        assign_perm("hunt_access", self.user, self.hunt)
        self.hunt.settings.answer_queue_enabled = True
        self.hunt.settings.save()
        self.room = ChatRoom.objects.create(
            name="Grid", service="FAKE", text_channel_id="123"
        )
        self.puzzle = Puzzle.objects.create(
            name="Grid",
            hunt=self.hunt,
            url="https://queue.test/grid",
            chat_room=self.room,
        )

    def submit(self, text):
        return self.client.post(
            f"/api/v1/puzzles/{self.puzzle.pk}/answers", {"text": text}
        )

    def mark(self, answer, status):
        return self.client.post(
            f"/answers/queue/{self.hunt.slug}/{answer.pk}", {"status": status}
        )

    def queue_count(self):
        response = self.client.get(f"/api/v1/hunts/{self.hunt.pk}/answer_queue")
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_submitted_answer_waits_in_the_queue(self):
        self.assertEqual(self.submit("tomato").status_code, 200)
        [answer] = Answer.objects.filter(puzzle=self.puzzle)
        self.assertEqual((answer.text, answer.status), ("TOMATO", Answer.NEW))
        self.puzzle.refresh_from_db()
        self.assertEqual(self.puzzle.status, Puzzle.PENDING)
        self.assertEqual(self.puzzle.answer, "")

        rows = self.client.get(f"/answers/queue/{self.hunt.slug}/answers").json()
        [row] = rows["data"]
        self.assertEqual((row[4], row[5], row[8]), ("TOMATO", "NEW", self.puzzle.pk))
        self.assertEqual(
            self.queue_count(),
            {"enabled": True, "pending": 1, "url": f"/answers/queue/{self.hunt.slug}"},
        )

    def test_mark_correct_solves_and_announces(self):
        self.submit("tomato")
        answer = Answer.objects.get(puzzle=self.puzzle)
        with (
            patch.object(chat.tasks.handle_puzzle_solved, "delay") as solved,
            patch.object(chat.tasks.cleanup_puzzle_channels, "apply_async"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.assertEqual(self.mark(answer, Answer.CORRECT).status_code, 200)
        self.puzzle.refresh_from_db()
        self.assertEqual(
            (self.puzzle.status, self.puzzle.answer), (Puzzle.SOLVED, "TOMATO")
        )
        solved.assert_called_once_with(self.puzzle.pk, "TOMATO")
        self.assertEqual(self.queue_count()["pending"], 0)

        # Taken back: unsolved again, and Discord hears about it.
        with (
            patch.object(chat.tasks.handle_puzzle_unsolved, "delay") as unsolved,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.mark(answer, Answer.INCORRECT)
        self.puzzle.refresh_from_db()
        self.assertEqual(self.puzzle.status, Puzzle.SOLVING)
        unsolved.assert_called_once_with(self.puzzle.pk)

    def test_mark_incorrect_keeps_pending_while_others_wait(self):
        self.submit("tomato")
        self.submit("potato")
        first, second = Answer.objects.filter(puzzle=self.puzzle).order_by("pk")
        with patch.object(chat.tasks.handle_puzzle_solved, "delay") as solved:
            self.mark(first, Answer.INCORRECT)
        self.puzzle.refresh_from_db()
        self.assertEqual(self.puzzle.status, Puzzle.PENDING)
        self.assertEqual(self.queue_count()["pending"], 1)
        self.mark(second, Answer.INCORRECT)
        self.puzzle.refresh_from_db()
        self.assertEqual(self.puzzle.status, Puzzle.SOLVING)
        solved.assert_not_called()

    def test_queue_off_reports_disabled(self):
        self.hunt.settings.answer_queue_enabled = False
        self.hunt.settings.save()
        self.assertEqual(self.queue_count()["enabled"], False)

    def test_queue_needs_hunt_access(self):
        outsider = Puzzler.objects.create_user(username="out", password="pw")
        self.client.force_login(outsider)
        response = self.client.get(f"/api/v1/hunts/{self.hunt.pk}/answer_queue")
        self.assertEqual(response.status_code, 403)
