import assert from "node:assert/strict";

import { getChatV2Capabilities } from "../src/lib/api/aiChatV2";
import { apiClient } from "../src/lib/api/client";
import { useAuthStore } from "../src/lib/store/authStore";

const originalAdapter = apiClient.defaults.adapter;
const originalAuthState = useAuthStore.getState();
const originalLocalStorage = globalThis.localStorage;
const originalFetch = globalThis.fetch;

Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: () => null },
});

try {
  let refreshAuthorization: string | undefined;
  let chatAttempts = 0;
  globalThis.fetch = async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/core/health/")) {
      return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
    }
    if (url.endsWith("/capabilities")) {
      chatAttempts += 1;
      if (chatAttempts === 1) return new Response(JSON.stringify({ detail: "expired" }), { status: 401 });
      return new Response(JSON.stringify({ capabilities: [] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    throw new Error(`unexpected Chat fetch: ${url}`);
  };
  useAuthStore.setState({ accessToken: "expired-access-token" });
  apiClient.defaults.adapter = async (config) => {
    const headers = config.headers as { get?: (name: string) => string | undefined; Authorization?: string } | undefined;
    refreshAuthorization = headers?.get?.("Authorization") ?? headers?.Authorization;
    assert.match(String(config.url), /\/auth\/refresh\/$/);
    return {
      data: { access: "fresh-access-token" },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    };
  };

  const capabilities = await getChatV2Capabilities();

  assert.deepEqual(capabilities, []);
  assert.equal(chatAttempts, 2, "an expired Chat request is replayed exactly once after refresh");
  assert.equal(refreshAuthorization, undefined, "refresh must not send an expired Bearer token");
  assert.equal(useAuthStore.getState().accessToken, "fresh-access-token");
} finally {
  apiClient.defaults.adapter = originalAdapter;
  globalThis.fetch = originalFetch;
  useAuthStore.setState({
    user: originalAuthState.user,
    accessToken: originalAuthState.accessToken,
    isAuthenticated: originalAuthState.isAuthenticated,
    isLoading: originalAuthState.isLoading,
    refreshToken: originalAuthState.refreshToken,
  });
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: originalLocalStorage,
  });
}

console.log("api client refresh authorization tests passed");
