"""
ASGI entry point: plain HTTP goes to Django as before, websockets go to the
realtime app's consumers with the user's Django session attached.

Run with uvicorn (locally, see docker-compose.yaml) or with gunicorn's
uvicorn worker (Procfile).
"""

# isort: skip_file
# (Import order matters: Django must be set up before the channels imports.)

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cardboard.settings")

# Set up Django (apps, settings) before importing anything that uses models.
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from realtime.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter(websocket_urlpatterns))
        ),
    }
)
