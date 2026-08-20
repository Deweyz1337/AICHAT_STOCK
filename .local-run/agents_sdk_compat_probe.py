"""Safe compatibility probe for OpenAI Agents SDK against active chat profiles.

The probe never prints endpoint URLs, API keys, provider response bodies, prompts,
or final model text. It verifies only whether the SDK can complete a local
function-tool loop and its streamed equivalent for each active model profile.
"""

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

PROBE_MARKER = "TRADINGWEB_AGENT_TOOL_OK_7F3A"
PROFILE_KEYS = ("free-1", "premium-grok-4-5", "premium-gpt-5-5")
tool_calls: list[str] = []


@function_tool
def get_compatibility_marker(probe_id: str) -> str:
    """Return a deterministic marker for an SDK compatibility test.

    Args:
        probe_id: The exact probe identifier supplied in the user request.
    """

    tool_calls.append(str(probe_id))
    return json.dumps(
        {"ok": True, "probe_id": str(probe_id), "marker": PROBE_MARKER},
        separators=(",", ":"),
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


def _safe_error(exc: BaseException) -> dict[str, Any]:
    return {
        "error_type": type(exc).__name__,
        "http_status": _status_code(exc),
    }


def _build_agent(profile: AiModelProfile, api_key: str) -> tuple[Agent, AsyncOpenAI]:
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
        name="TRADINGWEB compatibility probe",
        instructions=(
            "Call get_compatibility_marker exactly once using probe_id='sdk-probe'. "
            "After the tool returns, reply with only the marker value from the tool result."
        ),
        model=model,
        tools=[get_compatibility_marker],
        model_settings=ModelSettings(
            tool_choice="auto",
            parallel_tool_calls=False,
            temperature=0,
            max_tokens=160,
        ),
        reset_tool_choice=True,
    )
    return agent, client


async def _probe_non_stream(profile: AiModelProfile, api_key: str) -> dict[str, Any]:
    tool_calls.clear()
    agent, client = _build_agent(profile, api_key)
    started = time.perf_counter()
    try:
        result = await Runner.run(agent, "Run the compatibility probe now.", max_turns=3)
        final_output = str(result.final_output or "")
        return {
            "ok": tool_calls == ["sdk-probe"] and PROBE_MARKER in final_output,
            "tool_called": tool_calls == ["sdk-probe"],
            "final_marker_seen": PROBE_MARKER in final_output,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "sdk_requests": int(getattr(result.context_wrapper.usage, "requests", 0) or 0),
        }
    except Exception as exc:
        return {
            "ok": False,
            "tool_called": tool_calls == ["sdk-probe"],
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            **_safe_error(exc),
        }
    finally:
        await client.close()


async def _probe_stream(profile: AiModelProfile, api_key: str) -> dict[str, Any]:
    tool_calls.clear()
    agent, client = _build_agent(profile, api_key)
    started = time.perf_counter()
    event_count = 0
    try:
        result = Runner.run_streamed(agent, "Run the streamed compatibility probe now.", max_turns=3)
        async for _event in result.stream_events():
            event_count += 1
        final_output = str(result.final_output or "")
        return {
            "ok": tool_calls == ["sdk-probe"] and PROBE_MARKER in final_output,
            "tool_called": tool_calls == ["sdk-probe"],
            "final_marker_seen": PROBE_MARKER in final_output,
            "stream_events": event_count,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "sdk_requests": int(getattr(result.context_wrapper.usage, "requests", 0) or 0),
        }
    except Exception as exc:
        return {
            "ok": False,
            "tool_called": tool_calls == ["sdk-probe"],
            "stream_events": event_count,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            **_safe_error(exc),
        }
    finally:
        await client.close()


async def main() -> None:
    api_key = resolve_api_key()
    if not api_key:
        print(json.dumps({"fatal": "api_key_not_configured"}))
        return

    def _load_profiles() -> dict[str, AiModelProfile]:
        return {
            profile.key: profile
            for profile in AiModelProfile.objects.filter(key__in=PROFILE_KEYS, is_active=True)
        }

    profiles = await asyncio.to_thread(_load_profiles)
    output: list[dict[str, Any]] = []
    for key in PROFILE_KEYS:
        profile = profiles.get(key)
        if profile is None:
            output.append({"profile": key, "configured": False})
            continue
        row: dict[str, Any] = {
            "profile": key,
            "model": profile.quick_think_llm,
            "configured": bool(profile.backend_url and profile.quick_think_llm),
        }
        row["non_stream"] = await _probe_non_stream(profile, api_key)
        row["stream"] = await _probe_stream(profile, api_key)
        output.append(row)

    print(json.dumps({"agents_sdk": "0.18.1", "results": output}, ensure_ascii=True))


if __name__ == "__main__":
    asyncio.run(main())
