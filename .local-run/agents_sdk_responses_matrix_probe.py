"""Secret-safe Responses API capability matrix for active AI chat profiles.

This probe prints only profile keys/names, boolean capability results, elapsed
time, SDK request counts, exception class names, and HTTP status codes. It never
prints provider URLs, API keys, prompts, response text, or raw exception bodies.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Literal

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from agents import (
    Agent,
    ModelSettings,
    OpenAIResponsesModel,
    Runner,
    ToolSearchTool,
    function_tool,
    set_tracing_disabled,
    tool_namespace,
)
from agents.items import TResponseInputItem
from agents.models.interface import ModelTracing
from agents.run_context import TContext
from agents.tool import Tool
from agents.agent_output import AgentOutputSchemaBase
from agents.handoffs import Handoff
from openai.types.responses import Response, ResponseStreamEvent
from openai import AsyncOpenAI
from pydantic import BaseModel

from aiagents.chat_llm import resolve_api_key
from aiagents.models import AiModelProfile


logging.disable(logging.CRITICAL)
set_tracing_disabled(True)

PROFILE_KEYS = ("free-1", "premium-grok-4-5", "premium-gpt-5-5")
MARKER = "RESPONSES_MATRIX_OK_91D7"
TOOL_MARKER = "RESPONSES_TOOL_OK_52A4"
NESTED_MARKER = "RESPONSES_NESTED_OK_80C2"
NAMESPACE_MARKER = "RESPONSES_NAMESPACE_OK_33B6"
CONTINUATION_MARKER = "RESPONSES_CONTINUATION_OK_64E1"

tool_calls: list[tuple[str, str]] = []
usage_normalizations = 0


class StructuredProbeOutput(BaseModel):
    marker: str
    count: int


@function_tool
def get_probe_marker(probe_id: str) -> str:
    """Return a deterministic marker for a compatibility probe.

    Args:
        probe_id: The requested synthetic probe identifier.
    """

    tool_calls.append(("get_probe_marker", str(probe_id)))
    return json.dumps({"marker": TOOL_MARKER, "probe_id": str(probe_id)})


@function_tool
def first_independent_fact(fact_id: str) -> str:
    """Return the first independent synthetic fact.

    Args:
        fact_id: Identifier for the first synthetic fact.
    """

    tool_calls.append(("first_independent_fact", str(fact_id)))
    return json.dumps({"fact": "alpha", "fact_id": str(fact_id)})


@function_tool
def second_independent_fact(fact_id: str) -> str:
    """Return the second independent synthetic fact.

    Args:
        fact_id: Identifier for the second synthetic fact.
    """

    tool_calls.append(("second_independent_fact", str(fact_id)))
    return json.dumps({"fact": "beta", "fact_id": str(fact_id)})


@function_tool(defer_loading=True)
def lookup_deferred_research_marker(topic: str) -> str:
    """Return a hidden marker from the deferred research namespace.

    Args:
        topic: Synthetic research topic to look up.
    """

    tool_calls.append(("lookup_deferred_research_marker", str(topic)))
    return json.dumps({"marker": NAMESPACE_MARKER, "topic": str(topic)})


def _status_code(exc: BaseException) -> int | None:
    current: Any = exc
    for _ in range(6):
        value = getattr(current, "status_code", None)
        if isinstance(value, int):
            return value
        current = getattr(current, "__cause__", None) or getattr(current, "__context__", None)
        if current is None:
            break
    return None


def _safe_failure(exc: BaseException, elapsed_ms: int) -> dict[str, Any]:
    return {
        "ok": False,
        "elapsed_ms": elapsed_ms,
        "error_type": type(exc).__name__,
        "http_status": _status_code(exc),
    }


def _usage_requests(result: Any) -> int:
    wrapper = getattr(result, "context_wrapper", None)
    usage = getattr(wrapper, "usage", None)
    return int(getattr(usage, "requests", 0) or 0)


def _normalize_usage(response: Response | None) -> None:
    """Probe-only normalization for gateway Responses usage fields returned as null."""

    global usage_normalizations
    usage = getattr(response, "usage", None)
    if usage is None:
        return
    changed = False
    for name in ("input_tokens", "output_tokens", "total_tokens"):
        if getattr(usage, name, None) is None:
            setattr(usage, name, 0)
            changed = True
    if changed:
        usage_normalizations += 1


class ProbeUsageNormalizingResponsesModel(OpenAIResponsesModel):
    """Expose whether null usage is the only SDK integration blocker."""

    async def _fetch_response(
        self,
        system_instructions: str | None,
        input: str | list[TResponseInputItem],
        model_settings: ModelSettings,
        tools: list[Tool],
        output_schema: AgentOutputSchemaBase | None,
        handoffs: list[Handoff],
        previous_response_id: str | None = None,
        conversation_id: str | None = None,
        stream: Literal[True] | Literal[False] = False,
        prompt: Any | None = None,
    ) -> Response | AsyncIterator[ResponseStreamEvent]:
        result = await super()._fetch_response(
            system_instructions,
            input,
            model_settings,
            tools,
            output_schema,
            handoffs,
            previous_response_id=previous_response_id,
            conversation_id=conversation_id,
            stream=stream,
            prompt=prompt,
        )
        if not stream:
            _normalize_usage(result)
            return result

        async def normalized_stream() -> AsyncIterator[ResponseStreamEvent]:
            async for event in result:
                _normalize_usage(getattr(event, "response", None))
                yield event

        return normalized_stream()


def _model(profile: AiModelProfile, client: AsyncOpenAI) -> OpenAIResponsesModel:
    return ProbeUsageNormalizingResponsesModel(
        model=profile.quick_think_llm,
        openai_client=client,
    )


def _settings(*, parallel: bool = False, max_tokens: int = 320) -> ModelSettings:
    return ModelSettings(
        parallel_tool_calls=True if parallel else None,
        temperature=0,
        max_tokens=max_tokens,
    )


async def _timed_probe(fn: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        row = await fn()
        row.setdefault("ok", False)
        row["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
        return row
    except Exception as exc:
        return _safe_failure(exc, int((time.perf_counter() - started) * 1000))


async def _basic(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    agent = Agent(
        name="responses basic probe",
        instructions="Return the exact synthetic marker requested by the user and nothing else.",
        model=_model(profile, client),
        model_settings=_settings(max_tokens=96),
    )
    result = await Runner.run(agent, f"Return exactly: {MARKER}", max_turns=1)
    output = str(result.final_output or "")
    return {"ok": MARKER in output, "sdk_requests": _usage_requests(result)}


async def _structured(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    agent = Agent(
        name="responses structured output probe",
        instructions="Produce the requested structured synthetic result.",
        model=_model(profile, client),
        output_type=StructuredProbeOutput,
        model_settings=_settings(max_tokens=128),
    )
    result = await Runner.run(
        agent,
        f"Set marker to {MARKER} and count to 7.",
        max_turns=2,
    )
    output = result.final_output
    ok = isinstance(output, StructuredProbeOutput) and output.marker == MARKER and output.count == 7
    return {"ok": ok, "sdk_requests": _usage_requests(result)}


async def _tool_loop(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    tool_calls.clear()
    agent = Agent(
        name="responses function tool probe",
        instructions=(
            "Call get_probe_marker exactly once with probe_id='tool-loop', then return only "
            "the marker from the tool result."
        ),
        model=_model(profile, client),
        tools=[get_probe_marker],
        model_settings=_settings(),
        reset_tool_choice=True,
    )
    result = await Runner.run(agent, "Run the synthetic tool-loop probe.", max_turns=3)
    output = str(result.final_output or "")
    return {
        "ok": tool_calls == [("get_probe_marker", "tool-loop")] and TOOL_MARKER in output,
        "tool_called_once": tool_calls == [("get_probe_marker", "tool-loop")],
        "sdk_requests": _usage_requests(result),
    }


async def _streaming(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    tool_calls.clear()
    agent = Agent(
        name="responses streaming probe",
        instructions=(
            "Call get_probe_marker exactly once with probe_id='stream', then return only "
            "the marker from the tool result."
        ),
        model=_model(profile, client),
        tools=[get_probe_marker],
        model_settings=_settings(),
        reset_tool_choice=True,
    )
    result = Runner.run_streamed(agent, "Run the streamed synthetic probe.", max_turns=3)
    event_count = 0
    raw_event_count = 0
    async for event in result.stream_events():
        event_count += 1
        if type(event).__name__ == "RawResponsesStreamEvent":
            raw_event_count += 1
    output = str(result.final_output or "")
    return {
        "ok": (
            tool_calls == [("get_probe_marker", "stream")]
            and TOOL_MARKER in output
            and event_count > 0
            and raw_event_count > 0
        ),
        "tool_called_once": tool_calls == [("get_probe_marker", "stream")],
        "stream_events": event_count,
        "raw_response_events": raw_event_count,
        "sdk_requests": _usage_requests(result),
    }


async def _multiple_tools(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    tool_calls.clear()
    agent = Agent(
        name="responses multiple tools probe",
        instructions=(
            "Call both independent fact tools exactly once using fact_id='multi'. "
            "After both results, answer briefly."
        ),
        model=_model(profile, client),
        tools=[first_independent_fact, second_independent_fact],
        model_settings=_settings(parallel=True),
        reset_tool_choice=True,
    )
    result = await Runner.run(agent, "Collect both independent synthetic facts.", max_turns=4)
    observed = sorted(tool_calls)
    expected = sorted(
        [("first_independent_fact", "multi"), ("second_independent_fact", "multi")]
    )
    return {
        "ok": observed == expected and bool(str(result.final_output or "").strip()),
        "both_tools_called_once": observed == expected,
        "sdk_requests": _usage_requests(result),
    }


async def _nested_agent(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    specialist = Agent(
        name="synthetic specialist",
        instructions="Return the exact nested marker requested and nothing else.",
        model=_model(profile, client),
        model_settings=_settings(max_tokens=96),
    )
    manager = Agent(
        name="synthetic research manager",
        instructions=(
            "Call consult_synthetic_specialist exactly once. Then return only the marker "
            "provided by that specialist."
        ),
        model=_model(profile, client),
        tools=[
            specialist.as_tool(
                tool_name="consult_synthetic_specialist",
                tool_description="Return a deterministic synthetic nested-agent marker.",
                max_turns=2,
            )
        ],
        model_settings=_settings(),
        reset_tool_choice=True,
    )
    result = await Runner.run(
        manager,
        f"Ask the specialist to return exactly {NESTED_MARKER}.",
        max_turns=3,
    )
    return {
        "ok": NESTED_MARKER in str(result.final_output or ""),
        "sdk_requests": _usage_requests(result),
    }


async def _deferred_tool_search(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    tool_calls.clear()
    deferred_tools = tool_namespace(
        name="research",
        description="Synthetic deferred research lookup tools.",
        tools=[lookup_deferred_research_marker],
    )
    agent = Agent(
        name="responses deferred tool search probe",
        instructions=(
            "Use tool search to discover the deferred research lookup tool, call it exactly "
            "once with topic='namespace', then return only its marker."
        ),
        model=_model(profile, client),
        tools=[ToolSearchTool(execution="server"), *deferred_tools],
        model_settings=_settings(max_tokens=480),
        reset_tool_choice=True,
    )
    result = await Runner.run(agent, "Find the hidden synthetic research marker.", max_turns=5)
    expected = [("lookup_deferred_research_marker", "namespace")]
    return {
        "ok": tool_calls == expected and NAMESPACE_MARKER in str(result.final_output or ""),
        "deferred_tool_called_once": tool_calls == expected,
        "sdk_requests": _usage_requests(result),
    }


async def _continuation(profile: AiModelProfile, client: AsyncOpenAI) -> dict[str, Any]:
    agent = Agent(
        name="responses continuation probe",
        instructions="Remember synthetic markers and answer recall questions exactly.",
        model=_model(profile, client),
        model_settings=_settings(max_tokens=128),
    )
    first = await Runner.run(
        agent,
        f"Remember this marker for the next response: {CONTINUATION_MARKER}. Reply ACK.",
        max_turns=1,
    )
    response_id = getattr(first, "last_response_id", None)
    if not response_id:
        return {"ok": False, "response_id_present": False, "sdk_requests": _usage_requests(first)}
    second = await Runner.run(
        agent,
        "Return the marker I asked you to remember in the previous response.",
        previous_response_id=response_id,
        max_turns=1,
    )
    return {
        "ok": CONTINUATION_MARKER in str(second.final_output or ""),
        "response_id_present": True,
        "sdk_requests": _usage_requests(first) + _usage_requests(second),
    }


PROBES: tuple[tuple[str, Callable[[AiModelProfile, AsyncOpenAI], Awaitable[dict[str, Any]]]], ...] = (
    ("basic_response", _basic),
    ("structured_output", _structured),
    ("function_tool_loop", _tool_loop),
    ("streaming_tool_loop", _streaming),
    ("multiple_tool_calls", _multiple_tools),
    ("nested_agent_as_tool", _nested_agent),
    ("deferred_namespace_tool_search", _deferred_tool_search),
    ("previous_response_continuation", _continuation),
)


async def _probe_profile(profile: AiModelProfile, api_key: str) -> dict[str, Any]:
    global usage_normalizations
    usage_normalizations = 0
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=profile.backend_url.rstrip("/"),
        timeout=60.0,
        max_retries=0,
    )
    capabilities: dict[str, dict[str, Any]] = {}
    try:
        for name, probe in PROBES:
            capabilities[name] = await _timed_probe(lambda probe=probe: probe(profile, client))
    finally:
        await client.close()
    return {
        "profile": profile.key,
        "name": profile.name,
        "configured": bool(profile.backend_url and profile.quick_think_llm),
        "ok": all(row.get("ok") is True for row in capabilities.values()),
        "probe_usage_null_normalizations": usage_normalizations,
        "capabilities": capabilities,
    }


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
    results: list[dict[str, Any]] = []
    for key in PROFILE_KEYS:
        profile = profiles.get(key)
        if profile is None:
            results.append({"profile": key, "configured": False, "ok": False})
            continue
        results.append(await _probe_profile(profile, api_key))

    print(
        json.dumps(
            {
                "agents_sdk": "0.18.1",
                "provider_surface": "responses",
                "results": results,
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
