import assert from "node:assert/strict";

import {
  getChatV2Capabilities,
  getChatV2Skills,
  listChatV2Conversations,
  createChatV2Turn,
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

function authorization(init?: RequestInit): string | null {
  return new Headers(init?.headers).get("Authorization");
}

try {
  const initialCalls: Array<{ url: string; authorization: string | null }> = [];
  useAuthStore.setState({ accessToken: "access-initial" });
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    initialCalls.push({ url, authorization: authorization(init) });
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    return json({ capabilities: [] });
  };

  await getChatV2Capabilities();
  assert.equal(initialCalls.length, 2);
  assert.match(initialCalls[0].url, /\/core\/health\/$/);
  assert.equal(initialCalls[0].authorization, null);
  assert.equal(initialCalls[1].authorization, "Bearer access-initial");

  let refreshCalls = 0;
  const retriedAuthorizations: string[] = [];
  useAuthStore.setState({
    accessToken: "expired-token",
    refreshToken: async () => {
      refreshCalls += 1;
      useAuthStore.setState({ accessToken: "fresh-token" });
      return "fresh-token";
    },
  });
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const token = authorization(init);
    if (token === "Bearer expired-token") return json({ detail: "expired" }, 401);
    retriedAuthorizations.push(token || "");
    if (url.endsWith("/skills")) return json({ skills: [] });
    if (url.endsWith("/conversations")) return json({ conversations: [] });
    throw new Error(`unexpected retried URL: ${url}`);
  };

  await Promise.all([getChatV2Skills(), listChatV2Conversations()]);
  assert.equal(refreshCalls, 1, "concurrent 401s share exactly one refresh");
  assert.deepEqual(retriedAuthorizations, ["Bearer fresh-token", "Bearer fresh-token"]);

  let sessionRetryCalls = 0;
  globalThis.fetch = async (input: RequestInfo | URL) => {
    const url = String(input);
    sessionRetryCalls += 1;
    if (sessionRetryCalls === 1) {
      assert.match(url, /\/skills$/);
      return json({ error: { code: "api_session_required" } }, 403);
    }
    if (sessionRetryCalls === 2) {
      assert.match(url, /\/core\/health\/$/);
      return json({ status: "ok" });
    }
    if (sessionRetryCalls === 3) {
      assert.match(url, /\/skills$/);
      return json({ error: { code: "api_session_required" } }, 403);
    }
    throw new Error("403 session retry must be bounded to one replay");
  };

  await assert.rejects(getChatV2Skills());
  assert.equal(sessionRetryCalls, 3);

  let guestRequests = 0;
  let guestBootstraps = 0;
  useAuthStore.setState({ accessToken: null, refreshToken: async () => { throw new Error('Guests must not refresh JWT'); } });
  globalThis.fetch = async (input, init) => {
    assert.equal(authorization(init), null);
    assert.equal(init?.credentials, 'include');
    if (String(input).endsWith('/capabilities')) {
      guestBootstraps += 1;
      return json({ capabilities: [] });
    }
    guestRequests += 1;
    if (guestRequests <= 2) return json({ error: { code: 'UNAUTHENTICATED' } }, 401);
    return String(input).endsWith('/skills') ? json({ skills: [] }) : json({ conversations: [] });
  };
  await Promise.all([getChatV2Skills(), listChatV2Conversations()]);
  assert.equal(guestBootstraps, 1, 'concurrent guest failures share one bootstrap');
  assert.equal(guestRequests, 4);

  let boundedGuestCalls = 0;
  globalThis.fetch = async (input) => {
    boundedGuestCalls += 1;
    return String(input).endsWith('/capabilities')
      ? json({ capabilities: [] })
      : json({ error: { code: 'UNAUTHENTICATED' } }, 401);
  };
  await assert.rejects(getChatV2Skills());
  assert.equal(boundedGuestCalls, 3, 'guest recovery retries only once');

  const originalTurn = { text: 'Follow up', conversation_id: 'previous-owner-conversation', idempotency_key: 'stable-request' };
  let turnRequests = 0;
  globalThis.fetch = async (input, init) => {
    if (String(input).endsWith('/capabilities')) return json({ capabilities: [] });
    turnRequests += 1;
    assert.equal(init?.body, JSON.stringify(originalTurn), 'recovery preserves conversation and input');
    assert.equal(new Headers(init?.headers).get('Idempotency-Key'), originalTurn.idempotency_key);
    return turnRequests === 1
      ? json({ error: { code: 'UNAUTHENTICATED' } }, 401)
      : json({ error: { code: 'NOT_FOUND' } }, 404);
  };
  await assert.rejects(createChatV2Turn(originalTurn), (error: unknown) => (error as { status: number }).status === 404);
  assert.equal(turnRequests, 2, 'ownership failure is surfaced without creating a replacement conversation');

  let invalidBearerCalls = 0;
  useAuthStore.setState({ accessToken: 'invalid', refreshToken: async () => null });
  globalThis.fetch = async (input, init) => {
    invalidBearerCalls += 1;
    assert.equal(authorization(init), 'Bearer invalid');
    assert.match(String(input), /\/skills$/);
    return json({ error: { code: 'UNAUTHENTICATED' } }, 401);
  };
  await assert.rejects(getChatV2Skills());
  assert.equal(invalidBearerCalls, 1, 'invalid bearer never downgrades to guest');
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

console.log("aiChatV2 auth/session retry tests passed");
