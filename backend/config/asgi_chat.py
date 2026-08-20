"""R1 Chat ASGI composition root.

The first slice uses the project settings but exposes a separately addressable
ASGI application/process. Provider and legacy orchestration modules are not
imported by the ``ai_chat`` URL surface.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings_chat")

application = get_asgi_application()
