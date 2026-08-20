from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path("/home/ubuntu/tradingweb_smoke/backend")
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from clawdata.queries import fetch_adjustment_status

for ticker in ["FPT", "SSI", "VNX"]:
    print(json.dumps(fetch_adjustment_status(ticker), default=str, ensure_ascii=False))
