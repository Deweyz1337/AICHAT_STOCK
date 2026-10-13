import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

import { build } from '../../../frontend/node_modules/esbuild/lib/main.js'
import { chromium } from '../../../frontend/node_modules/playwright/index.mjs'

const harnessDir = path.dirname(fileURLToPath(import.meta.url))
const repoRoot = path.resolve(harnessDir, '../../..')
const entry = path.join(harnessDir, 'entry.tsx')
const bundle = path.join(harnessDir, 'bundle.js')
const html = path.join(harnessDir, 'index.html')
const chromePath = 'C:/Program Files/Google/Chrome/Application/chrome.exe'

await build({
    absWorkingDir: repoRoot,
    entryPoints: [entry],
    outfile: bundle,
    bundle: true,
    platform: 'browser',
    format: 'iife',
    target: ['chrome120'],
    jsx: 'automatic',
    nodePaths: [path.join(repoRoot, 'frontend', 'node_modules')],
    define: { 'import.meta.env': '{}' },
    sourcemap: false,
    logLevel: 'silent',
})

const initScript = String.raw`
(() => {
  const PREFIX = 'r4-offline-harness:';
  function readEnvelope() {
    try {
      if (!window.name.startsWith(PREFIX)) return { session: {}, local: {}, mock: null };
      return JSON.parse(window.name.slice(PREFIX.length));
    } catch { return { session: {}, local: {}, mock: null }; }
  }
  function writeEnvelope(value) { window.name = PREFIX + JSON.stringify(value); }
  function storage(namespace) {
    return {
      getItem(key) { const value = readEnvelope()[namespace][key]; return value == null ? null : String(value); },
      setItem(key, value) { const env = readEnvelope(); env[namespace][key] = String(value); writeEnvelope(env); },
      removeItem(key) { const env = readEnvelope(); delete env[namespace][key]; writeEnvelope(env); },
      clear() { const env = readEnvelope(); env[namespace] = {}; writeEnvelope(env); },
      key(index) { return Object.keys(readEnvelope()[namespace])[index] || null; },
      get length() { return Object.keys(readEnvelope()[namespace]).length; },
    };
  }
  try { Object.defineProperty(window, 'sessionStorage', { configurable: true, value: storage('session') }); } catch {}
  try { Object.defineProperty(window, 'localStorage', { configurable: true, value: storage('local') }); } catch {}

  let envelope = readEnvelope();
  let state = envelope.mock || {
    mode: 'complete', revalidateMs: 60000, counter: 0, requests: [], turns: {},
    conversations: {}, revoked: [], progressSent: [], lastTurnId: null,
  };
  const deferredResolvers = [];
  const persist = () => { const env = readEnvelope(); env.mock = state; writeEnvelope(env); };
  const json = (data, status = 200) => new Response(JSON.stringify(data), {
    status, headers: { 'Content-Type': 'application/json' },
  });
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const terminal = (turn) => ['completed', 'failed', 'cancelled'].includes(turn.status);
  function complete(turn) {
    turn.status = 'completed';
    turn.sequence = 3;
    turn.answer = {
      state: 'full', capability_id: 'complex_question_answer',
      text: 'Authoritative answer for ' + turn.turn_id + '.',
      claims: [{ claim_id: 'claim-' + turn.turn_id, evidence_ids: ['receipt-' + turn.turn_id] }],
      routing: {
        selected_routes: ['R4'],
        presentation: { version: 'answer-content-v1', blocks: [{
          type: 'evidence', role: 'direct', evidence_ids: ['receipt-' + turn.turn_id],
        }] },
      },
    };
    turn.evidence = [{
      evidence_id: 'receipt-' + turn.turn_id, source_type: 'R1', source_ref: 'SSI-2024',
      claim_scope: 'metric:operating_revenue:SSI:2024',
      metadata: { source_file: 'BCTC SSI 2024.pdf', page: '8' },
    }];
    turn.complex_revalidate_at = new Date(Date.now() + state.revalidateMs).toISOString();
    persist();
  }
  function redact(turn) {
    const result = clone(turn);
    result.answer = null;
    result.evidence = [];
    result.error = { code: 'SOURCE_AUTHORIZATION_CHANGED', message: 'Source authorization changed.' };
    delete result.complex_revalidate_at;
    return result;
  }
  function record(method, pathname) {
    state.requests.push({ method, pathname });
    persist();
  }
  function parseBody(init) {
    try { return init && typeof init.body === 'string' ? JSON.parse(init.body) : {}; }
    catch { return {}; }
  }
  function sse(turn) {
    if (turn.mock_mode !== 'complete' || state.progressSent.includes(turn.turn_id)) return '';
    state.progressSent.push(turn.turn_id);
    persist();
    const meta = JSON.stringify({ capability_id: 'complex_question_answer', phase: 'queued' });
    const token = JSON.stringify({ token: 'temporary progress text ' + turn.turn_id });
    return 'id: 1\nevent: meta\ndata: ' + meta + '\n\nid: 2\nevent: token\ndata: ' + token + '\n\n';
  }
  const capabilities = [{
    capability_id: 'complex_question_answer', version: 'r4-test', title: 'Complex Chat',
    status: 'enabled', execution_mode: 'async', source_class: 'governed', owner: 'offline',
    max_steps: 1, max_llm_calls: 1, release_train: 'R4',
  }];
  window.__mockChat = {
    reset() {
      state = { mode: 'complete', revalidateMs: 60000, counter: 0, requests: [], turns: {},
        conversations: {}, revoked: [], progressSent: [], lastTurnId: null };
      deferredResolvers.length = 0;
      persist();
    },
    setMode(mode, revalidateMs = 60000) { state.mode = mode; state.revalidateMs = revalidateMs; persist(); },
    setRevoked(turnId, value) {
      const set = new Set(state.revoked);
      if (value) set.add(turnId); else set.delete(turnId);
      state.revoked = [...set]; persist();
    },
    completeDeferred() {
      const turn = state.turns[state.lastTurnId];
      const resolve = deferredResolvers.pop();
      if (!turn || !resolve) throw new Error('No deferred create request is pending.');
      complete(turn);
      resolve(json(clone(turn)));
    },
    get requests() { return clone(state.requests); },
    get lastTurnId() { return state.lastTurnId; },
    turnGetCount(turnId) {
      return state.requests.filter((item) => item.method === 'GET' && item.pathname === '/api/v2/ai/chat/turns/' + turnId).length;
    },
  };

  window.fetch = async (input, init = {}) => {
    const href = typeof input === 'string' ? input : input.url;
    const url = new URL(href, 'http://offline.invalid');
    const method = String(init.method || (typeof input === 'object' && input.method) || 'GET').toUpperCase();
    const pathname = url.pathname;
    record(method, pathname);
    // Every fetch is served in this page. Unknown requests fail closed instead of reaching a service.
    if (pathname === '/api/v1/core/health/' && method === 'GET') return json({ healthy: true });
    if (pathname === '/api/v2/ai/chat/capabilities' && method === 'GET') return json({ capabilities });
    if (pathname === '/api/v2/ai/chat/turns' && method === 'POST') {
      const body = parseBody(init);
      const turnId = 'offline-turn-' + (++state.counter);
      const conversationId = body.conversation_id || 'offline-conversation-' + (window.__chatHarness?.ownerId?.() || 1);
      const turn = {
        turn_id: turnId, conversation_id: conversationId, input_text: body.text || '',
        status: 'queued', sequence: 0, capability_id: 'complex_question_answer', answer: null,
        error: null, evidence: [], events_url: '/api/v2/ai/chat/turns/' + turnId + '/events',
        mock_mode: state.mode,
      };
      state.turns[turnId] = turn;
      state.lastTurnId = turnId;
      state.conversations[conversationId] ||= [];
      state.conversations[conversationId].push(turnId);
      persist();
      if (turn.mock_mode === 'defer') {
        return new Promise((resolve) => deferredResolvers.push(resolve));
      }
      return json(clone(turn));
    }
    const listMatch = pathname.match(/^\/api\/v2\/ai\/chat\/conversations\/([^/]+)\/turns$/);
    if (listMatch && method === 'GET') {
      const conversationId = decodeURIComponent(listMatch[1]);
      const turns = (state.conversations[conversationId] || []).map((id) => clone(state.turns[id]));
      return json({ turns, pagination: { limit: 50, offset: 0, next_offset: null, has_more: false } });
    }
    const eventMatch = pathname.match(/^\/api\/v2\/ai\/chat\/turns\/([^/]+)\/events$/);
    if (eventMatch && method === 'GET') {
      const turn = state.turns[decodeURIComponent(eventMatch[1])];
      if (!turn) return json({ error: { code: 'NOT_FOUND' } }, 404);
      return new Response(sse(turn), { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
    }
    const cancelMatch = pathname.match(/^\/api\/v2\/ai\/chat\/turns\/([^/]+)\/cancel$/);
    if (cancelMatch && method === 'POST') {
      const turn = state.turns[decodeURIComponent(cancelMatch[1])];
      if (!turn) return json({ error: { code: 'NOT_FOUND' } }, 404);
      turn.status = 'cancelled'; turn.answer = null; turn.evidence = []; turn.sequence += 1;
      persist(); return json(clone(turn));
    }
    const turnMatch = pathname.match(/^\/api\/v2\/ai\/chat\/turns\/([^/]+)$/);
    if (turnMatch && method === 'GET') {
      const turn = state.turns[decodeURIComponent(turnMatch[1])];
      if (!turn) return json({ error: { code: 'NOT_FOUND' } }, 404);
      if (turn.mock_mode === 'complete' && turn.status === 'queued') complete(turn);
      if (state.revoked.includes(turn.turn_id)) return json(redact(turn));
      return json(clone(turn));
    }
    return json({ error: { code: 'UNEXPECTED_OFFLINE_REQUEST', message: pathname } }, 599);
  };
})();
`

