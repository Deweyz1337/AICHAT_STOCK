from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path("/home/ubuntu/tradingweb_backfill/backend")
sys.path.insert(0, str(ROOT))

from clawdata.ssi_backfill.client import SSIBackfillClient


async def main() -> None:
    async with SSIBackfillClient(concurrency=1) as client:
        for symbol in ["A32", "AAA", "SSI"]:
            response = await client.get_corporate_actions(symbol, date(2024, 9, 23), date(2024, 9, 23))
            data = response.payload.get("data")
            print(symbol, response.status_code, type(data).__name__, json.dumps(response.payload, ensure_ascii=False)[:500])


asyncio.run(main())
