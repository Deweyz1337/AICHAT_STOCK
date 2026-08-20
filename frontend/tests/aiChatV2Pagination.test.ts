import assert from "node:assert/strict";

import {
  listChatV2ConversationTurnsPage,
  listChatV2ConversationsPage,
} from "../src/lib/api/aiChatV2";

const originalFetch = globalThis.fetch;

function json(value: unknown): Response {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

try {
  const requests: string[] = [];
  globalThis.fetch = async (input: RequestInfo | URL) => {
    const url = String(input);
    requests.push(url);
    if (url.endsWith("/core/health/")) return json({ status: "ok" });
    if (url.includes("/conversations/conversation-1/turns")) {
      return json({
        turns: [],
        pagination: { limit: 3, offset: 6, next_offset: null, has_more: false },
      });
    }
    if (url.includes("/conversations")) {
      return json({
        conversations: [],
        pagination: { limit: 2, offset: 4, next_offset: 6, has_more: true },
      });
    }
    throw new Error(`unexpected request: ${url}`);
  };

  const conversations = await listChatV2ConversationsPage({ limit: 2, offset: 4 });
  const turns = await listChatV2ConversationTurnsPage("conversation-1", { limit: 3, offset: 6 });

  assert.deepEqual(conversations.pagination, { limit: 2, offset: 4, next_offset: 6, has_more: true });
  assert.deepEqual(turns.pagination, { limit: 3, offset: 6, next_offset: null, has_more: false });
  assert.ok(requests.some((url) => url.endsWith("/conversations?limit=2&offset=4")));
  assert.ok(requests.some((url) => url.endsWith("/conversations/conversation-1/turns?limit=3&offset=6")));
} finally {
  globalThis.fetch = originalFetch;
}

console.log("aiChatV2 pagination contract tests passed");
