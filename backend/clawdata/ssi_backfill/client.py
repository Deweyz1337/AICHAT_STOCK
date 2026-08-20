from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


class SSIRequestError(RuntimeError):
    def __init__(self, kind: str, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


@dataclass(frozen=True)
class SSIResponse:
    payload: dict[str, Any]
    status_code: int
    elapsed_ms: float


def build_threaded_connector(concurrency: int) -> aiohttp.TCPConnector:
    resolver = aiohttp.resolver.ThreadedResolver()
    return aiohttp.TCPConnector(
        resolver=resolver,
        limit=concurrency,
        limit_per_host=concurrency,
        ttl_dns_cache=300,
        use_dns_cache=True,
    )


def day_start_ts(value: date) -> int:
    return int(datetime.combine(value, time.min, tzinfo=VN_TZ).timestamp())


def day_end_ts(value: date) -> int:
    return int(datetime.combine(value, time.max, tzinfo=VN_TZ).timestamp())


def format_vn_date(value: date) -> str:
    return value.strftime("%d/%m/%Y")


class SSIBackfillClient:
    BASE_URL = "https://iboard-api.ssi.com.vn"

    def __init__(
        self,
        *,
        concurrency: int = 5,
        max_retries: int = 4,
        timeout_total: int = 45,
        timeout_connect: int = 10,
        timeout_sock_read: int = 30,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        self.concurrency = concurrency
        self.max_retries = max_retries
        self.timeout = aiohttp.ClientTimeout(
            total=timeout_total,
            connect=timeout_connect,
            sock_read=timeout_sock_read,
        )
        self.connector = build_threaded_connector(concurrency)
        self.session: aiohttp.ClientSession | None = None
        self.semaphore = asyncio.Semaphore(concurrency)

    async def __aenter__(self) -> "SSIBackfillClient":
        self.session = aiohttp.ClientSession(connector=self.connector, headers=self.headers())
        return self

    async def __aexit__(self, *_args: Any) -> None:
        if self.session is not None:
            await self.session.close()

    @staticmethod
    def headers() -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
            "Origin": "https://iboard.ssi.com.vn",
            "Referer": "https://iboard.ssi.com.vn/",
            "User-Agent": "Mozilla/5.0 (compatible; TRADINGWEBBackfill/1.0)",
        }

    async def get_history(self, symbol: str, from_date: date, to_date: date) -> SSIResponse:
        return await self._get(
            "/statistics/charts/history",
            {
                "resolution": "1D",
                "symbol": symbol.upper(),
                "from": day_start_ts(from_date),
                "to": day_end_ts(to_date),
            },
        )

    async def get_corporate_actions(self, symbol: str, from_date: date, to_date: date, page: int = 1, page_size: int = 100) -> SSIResponse:
        return await self._get(
            "/statistics/company/ssmi/corporate-actions",
            {
                "fromDate": format_vn_date(from_date),
                "toDate": format_vn_date(to_date),
                "page": page,
                "pageSize": page_size,
                "symbol": symbol.upper(),
                "eventCode": "DIV,ISS,AIS,TS,AGME,EGME,BOME,KQQY,KQCT,DD",
                "dateType": "ExrightDate",
                "orderBy": "ExrightDate",
                "order": "asc",
                "language": "vn",
            },
        )

    async def _get(self, path: str, params: dict[str, Any]) -> SSIResponse:
        if self.session is None:
            raise RuntimeError("SSIBackfillClient must be used as an async context manager")
        url = f"{self.BASE_URL}{path}"
        last_error: SSIRequestError | None = None
        async with self.semaphore:
            for attempt in range(1, self.max_retries + 1):
                started = asyncio.get_running_loop().time()
                try:
                    async with self.session.get(url, params=params, timeout=self.timeout) as response:
                        elapsed_ms = (asyncio.get_running_loop().time() - started) * 1000
                        if response.status == 200:
                            payload = await response.json(content_type=None)
                            if not isinstance(payload, dict):
                                raise SSIRequestError("provider_shape_changed", "SSI response is not a JSON object", status_code=response.status)
                            return SSIResponse(payload=payload, status_code=response.status, elapsed_ms=elapsed_ms)
                        kind = _http_error_kind(response.status)
                        last_error = SSIRequestError(kind, f"SSI {response.status} for {path}", status_code=response.status)
                        if kind in {"http_429", "http_5xx", "http_403"} and attempt < self.max_retries:
                            await asyncio.sleep(_retry_delay(attempt, kind))
                            continue
                        raise last_error
                except asyncio.TimeoutError:
                    last_error = SSIRequestError("timeout", f"SSI timeout for {path}")
                except aiohttp.ClientConnectorError as exc:
                    last_error = SSIRequestError("dns_error", f"SSI connector error for {path}: {exc}")
                except aiohttp.ClientError as exc:
                    last_error = SSIRequestError("client_error", f"SSI client error for {path}: {exc}")

                if attempt < self.max_retries:
                    await asyncio.sleep(_retry_delay(attempt, last_error.kind if last_error else "client_error"))
                    continue
                if last_error:
                    raise last_error

        raise SSIRequestError("client_error", f"SSI request failed for {path}")


def _http_error_kind(status_code: int) -> str:
    if status_code == 403:
        return "http_403"
    if status_code == 429:
        return "http_429"
    if status_code >= 500:
        return "http_5xx"
    return f"http_{status_code}"


def _retry_delay(attempt: int, kind: str) -> float:
    base = 5 if kind == "http_429" else 2
    return min(base * (2 ** (attempt - 1)), 30) + random.uniform(0, 1.5)