async function openHarness(browser) {
    const context = await browser.newContext({ serviceWorkers: 'block' })
    const page = await context.newPage()
    const browserRequests = []
    page.on('request', (request) => browserRequests.push(request.url()))
    await page.addInitScript({ content: initScript })
    await page.goto(`${pathToFileURL(html).href}?owner=1`)
    await page.waitForFunction(() => {
        const input = document.querySelector('input')
        return Boolean((window).__chatHarness && input && !input.disabled)
    }, null, { timeout: 10000 })
    return { context, page, browserRequests }
}

async function sendQuestion(page, question) {
    await page.locator('input').first().fill(question)
    await page.locator('footer button').last().click()
}

function assertOnlyChatApi(requests) {
    assert.ok(requests.length > 0, 'the actual hook made intercepted API requests')
    for (const request of requests) {
        assert.ok(
            request.pathname.startsWith('/api/v2/ai/chat/') || request.pathname === '/api/v1/core/health/',
            `unexpected API route: ${request.method} ${request.pathname}`,
        )
        assert.ok(!/research|report/i.test(request.pathname), `research/report endpoint was called: ${request.pathname}`)
    }
}

function assertNoResearchReportUi(textContent) {
    assert.doesNotMatch(textContent, /ResearchSourceEntry|Research Report|Research Sources/i)
}

