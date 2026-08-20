import assert from "node:assert/strict";

import { streamChatV2Events, waitForChatV2Turn } from "../src/lib/api/aiChatV2";

const originalFetch = globalThis.fetch;

try {
  let capturedInit: RequestInit | undefined;
  globalThis.fetch = async (_input: RequestInfo | URL, init?: RequestInit) => {
    capturedInit = init;
    const body = [
      'id: 1\nevent: meta\ndata: {"turn_id":"t1"}\n\n',
      'id: 2\nevent: token\ndata: {"text":"hello"}\n\n',
      'id: 3\nevent: done\ndata: {"status":"completed"}\n\n',
    ].join("");
    return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  };

  const events: string[] = [];
  await streamChatV2Events("00000000-0000-0000-0000-000000000001", {
    locale: "zh-TW",
    after: 1,
    onEvent: (event) => events.push(`${event.sequence}:${event.event}`),
  });
  assert.deepEqual(events, ["1:meta", "2:token", "3:done"]);
  assert.equal((capturedInit?.headers as Record<string, string>)["X-Chat-Locale"], "zh-TW");
  assert.equal((capturedInit?.headers as Record<string, string>)["Last-Event-ID"], "1");

  let retryCall = 0;
  globalThis.fetch = async () => {
    retryCall += 1;
    if (retryCall === 1) throw new TypeError("connection reset");
    if (retryCall === 2) {
      return new Response(JSON.stringify({
        turn_id: "t1",
        conversation_id: "c1",
        input_text: "question",
        status: "running",
        sequence: 0,
        capability_id: "stable_education",
        answer: null,
        error: null,
        evidence: [],
        events_url: "/events",
      }), { status: 200, headers: { "Content-Type": "application/json" } });
    }
    if (retryCall === 3) {
      return new Response('id: 1\nevent: token\ndata: {"text":"hello"}\n\n', {
        status: 200,
        headers: { "Content-Type": "text/event-stream" },
      });
    }
    return new Response(JSON.stringify({
      turn_id: "t1",
      conversation_id: "c1",
      input_text: "question",
      status: "completed",
      sequence: 3,
      capability_id: "stable_education",
      answer: { state: "full", capability_id: "stable_education", text: "hello" },
      error: null,
      evidence: [],
      events_url: "/events",
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };
  const recovered: string[] = [];
  const finalTurn = await waitForChatV2Turn("t1", {
    retryDelaysMs: [0],
    maxReconnectAttempts: 2,
    onEvent: (event) => recovered.push(`${event.sequence}:${event.event}`),
  });
  assert.equal(finalTurn.status, "completed");
  assert.deepEqual(recovered, ["1:token"]);
  assert.equal(retryCall, 4);

  const aborted = new AbortController();
  aborted.abort();
  let abortFetchCalls = 0;
  globalThis.fetch = async () => {
    abortFetchCalls += 1;
    throw new Error("fetch should not be called after abort");
  };
  await assert.rejects(
    waitForChatV2Turn("t1", { signal: aborted.signal, retryDelaysMs: [0] }),
    (cause: unknown) => (cause as { name?: string })?.name === "AbortError",
  );
  assert.equal(abortFetchCalls, 0);
} finally {
  globalThis.fetch = originalFetch;
}

console.log("aiChatV2 SSE tests passed");
