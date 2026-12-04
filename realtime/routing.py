from django.urls import path

from . import consumers

websocket_urlpatterns = [
    path("ws/puzzles/<int:puzzle_id>/", consumers.PuzzleConsumer.as_asgi()),
    path("ws/hunts/<int:hunt_id>/", consumers.HuntConsumer.as_asgi()),
]
