"""No network: validate the single-call transport against fake HTTPS responses."""
import json
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

from ai_chat.infrastructure.complex_chat_model import ProviderRequest
from ai_chat.infrastructure.complex_chat_transport import RequestsComposerTransport

NOW = datetime(2026, 10, 13, 9, tzinfo=timezone.utc)
CONFIG = {"base_url": "https://provider.example.invalid/v1", "api_key": "fixture-unused",
          "api_kind": "chat_completions"}


class Response:
    def __init__(self, envelope, status=200):
        self.raw = json.dumps(envelope).encode() if not isinstance(envelope, bytes) else envelope
        self.status_code = status
        self.closed = False

    def iter_content(self, _size):
        yield self.raw

    def close(self):
        self.closed = True


class Session:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


class ComplexChatTransportTests(unittest.TestCase):
    def request(self):
        return ProviderRequest(provider_id="fixture", model="fixture-model", credential_ref="fixture-ref",
            system_prompt="Return JSON with claims and limitations.", payload={"evidence": []},
            max_input_tokens=16000, max_output_tokens=2048, deadline=NOW + timedelta(seconds=120))

    def test_chat_completion_one_call_and_usage(self):
        answer = {"claims": [], "limitations": ["fixture"]}
        response = Response({"choices": [{"message": {"content": json.dumps(answer)}}],
                             "usage": {"prompt_tokens": 101, "completion_tokens": 12}})
        session = Session(response)
        transport = RequestsComposerTransport(CONFIG, session=session, clock=lambda: NOW)
        result = transport.dispatch_json(self.request())
        self.assertEqual(result.structured, answer)
        self.assertEqual((result.input_tokens, result.output_tokens), (101, 12))
        self.assertFalse(result.fixture)
        self.assertEqual(len(session.calls), 1)
        _, options = session.calls[0]
        self.assertFalse(options["allow_redirects"])
        self.assertFalse(options["json"]["stream"])
        self.assertNotIn("fixture-unused", json.dumps(options["json"]))
        self.assertTrue(response.closed)

    def test_responses_format_and_missing_usage_remains_unknown(self):
        answer = {"claims": [], "limitations": []}
        session = Session(Response({"output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(answer)}]}]}))
        result = RequestsComposerTransport({**CONFIG, "api_kind": "responses"}, session=session,
            clock=lambda: NOW).dispatch_json(self.request())
        self.assertEqual(result.structured, answer)
        self.assertIsNone(result.input_tokens)
        self.assertIsNone(result.output_tokens)
        self.assertFalse(session.calls[0][1]["json"]["store"])

    def test_error_and_redirect_never_retry(self):
        for status in (302, 429, 500):
            session = Session(Response({}, status))
            with self.assertRaises(ValueError):
                RequestsComposerTransport(CONFIG, session=session, clock=lambda: NOW).dispatch_json(self.request())
            self.assertEqual(len(session.calls), 1)
            self.assertTrue(session.response.closed)
        session = Session(error=TimeoutError("fixture timeout"))
        with self.assertRaises(TimeoutError):
            RequestsComposerTransport(CONFIG, session=session, clock=lambda: NOW).dispatch_json(self.request())
        self.assertEqual(len(session.calls), 1)

    def test_expired_preflight_no_call_and_read_deadline_closes(self):
        session = Session(Response({}))
        with self.assertRaises(ValueError):
            RequestsComposerTransport(CONFIG, session=session,
                clock=lambda: NOW + timedelta(seconds=121)).dispatch_json(self.request())
        self.assertEqual(session.calls, [])
        ticks = iter((NOW, NOW + timedelta(seconds=121)))
        with self.assertRaises(ValueError):
            RequestsComposerTransport(CONFIG, session=session, clock=lambda: next(ticks)).dispatch_json(self.request())
        self.assertEqual(len(session.calls), 1)
        self.assertTrue(session.response.closed)

    def test_duplicate_json_and_oversized_envelopes_rejected(self):
        envelopes = (b'{"choices":[],"choices":[]}', b"x" * 1048577,
                     json.dumps({"choices": [{"message": {"content": '{"claims":[],"claims":[]}'}}]}).encode())
        for envelope in envelopes:
            session = Session(Response(envelope))
            with self.assertRaises(ValueError):
                RequestsComposerTransport(CONFIG, session=session, clock=lambda: NOW).dispatch_json(self.request())
            self.assertEqual(len(session.calls), 1)
            self.assertTrue(session.response.closed)

    def test_invalid_configuration_never_creates_session(self):
        for config in ({}, {**CONFIG, "base_url": "http://provider.example.invalid"},
                       {**CONFIG, "base_url": "https://user:secret@provider.example.invalid"},
                       {**CONFIG, "api_key": ""}):
            with self.assertRaises(ValueError):
                RequestsComposerTransport(config)

    def test_wall_deadline_kills_only_owned_child_without_retry(self):
        class Child:
            returncode = None
            killed = False
            calls = 0
            def communicate(self, *, input=None, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired("fixture-child", timeout)
                self.returncode = -1
                return b"", b""
            def kill(self):
                self.killed = True
        child = Child()
        launches = []
        def factory(args, **kwargs):
            launches.append((args, kwargs))
            return child
        transport = RequestsComposerTransport(CONFIG, clock=lambda: NOW, process_factory=factory)
        with self.assertRaises(TimeoutError):
            transport.dispatch_json(self.request())
        self.assertTrue(child.killed)
        self.assertEqual(len(launches), 1)
        self.assertNotIn("fixture-unused", repr(launches))
