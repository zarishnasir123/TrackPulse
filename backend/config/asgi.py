"""
ASGI config for config project.

HTTP requests go to Django as before, and WebSocket connections go to Channels.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.production')

# This loads the apps, so it has to come before the import of anything that uses models.
django_application = get_asgi_application()

from live.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_application,
    # Browsers send the page's origin along. Pages of other sites are refused.
    "websocket": AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns)),
})
