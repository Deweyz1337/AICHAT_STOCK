import time

from django.utils import timezone
from langchain_core.callbacks import BaseCallbackHandler

from aiagents.llm_costing import calculate_llm_cost
from aiagents.models import AnalysisRun, AnalysisUsage


class DbUsageCallbackHandler(BaseCallbackHandler):
    def __init__(self, analysis_run_id: str, default_agent_name: str = ""):
        self.analysis_run_id = analysis_run_id
        self.default_agent_name = default_agent_name
        self._start_times: dict[str, float] = {}
        self._agent_names: dict[str, str] = {}
        self.tool_call_count = 0
        self.tool_names: dict[str, int] = {}
        self.tool_request_count = 0
        self.tool_request_names: dict[str, int] = {}

    def on_llm_start(self, serialized, prompts, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        self._start_times[str(run_id)] = time.perf_counter()
        meta = metadata or {}
        tag_values = [str(tag) for tag in (tags or [])]
        agent_name = (
            meta.get("langgraph_node")
            or meta.get("agent_name")
            or next((tag.split(":", 1)[1] for tag in tag_values if tag.startswith("agent:")), "")
            or self.default_agent_name
        )
        self._agent_names[str(run_id)] = str(agent_name or "")

    def on_tool_start(self, serialized, input_str, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        descriptor = serialized if isinstance(serialized, dict) else {}
        name = str(descriptor.get("name") or descriptor.get("id") or "unknown")
        self.tool_call_count += 1
        self.tool_names[name] = self.tool_names.get(name, 0) + 1

    def on_llm_end(self, response, run_id, parent_run_id=None, tags=None, **kwargs):
        run_key = str(run_id)
        elapsed = self._start_times.pop(run_key, None)
        agent_name = self._agent_names.pop(run_key, "") or self.default_agent_name
        latency_ms = None if elapsed is None else int((time.perf_counter() - elapsed) * 1000)
        usage = self._extract_usage(response)
        generations = getattr(response, "generations", None) or []
        first_generation = generations[0][0] if generations and generations[0] else None
        message = getattr(first_generation, "message", None)
        for tool_call in getattr(message, "tool_calls", None) or []:
            name = str(tool_call.get("name") or "unknown") if isinstance(tool_call, dict) else str(
                getattr(tool_call, "name", "unknown")
            )
            self.tool_request_count += 1
            self.tool_request_names[name] = self.tool_request_names.get(name, 0) + 1
        raw_usage_payload = usage.pop("raw_usage_payload", {})
        provider = usage.get("provider") or ""
        model = usage.get("model") or ""
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        calculation = calculate_llm_cost(
            provider,
            model,
            input_tokens,
            output_tokens,
            timezone.localdate(),
            consumer="tradingagents",
        )
        AnalysisUsage.objects.create(
            analysis_run=AnalysisRun.objects.get(id=self.analysis_run_id),
            provider=provider,
            model=model,
            agent_name=agent_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_usd=calculation.cost_usd,
            source=AnalysisUsage.Source.CALLBACK,
            pricing_snapshot=calculation.snapshot,
            raw_usage_payload=raw_usage_payload,
        )

    def _extract_usage(self, response) -> dict:
        llm_output = getattr(response, "llm_output", None) or {}
        token_usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
        generations = getattr(response, "generations", None) or []
        first_generation = generations[0][0] if generations and generations[0] else None
        message = getattr(first_generation, "message", None)
        response_metadata = getattr(message, "response_metadata", None) or {}
        usage_metadata = getattr(message, "usage_metadata", None) or {}
        model = (
            llm_output.get("model_name")
            or response_metadata.get("model_name")
            or response_metadata.get("model")
            or ""
        )
        raw_usage_payload = {
            "llm_output_usage": token_usage,
            "response_usage": usage_metadata,
            "response_model": model,
        }
        return {
            "provider": response_metadata.get("provider", ""),
            "model": model,
            "input_tokens": (
                token_usage.get("prompt_tokens")
                or token_usage.get("input_tokens")
                or usage_metadata.get("input_tokens")
            ),
            "output_tokens": (
                token_usage.get("completion_tokens")
                or token_usage.get("output_tokens")
                or usage_metadata.get("output_tokens")
            ),
            "raw_usage_payload": raw_usage_payload,
        }