const browser = await chromium.launch({
    headless: true,
    executablePath: chromePath,
    args: [
        '--disable-background-networking', '--disable-component-update', '--disable-sync',
        '--no-first-run', '--host-resolver-rules=MAP * ~NOTFOUND',
    ],
})

const results = []
try {
    // Actual panel/hook: progress is visible only until the completed GET snapshot wins.
    {
        const { context, page, browserRequests } = await openHarness(browser)
        try {
            await page.evaluate(() => window.__mockChat.reset())
            await page.evaluate(() => window.__mockChat.setMode('complete', 60000))
            await sendQuestion(page, 'Analyze SSI revenue quality across two years')
            await page.getByText(/Authoritative answer for offline-turn-1/).waitFor({ timeout: 10000 })
            assert.equal(await page.getByText(/temporary progress text/).count(), 0)
            assert.equal(await page.locator('article').last().getByText(/R4/).count(), 1)
            await page.locator('summary').filter({ hasText: 'Sources and data scope' }).first().click()
            assert.match(await page.locator('body').innerText(), /BCTC SSI 2024\.pdf/)

            const requests = await page.evaluate(() => window.__mockChat.requests)
            assertOnlyChatApi(requests)
            assertNoResearchReportUi(await page.locator('body').innerText())

            // The owner-scoped transcript pointer survives a page reload and rehydrates from GET history.
            await page.reload()
            await page.waitForFunction(() => {
                const input = document.querySelector('input')
                return Boolean((window).__chatHarness && input && !input.disabled)
            }, null, { timeout: 10000 })
            await page.getByText(/Authoritative answer for offline-turn-1/).waitFor({ timeout: 10000 })
            assert.match(await page.locator('body').innerText(), /Analyze SSI revenue quality across two years/)
            await page.locator('summary').filter({ hasText: 'Sources and data scope' }).first().click()

            // A focus revalidation with revoked rights immediately removes both answer text and its citation UI.
            const turnId = await page.evaluate(() => window.__mockChat.lastTurnId)
            await page.evaluate((id) => window.__mockChat.setRevoked(id, true), turnId)
            await page.evaluate(() => window.dispatchEvent(new Event('focus')))
            await page.getByText(/Authoritative answer for offline-turn-1/).waitFor({ state: 'detached', timeout: 10000 })
            assert.equal(await page.getByText(/BCTC SSI 2024\.pdf/).count(), 0)
            assertNoResearchReportUi(await page.locator('body').innerText())

            // The next answer has a short server deadline; expiry alone re-fetches and redacts revoked evidence.
            await page.locator('header button').last().click()
            await page.evaluate(() => window.__mockChat.setMode('complete', 900))
            await sendQuestion(page, 'Check SSI source rights at the deadline')
            await page.getByText(/Authoritative answer for offline-turn-2/).waitFor({ timeout: 10000 })
            const secondTurnId = await page.evaluate(() => window.__mockChat.lastTurnId)
            const priorGets = await page.evaluate((id) => window.__mockChat.turnGetCount(id), secondTurnId)
            await page.evaluate((id) => window.__mockChat.setRevoked(id, true), secondTurnId)
            await page.getByText(/Authoritative answer for offline-turn-2/).waitFor({ state: 'detached', timeout: 10000 })
            await page.waitForFunction(({ id, count }) => window.__mockChat.turnGetCount(id) > count,
                { id: secondTurnId, count: priorGets }, { timeout: 10000 })
            assert.equal(await page.getByText(/BCTC SSI 2024\.pdf/).count(), 0)
            assertOnlyChatApi(await page.evaluate(() => window.__mockChat.requests))
            assert.ok(browserRequests.every((url) => url.startsWith('file://')), 'browser made no network request')
            results.push('PASS actual panel/hook: queued progress, authoritative GET, transcript reload, focus/deadline revocation, Chat-only routes/UI')
        } finally {
            await context.close()
        }
    }

    // Actual cancel path remains scoped to Chat v2 and reaches the server cancellation endpoint.
    {
        const { context, page, browserRequests } = await openHarness(browser)
        try {
            await page.evaluate(() => window.__mockChat.reset())
            await page.evaluate(() => window.__mockChat.setMode('cancel', 60000))
            await sendQuestion(page, 'Cancel an in-flight complex Chat question')
            await page.waitForFunction(() => window.__mockChat.requests.some((item) => item.pathname.endsWith('/events')),
                null, { timeout: 10000 })
            await page.getByRole('button', { name: 'Stop' }).click()
            await page.getByText(/stopped/).waitFor({ timeout: 10000 })
            assert.equal(await page.getByText(/Authoritative answer/).count(), 0)
            const requests = await page.evaluate(() => window.__mockChat.requests)
            assert.ok(requests.some((item) => item.method === 'POST' && /\/cancel$/.test(item.pathname)))
            assertOnlyChatApi(requests)
            assert.ok(browserRequests.every((url) => url.startsWith('file://')))
            results.push('PASS actual panel/hook: cancellation request and terminal stopped state')
        } finally {
            await context.close()
        }
    }

    // An old owner's unresolved create response cannot repopulate the new owner's transcript.
    {
        const { context, page, browserRequests } = await openHarness(browser)
        try {
            await page.evaluate(() => window.__mockChat.reset())
            await page.evaluate(() => window.__mockChat.setMode('defer', 60000))
            await sendQuestion(page, 'OLD OWNER PRIVATE QUESTION')
            await page.waitForFunction(() => window.__mockChat.requests.some((item) => item.method === 'POST' && item.pathname.endsWith('/turns')),
                null, { timeout: 10000 })
            assert.match(await page.locator('body').innerText(), /OLD OWNER PRIVATE QUESTION/)

            await page.evaluate(() => window.__chatHarness.setOwner(2))
            await page.getByText(/OLD OWNER PRIVATE QUESTION/).waitFor({ state: 'detached', timeout: 10000 })
            await page.evaluate(() => window.__mockChat.completeDeferred())
            await page.waitForTimeout(100)
            assert.equal(await page.evaluate(() => window.__chatHarness.ownerId()), 2)
            assert.doesNotMatch(await page.locator('body').innerText(), /OLD OWNER PRIVATE QUESTION|Authoritative answer for offline-turn-1/)
            assertOnlyChatApi(await page.evaluate(() => window.__mockChat.requests))
            assert.ok(browserRequests.every((url) => url.startsWith('file://')))
            results.push('PASS actual panel/hook: owner switch hides old content and fences late create response')
        } finally {
            await context.close()
        }
    }
} finally {
    await browser.close()
}

console.log(`Offline browser checks: ${results.length} PASS, 0 FAIL`)
for (const result of results) console.log(result)
console.log('Scope: installed Chrome + real React panel/hook; fake in-page Chat HTTP responses only; no server, provider, research endpoint, or external network.')
