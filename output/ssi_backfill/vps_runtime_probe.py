from __future__ import annotations

import importlib
import sys


print(sys.version)
for name in ["django", "rest_framework", "corsheaders", "psycopg", "gunicorn"]:
    try:
        module = importlib.import_module(name)
    except Exception as exc:
        print(name, "missing", type(exc).__name__, str(exc))
    else:
        print(name, getattr(module, "__version__", "ok"))
