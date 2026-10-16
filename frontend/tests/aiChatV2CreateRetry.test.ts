import assert from "node:assert/strict";

import { createChatV2Turn, type ChatV2Turn } from "../src/lib/api/aiChatV2";

const originalFetch = globalThis.fetch;

const queuedTurn: ChatV2Turn = {
  turn_id: "turn-queued",
  conversation_id: "conversation-queued",
  input_text: "Phân tích VNM",
  status: "queued",
  sequence: 0,
  capability_id: "company_profile",
  answer: null,
  error: null,
  evidence: [],
  events_url: "/api/v2/ai/chat/turns/turn-queued/events",
};

try {
  const requests: Array<{ method?: string; idempotencyKey?: string; body?: string }> = [];
  let retryCall = 0;
  let healthBootstraps = 0;
  globalThis.fetch = async (requestUrl: RequestInfo | URL, init?: RequestInit) => {
    if (String(requestUrl).endsWith("/core/health/")) {
      healthBootstraps += 1;
      assert.equal(init?.method || "GET", "GET");
      assert.equal(init?.credentials, "include");
      return new Response(JSON.stringify({ status: "ok" }), {
        status: 200, headers: { "Content-Type": "application/json" },
      });
    }
    assert.equal(init?.method, "POST", "only turn creation consumes the queue retry budget");
    retryCall += 1;
    requests.push({
      method: init?.method,
      idempotencyKey: new Headers(init?.headers).get("Idempotency-Key") || undefined,
      body: String(init?.body || ""),
    });
    if (retryCall < 3) {
      return new Response(JSON.stringify({
        error: { code: "QUEUE_UNAVAILABLE", message: "Queue unavailable", retryable: true },
        turn_id: "turn-queued",
        status: "queued",
      }), { status: 503, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify(queuedTurn), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const input = {
    text: "Phân tích VNM",
    idempotency_key: "stable-key",
    ticker: "VNM",
    locale: "vi" as const,
  };
  const retriedTurn = await createChatV2Turn(input, undefined, [0, 0]);
  assert.equal(retriedTurn.turn_id, queuedTurn.turn_id);
  // The aggregate test runner may already have bootstrapped this module's
  // session. A fresh standalone run bootstraps once; retries never repeat it.
  assert.ok(healthBootstraps <= 1);
  const bootstrapsAfterCreate = healthBootstraps;
  assert.equal(requests.length, 3);
  assert.deepEqual(requests.map((request) => request.method), ["POST", "POST", "POST"]);
  assert.deepEqual(requests.map((request) => request.idempotencyKey), ["stable-key", "stable-key", "stable-key"]);
  assert.equal(new Set(requests.map((request) => request.body)).size, 1);

  const reconcileCalls: string[] = [];
  globalThis.fetch = async (inputUrl: RequestInfo | URL, init?: RequestInit) => {
    const url = String(inputUrl);
    reconcileCalls.push(`${init?.method || "GET"}:${url}`);
    if (init?.method === "POST") {
      return new Response(JSON.stringify({
        ...queuedTurn,
        error: { code: "QUEUE_UNAVAILABLE", message: "Queue unavailable", retryable: true },
      }), { status: 503, headers: { "Content-Type": "application/json" } });
    }
    return new Response(JSON.stringify(queuedTurn), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  const recoveredTurn = await createChatV2Turn(input, undefined, []);
  assert.equal(healthBootstraps, bootstrapsAfterCreate);
  assert.equal(recoveredTurn.turn_id, queuedTurn.turn_id);
  assert.equal(recoveredTurn.conversation_id, queuedTurn.conversation_id);
  assert.equal(recoveredTurn.status, "queued");
  assert.equal(reconcileCalls.length, 2);
  assert.match(reconcileCalls[1], new RegExp(`/turns/${queuedTurn.turn_id}$`));

  globalThis.fetch = async (_input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      return new Response(JSON.stringify({
        ...queuedTurn,
        error: { code: "QUEUE_UNAVAILABLE", message: "Queue unavailable", retryable: true },
      }), { status: 503, headers: { "Content-Type": "application/json" } });
    }
    throw new TypeError("temporary reconciliation failure");
  };

  await assert.rejects(
    createChatV2Turn(input, undefined, []),
    (cause: unknown) => {
      const error = cause as {
        code?: string;
        turnId?: string;
        conversationId?: string;
        turn?: ChatV2Turn;
        reconciliationError?: unknown;
      };
      assert.equal(error.code, "QUEUE_UNAVAILABLE");
      assert.equal(error.turnId, queuedTurn.turn_id);
      assert.equal(error.conversationId, queuedTurn.conversation_id);
      assert.equal(error.turn?.status, "queued");
      assert.ok(error.reconciliationError);
      return true;
    },
  );
} finally {
  globalThis.fetch = originalFetch;
}

console.log("aiChatV2 create retry tests passed");
