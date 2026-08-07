"""
ASGI config for college_management_system project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/3.1/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'college_management_system.settings')

# Must run (and trigger django.setup()) before importing anything that
# touches models/apps -- main_app.routing -> consumers -> channels below.
django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

import main_app.routing  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    # AllowedHostsOriginValidator rejects WebSocket handshakes whose Origin
    # header isn't in ALLOWED_HOSTS, same cross-site protection browsers
    # give HTTP requests for free but WebSockets don't get automatically.
    # AuthMiddlewareStack populates scope["user"] from the same session
    # cookie/session middleware the rest of the app already uses.
    "websocket": AllowedHostsOriginValidator(
        AuthMiddlewareStack(
            URLRouter(main_app.routing.websocket_urlpatterns)
        )
    ),
})
