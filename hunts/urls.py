from django.urls import path

from . import views

app_name = "hunts"
urlpatterns = [
    path("", views.index, name="index"),
    path("<slug:hunt_slug>/", views.ReactHuntView.as_view(), name="all_puzzles_react"),
    path(
        "<slug:hunt_slug>/puzzles/<int:puzzle_pk>/",
        views.ReactPuzzleView.as_view(),
        name="puzzle_page",
    ),
    path("<slug:hunt_slug>/edit", views.edit, name="edit"),
    path("<slug:hunt_slug>/stats", views.stats, name="stats"),
    path("<slug:hunt_slug>/sync", views.sync, name="sync"),
    path(
        "<slug:hunt_slug>/sync-voice-rooms",
        views.sync_voice_rooms,
        name="sync_voice_rooms",
    ),
    path("<slug:hunt_slug>/drive", views.redirect_to_drive, name="drive"),
]
