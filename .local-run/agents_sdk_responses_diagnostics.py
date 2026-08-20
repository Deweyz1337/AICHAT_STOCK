"""Targeted, redacted diagnostics for failed Responses matrix rows."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from agents import Agent, ModelSettings, OpenAIResponsesModel, Runner, set_tracing_disabled
from openai import AsyncOpenAI

from aiagents.chat_llm import resolve_api_key
from aiagents.models import AiModelProfile


logging.disable(logging.CRITICAL)
set_tracing_disabled(True)

KEYS = ("free-1", "premium-grok-4-5")
MARKER = "SAFE_DIAGNOSTIC_MARKER_128A"


def _status(exc: BaseException) -> int | None:
    current: Any = exc
    for _ in range(6):
        value = getattr(current, "status_code", None)
        if isinstance(value, int):
            return value
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
        if current is None:
            break
    return None


def _sanitize(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"https?://[^\s'\"]+", "[URL_REDACTED]", text, flags=re.I)
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", text)
    text = re.sub(r"(?i)(api[_-]?key\s*[:=]\s*)[^,}\s]+", r"\1[REDACTED]", text)
    return text[:500]


def _diagnostic(exc: BaseException) -> dict[str, Any]:
    row: dict[str, Any] = {"error_type": type(exc).__name__, "http_status": _status(exc)}
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            row["validation"] = [
                {
                    "type": str(item.get("type")),
                    "loc": [str(part) for part in item.get("loc", ())],
                }
                for item in errors(include_input=False, include_url=False)[:12]
            ]
        except Exception:
            pass
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error") if isinstance(body.get("error"), dict) else body
        row["body_keys"] = sorted(str(key) for key in body.keys())
        row["provider_error"] = {
            key: _sanitize(error.get(key))
            for key in ("type", "code", "param", "message")
            if error.get(key) is not None
        }
    return row


async def main() -> None:
    api_key = resolve_api_key()

    def load() -> dict[str, AiModelProfile]:
        return {p.key: p for p in AiModelProfile.objects.filter(key__in=KEYS, is_active=True)}

    profiles = await asyncio.to_thread(load)
    rows: list[dict[str, Any]] = []
    for key in KEYS:
        profile = profiles[key]
        client = AsyncOpenAI(
            api_key=api_key,
            base_url=profile.backend_url.rstrip("/"),
            timeout=60,
            max_retries=0,
        )
        try:
            agent = Agent(
                name="safe targeted responses diagnostic",
                instructions="Return the exact synthetic marker requested and nothing else.",
                model=OpenAIResponsesModel(
                    model=profile.quick_think_llm,
                    openai_client=client,
                ),
                model_settings=ModelSettings(temperature=0, max_tokens=96),
            )
            result = await Runner.run(agent, f"Return exactly: {MARKER}", max_turns=1)
            rows.append({"profile": key, "unexpected_success": MARKER in str(result.final_output or "")})
        except Exception as exc:
            rows.append({"profile": key, **_diagnostic(exc)})
        finally:
            await client.close()
    print(json.dumps({"diagnostics": rows}, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(main())
