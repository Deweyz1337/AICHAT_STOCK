"""Probe autonomous tool selection without keyword/regex routing."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from agents import (
    Agent,
    ModelSettings,
    OpenAIChatCompletionsModel,
    Runner,
    function_tool,
    set_tracing_disabled,
)
from openai import AsyncOpenAI

from aiagents.chat_llm import resolve_api_key
from aiagents.models import AiModelProfile


logging.disable(logging.CRITICAL)
set_tracing_disabled(True)
calls: list[str] = []


@function_tool
def get_company_profile(ticker: str) -> str:
    """Read stable company identity and listing metadata from the CLAW database."""

    calls.append("get_company_profile")
    return json.dumps({"ticker": ticker, "company": "probe-company"})


@function_tool
def get_factor_ic_stock_snapshot(ticker: str) -> str:
    """Read the latest cross-sectional Factor IC P20 rank for a VN100 ticker."""

    calls.append("get_factor_ic_stock_snapshot")
    return json.dumps({"ticker": ticker, "rank": 12, "horizon": 20, "as_of": "2026-07-09"})


@function_tool
def search_web_news(query: str) -> str:
    """Search recent public news, catalysts, industry context, and company events."""

    calls.append("search_web_news")
    return json.dumps(
        {
            "ok": True,
            "query": query,
            "as_of": "2026-07-10",
            "results": [
                {
                    "title": "SSI probe news",
                    "published_at": "2026-07-10",
                    "url": "https://example.invalid/ssi-probe",
                    "summary": "A complete synthetic result for tool-loop compatibility testing.",
                }
            ],
        }
    )


CASES = (
    (
        "factor_ic",
        "Hãy kiểm tra xếp hạng Factor IC P20 mới nhất của SSI.",
        ["get_factor_ic_stock_snapshot"],
    ),
    (
        "recent_news",
        "Tìm tin tức mới nhất về SSI hôm nay.",
        ["search_web_news"],
    ),
    (
        "general_knowledge",
        "Giải thích khái niệm P/E là gì; đây là câu hỏi khái niệm, không cần số liệu hiện tại.",
        [],
    ),
)


def _status_code(exc: BaseException) -> int | None:
    current: Any = exc
    for _ in range(4):
        value = getattr(current, "status_code", None)
        if isinstance(value, int):
            return value
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
        if current is None:
            break
    return None


async def run_profile(profile: AiModelProfile, api_key: str) -> dict[str, Any]:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=profile.backend_url.rstrip("/"),
        timeout=45.0,
        max_retries=0,
    )
    model = OpenAIChatCompletionsModel(
        model=profile.quick_think_llm,
        openai_client=client,
        buffer_streamed_tool_calls=True,
    )
    agent = Agent(
        name="TRADINGWEB VN equity chat selection probe",
        instructions=(
            "Answer VN equity questions. Choose only the tools needed for the question. "
            "Use Factor IC tool for Factor IC rank, web search for recent news/catalysts, "
            "and no tool for stable definitions or general knowledge. Do not call unrelated tools. "
            "Call each tool at most once per user turn. After a successful tool result, synthesize "
            "the final answer instead of calling the same tool again."
        ),
        model=model,
        tools=[get_company_profile, get_factor_ic_stock_snapshot, search_web_news],
        model_settings=ModelSettings(
            tool_choice="auto",
            parallel_tool_calls=False,
            temperature=0,
            max_tokens=800,
        ),
        reset_tool_choice=True,
    )
    results: list[dict[str, Any]] = []
    try:
        for case_name, prompt, expected in CASES:
            calls.clear()
            started = time.perf_counter()
            try:
                result = await Runner.run(agent, prompt, max_turns=3)
                results.append(
                    {
                        "case": case_name,
                        "ok": calls == expected and bool(str(result.final_output or "").strip()),
                        "selected": list(calls),
                        "expected": expected,
                        "elapsed_ms": int((time.perf_counter() - started) * 1000),
                        "sdk_requests": int(getattr(result.context_wrapper.usage, "requests", 0) or 0),
                    }
                )
            except Exception as exc:
                results.append(
                    {
                        "case": case_name,
                        "ok": False,
                        "selected": list(calls),
                        "expected": expected,
                        "elapsed_ms": int((time.perf_counter() - started) * 1000),
                        "error_type": type(exc).__name__,
                        "http_status": _status_code(exc),
                    }
                )
    finally:
        await client.close()
    return {"ok": all(row["ok"] for row in results), "cases": results}


async def main() -> None:
    api_key = resolve_api_key()

    def _load() -> dict[str, AiModelProfile]:
        return {
            profile.key: profile
            for profile in AiModelProfile.objects.filter(
                key__in=("free-1", "premium-grok-4-5"),
                is_active=True,
            )
        }

    profiles = await asyncio.to_thread(_load)
    output = []
    for key in ("free-1", "premium-grok-4-5"):
        profile = profiles.get(key)
        if profile is None:
            output.append({"profile": key, "configured": False})
            continue
        output.append(
            {
                "profile": key,
                "model": profile.quick_think_llm,
                "selection": await run_profile(profile, api_key),
            }
        )
    print(json.dumps({"agents_sdk": "0.18.1", "results": output}, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(main())
