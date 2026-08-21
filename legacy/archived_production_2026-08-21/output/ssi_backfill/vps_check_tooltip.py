from __future__ import annotations

import os
import sys

sys.path.insert(0, "/home/ubuntu/tradingweb_smoke/backend")

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.db import connection

from clawdata.queries import _json_object


with connection.cursor() as cursor:
    cursor.execute(
        "SELECT tooltip_payload FROM tradingweb_events.company_event_timeline WHERE symbol=%s LIMIT 1",
        ["SSI"],
    )
    value = cursor.fetchone()[0]

print(type(value), repr(value)[:240])
converted = _json_object(value)
print(type(converted), converted)
