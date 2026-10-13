"""One bounded HTTPS provider effect; configuration is supplied explicitly."""
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit


class RequestsComposerTransport:
    def __init__(self, config, *, session=None, clock=None, process_factory=None):
        if type(config) is not dict:
            raise ValueError("explicit provider configuration required")
        base = config.get("base_url", "")
        parsed = urlsplit(base)
        key = config.get("api_key")
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or type(key) is not str or not key.strip() or len(key) > 8192
                or config.get("api_kind", "chat_completions") not in {"chat_completions", "responses"}):
            raise ValueError("invalid dedicated provider configuration")
        self.base = base.rstrip("/")
        self.key = key
        self.kind = config.get("api_kind", "chat_completions")
        self.session = session
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.process_factory = process_factory or subprocess.Popen

    @staticmethod
    def count_tokens(model, system_prompt, payload):
        # UTF-8 bytes plus envelope reserve conservatively bound input locally.
        return len(json.dumps({"model": model, "system": system_prompt, "input": payload},
                              ensure_ascii=False, allow_nan=False).encode()) + 1024

    def dispatch_json(self, request):
        from ai_chat.infrastructure.complex_chat_model import ProviderResponse
        messages = [{"role": "system", "content": request.system_prompt},
                    {"role": "user", "content": json.dumps(request.payload, ensure_ascii=False, allow_nan=False)}]
        if self.kind == "responses":
            payload = {"model": request.model, "input": messages, "store": False,
                       "max_output_tokens": request.max_output_tokens,
                       "text": {"format": {"type": "json_object"}}}
        else:
            payload = {"model": request.model, "messages": messages, "stream": False,
                       "max_tokens": request.max_output_tokens, "response_format": {"type": "json_object"}}
        envelope = self._post(payload, deadline=request.deadline)
        usage = envelope.get("usage", {})
        if type(usage) is not dict:
            usage = {}
        if self.kind == "responses":
            text = "".join(part["text"] for output in envelope.get("output", [])
                           if output.get("type") == "message" for part in output.get("content", [])
                           if part.get("type") == "output_text")
            incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
        else:
            text = envelope["choices"][0]["message"]["content"]
            incoming, outgoing = usage.get("prompt_tokens"), usage.get("completion_tokens")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate provider JSON key")
                result[key] = value
            return result
        structured = json.loads(text, object_pairs_hook=unique)
        if type(structured) is not dict:
            raise ValueError("structured provider answer must be an object")
        return ProviderResponse(structured=structured, input_tokens=incoming,
                                output_tokens=outgoing, fixture=False)

    def _post(self, payload, *, deadline):
        remaining = (deadline - self.clock()).total_seconds()
        if not 1 < remaining <= 120:
            raise ValueError("provider deadline expired")
        monotonic_deadline = time.monotonic() + remaining
        if len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()) > 64000:
            raise ValueError("provider payload exceeds bound")
        if self.session is None:
            return self._bounded_process(payload, deadline=deadline, monotonic_deadline=monotonic_deadline)
        import requests
        owned = self.session is None
        session = self.session or requests.Session()
        if owned:
            session.trust_env = False
        suffix = "/responses" if self.kind == "responses" else "/chat/completions"
        try:
            response = session.post(self.base + suffix, json=payload,
                headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
                allow_redirects=False, stream=True, timeout=(min(5, remaining / 2), min(30, remaining / 2)))
            try:
                if not 200 <= response.status_code < 300:
                    raise ValueError("provider request failed")
                raw = bytearray()
                for chunk in response.iter_content(8192):
                    if self.clock() >= deadline or time.monotonic() >= monotonic_deadline:
                        raise ValueError("provider deadline expired")
                    raw.extend(chunk)
                    if len(raw) > 1048576:
                        raise ValueError("provider response exceeds bound")
                def unique(pairs):
                    result = {}
                    for key, value in pairs:
                        if key in result:
                            raise ValueError("duplicate provider envelope key")
                        result[key] = value
                    return result
                envelope = json.loads(raw, object_pairs_hook=unique)
                if type(envelope) is not dict:
                    raise ValueError("provider envelope must be an object")
                return envelope
            finally:
                response.close()
        finally:
            if owned:
                session.close()

    def _bounded_process(self, payload, *, deadline, monotonic_deadline):
        """Own one child for the HTTP effect so slow-drip reads have a wall cap."""
        suffix = "/responses" if self.kind == "responses" else "/chat/completions"
        request = json.dumps({"url": self.base + suffix, "api_key": self.key,
            "payload": payload, "deadline": deadline.isoformat()}, ensure_ascii=False,
            allow_nan=False).encode()
        child = self.process_factory([sys.executable, "-B", str(Path(__file__).with_name("complex_chat_http_worker.py"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            raw, _ = child.communicate(input=request, timeout=max(0.001, monotonic_deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate(timeout=5)
            raise TimeoutError("provider wall deadline expired") from None
        except BaseException:
            if child.poll() is None:
                child.kill()
                child.communicate(timeout=5)
            raise
        if child.returncode != 0 or self.clock() >= deadline or len(raw) > 1048576:
            raise ValueError("provider response unavailable")
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate provider envelope key")
                result[key] = value
            return result
        envelope = json.loads(raw, object_pairs_hook=unique)
        if type(envelope) is not dict:
            raise ValueError("provider envelope must be an object")
        return envelope
