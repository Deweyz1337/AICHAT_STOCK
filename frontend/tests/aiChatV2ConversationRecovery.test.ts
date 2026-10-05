import assert from "node:assert/strict";

import {
  createChatV2Turn,
  getChatV2Skills,
  listChatV2ConversationTurnsPage,
  type ChatV2Turn,
} from "../src/lib/api/aiChatV2";
import { useAuthStore } from "../src/lib/store/authStore";

const originalFetch = globalThis.fetch;
const originalAuthState = useAuthStore.getState();

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function requestBody(init?: RequestInit): string {
  return typeof init?.body === "string" ? init.body : "";
}

function errorCode(cause: unknown): string | undefined {
  return (cause as { code?: string } | null)?.code;
}

try {
  const staleConversationId = "stale-conversation";
  const input = {
    text: "Tiếp tục cuộc trò chuyện",
    conversation_id: staleConversationId,
    idempotency_key: "stale-conversation-retry",
    locale: "vi" as const,
  };

  // A guest 401 is recovered by the bounded public capabilities bootstrap.
  // The replay must remain the same owner-scoped request and must not create a
  // replacement conversation after the server reports NOT_FOUND.
  useAuthStore.setState({
    accessToken: null,
    refreshToken: async () => { throw new Error("Guests must not refresh JWT"); },
  });
  const calls: Array<{ url: string; method: string; body: string; idempotencyKey: string | null }> = [];
  let turnPosts = 0;
  globalThis.fetch = async (inputUrl: RequestInfo | URL, init?: RequestInit) => {
    const url = String(inputUrl);
    calls.push({
      url,
      method: init?.method || "GET",
      body: requestBody(init),
      idempotencyKey: new Headers(init?.headers).get("Idempotency-Key"),
    });
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.endsWith("/capabilities")) return json({ capabilities: [] });
    if (url.endsWith("/turns") && init?.method === "POST") {
      turnPosts += 1;
      return turnPosts === 1
        ? json({ error: { code: "UNAUTHENTICATED" } }, 401)
        : json({ error: { code: "NOT_FOUND" } }, 404);
    }
    throw new Error(`unexpected request: ${url}`);
  };

  await assert.rejects(
    createChatV2Turn(input, undefined, []),
    (cause: unknown) => {
      const error = cause as { code?: string; status?: number; conversationId?: string };
      assert.equal(error.code, "CONVERSATION_UNAVAILABLE");
      assert.equal(error.status, 404);
      assert.equal(error.conversationId, staleConversationId);
      return true;
    },
  );
  const postCalls = calls.filter((call) => call.method === "POST" && call.url.endsWith("/turns"));
  assert.equal(postCalls.length, 2, "401 recovery performs exactly one replay");
  assert.deepEqual(postCalls.map((call) => call.body), [JSON.stringify(input), JSON.stringify(input)]);
  assert.deepEqual(postCalls.map((call) => call.idempotencyKey), [input.idempotency_key, input.idempotency_key]);
  assert.equal(calls.filter((call) => call.url.endsWith("/capabilities")).length, 1, "guest bootstrap is bounded");

  // A successful admission remains successful and keeps the normal 202 API
  // contract used by the hook before it begins the SSE wait.
  const admittedTurn: ChatV2Turn = {
    turn_id: "turn-202",
    conversation_id: "conversation-new",
    input_text: "Tạo phiên mới",
    status: "admitted",
    sequence: 0,
    capability_id: "company_profile",
    answer: null,
    error: null,
    evidence: [],
    events_url: "/api/v2/ai/chat/turns/turn-202/events",
  };
  const admittedCalls: string[] = [];
  globalThis.fetch = async (inputUrl: RequestInfo | URL, init?: RequestInit) => {
    const url = String(inputUrl);
    admittedCalls.push(`${init?.method || "GET"}:${url}`);
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.endsWith("/turns") && init?.method === "POST") return json(admittedTurn, 202);
    throw new Error(`unexpected admitted request: ${url}`);
  };
  const admitted = await createChatV2Turn({
    text: admittedTurn.input_text,
    idempotency_key: "new-session-key",
    locale: "vi",
  }, undefined, []);
  assert.equal(admitted.status, "admitted");
  assert.equal(admitted.turn_id, admittedTurn.turn_id);
  assert.equal(admittedCalls.filter((call) => call.startsWith("POST:") && call.endsWith("/turns")).length, 1);

  // Conversation-history 404s are scoped and receive the recovery code.
  globalThis.fetch = async (inputUrl: RequestInfo | URL) => {
    const url = String(inputUrl);
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.includes(`/conversations/${staleConversationId}/turns`)) {
      return json({ error: { code: "NOT_FOUND" } }, 404);
    }
    throw new Error(`unexpected history request: ${url}`);
  };
  await assert.rejects(
    listChatV2ConversationTurnsPage(staleConversationId),
    (cause: unknown) => {
      assert.equal(errorCode(cause), "CONVERSATION_UNAVAILABLE");
      assert.equal((cause as { conversationId?: string }).conversationId, staleConversationId);
      return true;
    },
  );

  // A 404 from an unrelated endpoint is still its server error and must not
  // be presented as a stale conversation.
  globalThis.fetch = async (inputUrl: RequestInfo | URL) => {
    const url = String(inputUrl);
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.endsWith("/skills")) return json({ error: { code: "NOT_FOUND" } }, 404);
    throw new Error(`unexpected skills request: ${url}`);
  };
  await assert.rejects(
    getChatV2Skills(),
    (cause: unknown) => {
      assert.equal(errorCode(cause), "NOT_FOUND");
      assert.notEqual(errorCode(cause), "CONVERSATION_UNAVAILABLE");
      return true;
    },
  );

  // Capability/route 404s use their explicit code even when a stale-looking
  // conversation id happens to be present in the request body.
  globalThis.fetch = async (inputUrl: RequestInfo | URL, init?: RequestInit) => {
    const url = String(inputUrl);
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.endsWith("/turns") && init?.method === "POST") {
      return json({ error: { code: "CAPABILITY_DISABLED" } }, 404);
    }
    throw new Error(`unexpected capability request: ${url}`);
  };
  await assert.rejects(
    createChatV2Turn(input, undefined, []),
    (cause: unknown) => {
      assert.equal(errorCode(cause), "CAPABILITY_DISABLED");
      return true;
    },
  );
} finally {
  globalThis.fetch = originalFetch;
  useAuthStore.setState({
    user: originalAuthState.user,
    accessToken: originalAuthState.accessToken,
    isAuthenticated: originalAuthState.isAuthenticated,
    isLoading: originalAuthState.isLoading,
    refreshToken: originalAuthState.refreshToken,
  });
}

console.log("aiChatV2 conversation recovery tests passed");
