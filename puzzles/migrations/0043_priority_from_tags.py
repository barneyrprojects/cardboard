"""Turns the old "High priority" / "Low priority" tags into Puzzle.priority.

The tags themselves are left in place: they're harmless, and removing them
would lose information if this migration is ever reversed.
"""

from django.db import migrations

HIGH_PRIORITY_TAG = "High priority"
LOW_PRIORITY_TAG = "Low priority"
LOW, MEDIUM, HIGH = 1, 2, 3


def tags_to_priority(apps, schema_editor):
    Puzzle = apps.get_model("puzzles", "Puzzle")
    # _base_manager includes soft-deleted puzzles.
    puzzles = Puzzle._base_manager.all()
    # Low first, so a puzzle somehow tagged with both ends up High.
    puzzles.filter(tags__name__iexact=LOW_PRIORITY_TAG).update(priority=LOW)
    puzzles.filter(tags__name__iexact=HIGH_PRIORITY_TAG).update(priority=HIGH)


def priority_to_tags(apps, schema_editor):
    """Reverse: re-tag High/Urgent and Low puzzles, then reset the field."""
    Puzzle = apps.get_model("puzzles", "Puzzle")
    PuzzleTag = apps.get_model("puzzles", "PuzzleTag")
    for puzzle in Puzzle._base_manager.exclude(priority=MEDIUM):
        name = LOW_PRIORITY_TAG if puzzle.priority == LOW else HIGH_PRIORITY_TAG
        tag = PuzzleTag.objects.filter(
            hunt_id=puzzle.hunt_id, name__iexact=name
        ).first()
        if tag is not None:
            puzzle.tags.add(tag)
    Puzzle._base_manager.update(priority=MEDIUM)


class Migration(migrations.Migration):

    dependencies = [
        ("puzzles", "0042_priority_and_new_status"),
    ]

    operations = [
        migrations.RunPython(tags_to_priority, priority_to_tags),
    ]
