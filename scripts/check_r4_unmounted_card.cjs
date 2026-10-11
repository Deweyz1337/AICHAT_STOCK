// Isolated browser acceptance for the unmounted ResearchJobCard component.
// The only served assets are this run's generated HTML and private bundle.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const FRONTEND = path.join(ROOT, 'frontend');
const COMPONENT = path.join(FRONTEND, 'src', 'pages', 'company', 'ResearchJobCard.tsx');
const RUNS_ROOT = path.join(ROOT, 'output', 'r4_sustained_20261011_to20261012', 'native_surface', 'component_runs');
const RUNTIME_KEYS = [
  'PATH', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'TEMP', 'TMP',
  'TMPDIR', 'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH', 'APPDATA', 'LOCALAPPDATA',
];

const JOB_ID = '11111111-1111-4111-8111-111111111111';
const JOB_ID_2 = '22222222-2222-4222-8222-222222222222';
const REQUEST_HASH = 'a'.repeat(64);
const CONTENT_HASH = 'b'.repeat(64);
const REPORT_TEXT = 'SYNTHETIC PRIVATE REPORT';
const OWNER_A = 'owner-A';
const OWNER_B = 'owner-B';
const DEFAULT_REQUEST = Object.freeze({
  question: 'Synthetic request for native surface checks?',
  entity_ids: ['urn:SSI', 'urn:SSI:child'],
  as_of: '2026-10-08',
  period_start: '2025-01-01',
  period_end: '2025-12-31',
});

function safeEnv(tempRoot) {
  const result = {};
  for (const key of RUNTIME_KEYS) {
    if (typeof process.env[key] === 'string') result[key] = process.env[key];
  }
  if (tempRoot) {
    result.TEMP = tempRoot;
    result.TMP = tempRoot;
    result.TMPDIR = tempRoot;
  }
  return result;
}

function sanitizeProcessEnvironment(tempRoot) {
  const allowed = safeEnv(tempRoot);
  for (const key of Object.keys(process.env)) delete process.env[key];
  Object.assign(process.env, allowed);
  return allowed;
}

function assertContained(target, boundary, { allowMissingFinal = false } = {}) {
  const absoluteBoundary = path.resolve(boundary);
  const absoluteTarget = path.resolve(target);
  const relative = path.relative(absoluteBoundary, absoluteTarget);
  assert(relative && relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative),
    'generated test path escaped its trusted parent');
  let current = absoluteBoundary;
  const boundaryInfo = fs.lstatSync(current);
  assert(!boundaryInfo.isSymbolicLink(), 'trusted output parent is a reparse point');
  const boundaryReal = fs.realpathSync(current);
  for (const part of relative.split(path.sep)) {
    current = path.join(current, part);
    let info;
    try { info = fs.lstatSync(current); }
    catch (error) {
      if (allowMissingFinal && error.code === 'ENOENT' && current === absoluteTarget) return absoluteTarget;
      throw error;
    }
    assert(!info.isSymbolicLink(), 'generated test path contains a reparse point');
    const real = fs.realpathSync(current);
    const realRelative = path.relative(boundaryReal, real);
    assert(realRelative && realRelative !== '..' && !realRelative.startsWith(`..${path.sep}`)
      && !path.isAbsolute(realRelative), 'resolved test path escaped its trusted parent');
  }
  return absoluteTarget;
}

function ensureDirectory(target, boundary) {
  const checked = assertContained(target, boundary, { allowMissingFinal: true });
  if (!fs.existsSync(checked)) fs.mkdirSync(checked);
  return assertContained(checked, boundary);
}

function createRunDirectory() {
  const output = ensureDirectory(path.join(ROOT, 'output'), ROOT);
  const sustained = ensureDirectory(path.join(output, 'r4_sustained_20261011_to20261012'), output);
  const surface = ensureDirectory(path.join(sustained, 'native_surface'), sustained);
  const runs = ensureDirectory(RUNS_ROOT, surface);
  const runDir = path.join(runs, crypto.randomUUID());
  fs.mkdirSync(assertContained(runDir, runs, { allowMissingFinal: true }));
  return assertContained(runDir, runs);
}

function writeNew(filePath, contents, runDir) {
  const checked = assertContained(filePath, runDir, { allowMissingFinal: true });
  fs.writeFileSync(checked, contents, { flag: 'wx' });
}

function responseData(status, body, contentType = 'application/json') {
  return {
    status,
    body: typeof body === 'string' ? body : JSON.stringify(body),
    contentType,
  };
}

function capabilities() {
  return {
    schema_version: 'research-capabilities/v1', enabled: true, fixture_only: false,
    live_enabled: true, preparation_enabled: false, unavailable_reason: null,
  };
}

function runSnapshot(jobId = JOB_ID, state = 'queued', cancelRequested = false) {
  return {
    schema_version: 'research-run/v1', run_id: jobId, request_hash: REQUEST_HASH,
    plan_version: 1, state, cancellation_epoch: cancelRequested ? 1 : 0,
    cancel_requested: cancelRequested, answer_state: state === 'completed' ? 'full' : null,
  };
}

function statusBody({
  jobId = JOB_ID, state = 'queued', after = 0, sequence = after,
  latest = sequence, hasMore = false, cancelRequested = false, events = [],
} = {}) {
  return {
    schema_version: 'research-status/v1',
    job: runSnapshot(jobId, state, cancelRequested),
    sequence, latest_sequence: latest, has_more: hasMore, error_code: '', events,
  };
}

function artifactBody(jobId = JOB_ID, renderedText = REPORT_TEXT) {
  return {
    manifest: {
      schema_version: 'research-artifact/v1', run_id: jobId, request_hash: REQUEST_HASH,
      plan_version: 1, as_of: '2026-10-08', answer_state: 'full', findings: [], evidence: [],
      missing_obligations: [], limitations: [], model_version: 'synthetic-model-label',
      fixture: false, policy_version: 'synthetic-policy/v1', validator_version: 'synthetic-validator/v1',
    },
    content_hash: CONTENT_HASH,
    rendered_text: renderedText,
  };
}

function admissionBody(jobId = JOB_ID) {
  return {
    schema_version: 'research-admission/v1', job_id: jobId, state: 'accepted',
    duplicate: false, fixture: false,
    estimate: { currency: 'internal_credit', reserved_allowance: '10', eta_seconds: null },
  };
}

function semanticObject(request) {
  return {
    schema_version: 'research-request/v1',
    question: request.question,
    entity_ids: [...request.entity_ids].sort(),
    as_of: request.as_of,
    period_start: request.period_start,
    period_end: request.period_end,
    answer_kind: 'factual_memo',
    horizon_months: null,
    locale: 'vi',
    timezone: 'Asia/Ho_Chi_Minh',
  };
}

function fingerprint(request) {
  return crypto.createHash('sha256').update(JSON.stringify(semanticObject(request)), 'utf8').digest('hex');
}

function storagePrefix(principalId) {
  return `r4-research:v2:${encodeURIComponent(principalId)}:`;
}

function makeEntryScript() {
  const componentPath = COMPONENT.replaceAll('\\', '/');
  return `
    import { createElement } from 'react';
    import { createRoot } from 'react-dom/client';
    import { ResearchJobCard } from ${JSON.stringify(componentPath)};
    const w = window;
    w.__apiHarness.installTimers();
    const root = createRoot(document.getElementById('root'));
    w.__r4render = (props) => root.render(createElement(ResearchJobCard, props));
    w.__r4unmount = () => root.unmount();
    w.__r4render(w.__INITIAL_PROPS__);
  `;
}

function makeHtml(initialProps) {
  const propsJson = JSON.stringify(initialProps).replaceAll('<', '\\u003c');
  return `<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body><main id="root"></main>
<script>
(() => {
  const w = window;
  const calls = [];
  const replies = [];
  const deferred = new Map();
  const timers = new Map();
  let nextTimer = 1;
  let nextDeferred = 1;
  const capabilityPath = '/api/v2/ai/research-capabilities';
  const makeResponse = (spec) => new Response(spec.body, {
    status: spec.status,
    headers: { 'Content-Type': spec.contentType || 'application/json' },
  });
  const pathOf = (input) => {
    const raw = typeof input === 'string' ? input : input.url;
    const parsed = new URL(raw, location.href);
    return parsed.pathname + parsed.search;
  };
  const matches = (rule, method, path) => rule.method === method
    && (rule.path === path || (!rule.path.includes('?') && rule.path === path.split('?')[0]));
  const api = {
    calls,
    replies,
    timers,
    replyNext(method, path, spec) { replies.push({ method, path, kind: 'reply', spec }); },
    deferNext(method, path) {
      let resolve; let reject;
      const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
      const token = String(nextDeferred++);
      deferred.set(token, { promise, resolve, reject });
      replies.push({ method, path, kind: 'defer', token });
      return token;
    },
    resolve(token, spec) {
      const item = deferred.get(String(token));
      if (!item) throw new Error('unknown deferred response');
      deferred.delete(String(token));
      item.resolve(makeResponse(spec));
    },
    reject(token) {
      const item = deferred.get(String(token));
      if (!item) throw new Error('unknown deferred response');
      deferred.delete(String(token));
      item.reject(new TypeError('synthetic network loss'));
    },
    installTimers() {
      w.setTimeout = (callback, delay = 0) => {
        const id = nextTimer++;
        timers.set(id, { callback, delay });
        return id;
      };
      w.clearTimeout = (id) => { timers.delete(id); };
    },
    timerDelays() { return [...timers.values()].map(item => item.delay).sort((a, b) => a - b); },
    async runTimer(maxDelay) {
      const selected = [...timers.entries()].sort((a, b) => a[1].delay - b[1].delay)
        .find(([, item]) => item.delay <= maxDelay);
      if (!selected) return null;
      const [id, item] = selected;
      timers.delete(id);
      item.callback();
      await Promise.resolve();
      return item.delay;
    },
  };
  w.__apiHarness = api;
  w.fetch = (input, init = {}) => {
    const path = pathOf(input);
    const method = String(init.method || (typeof input === 'string' ? 'GET' : input.method) || 'GET').toUpperCase();
    const headers = new Headers(init.headers || (typeof input === 'string' ? undefined : input.headers));
    const call = { method, path, body: init.body === undefined ? null : String(init.body),
      headers: Object.fromEntries(headers.entries()) };
    calls.push(call);
    const index = replies.findIndex(rule => matches(rule, method, path));
    if (index >= 0) {
      const rule = replies.splice(index, 1)[0];
      if (rule.kind === 'defer') return deferred.get(rule.token).promise;
      return Promise.resolve(makeResponse(rule.spec));
    }
    if (path === capabilityPath) {
      return Promise.resolve(makeResponse({
        status: 200,
        body: JSON.stringify({
          schema_version: 'research-capabilities/v1', enabled: true, fixture_only: false,
          live_enabled: true, preparation_enabled: false, unavailable_reason: null,
        }),
        contentType: 'application/json',
      }));
    }
    return Promise.resolve(makeResponse({
      status: 599, body: JSON.stringify({ error_code: 'unexpected_request' }), contentType: 'application/json',
    }));
  };
})();
window.__INITIAL_PROPS__ = ${propsJson};
</script>
<script src="/card.bundle.js"></script>
</body></html>`;
}

async function waitForCalls(page, method, path, count, timeout = 3000) {
  await page.waitForFunction(({ method, path, count }) => window.__apiHarness.calls.filter(call =>
    call.method === method && (call.path === path || (!path.includes('?') && call.path.split('?')[0] === path))).length >= count,
  { method, path, count }, { timeout });
}

async function calls(page) {
  return page.evaluate(() => window.__apiHarness.calls.map(call => ({ ...call })));
}

async function storage(page) {
  return page.evaluate(() => {
    const result = [];
    for (let index = 0; index < localStorage.length; index += 1) {
      const key = localStorage.key(index);
      if (key !== null) result.push([key, localStorage.getItem(key)]);
    }
    return result;
  });
}

async function replyNext(page, method, path, spec) {
  await page.evaluate(({ method, path, spec }) => window.__apiHarness.replyNext(method, path, spec),
    { method, path, spec });
}

async function deferNext(page, method, path) {
  return page.evaluate(({ method, path }) => window.__apiHarness.deferNext(method, path), { method, path });
}

async function respondDeferred(page, token, spec) {
  await page.evaluate(({ token, spec }) => window.__apiHarness.resolve(token, spec), { token, spec });
}

async function failDeferred(page, token) {
  await page.evaluate(token => window.__apiHarness.reject(token), token);
}

async function runTimer(page, maxDelay) {
  return page.evaluate(delay => window.__apiHarness.runTimer(delay), maxDelay);
}

async function timerDelays(page) {
  return page.evaluate(() => window.__apiHarness.timerDelays());
}

async function waitEnabledStart(page, label = 'Tạo báo cáo nghiên cứu') {
  const button = page.getByRole('button', { name: label, exact: true });
  await button.waitFor({ state: 'visible' });
  await page.waitForFunction((name) => {
    const buttons = [...document.querySelectorAll('button')];
    const target = buttons.find(button => button.textContent.trim() === name);
    return Boolean(target && !target.disabled);
  }, label, { timeout: 4000 });
  return button;
}

async function openPage(serverBase, externalRequests,
  props = { principalId: OWNER_A, csrfToken: 'synthetic-csrf', request: DEFAULT_REQUEST },
  { seedStorage = {}, holdInitialFingerprint = false, waitForStart = true } = {}) {
  const { chromium } = require(path.join(FRONTEND, 'node_modules', '@playwright', 'test'));
  const context = await openPage.browser.newContext({ serviceWorkers: 'block', viewport: { width: 1000, height: 760 } });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin === serverBase && ['/', '/card.bundle.js', '/favicon.ico'].includes(url.pathname)) {
      return route.continue();
    }
    externalRequests.push(url.href);
    return route.abort();
  });
  const page = await context.newPage();
  await page.addInitScript(({ seed, holdDigest }) => {
    for (const [key, value] of Object.entries(seed)) localStorage.setItem(key, value);
    if (!holdDigest) return;
    const originalDigest = window.crypto.subtle.digest.bind(window.crypto.subtle);
    const held = [];
    let holdNext = true;
    Object.defineProperty(window.crypto.subtle, 'digest', {
      configurable: true,
      value(algorithm, data) {
        if (holdNext) {
          holdNext = false;
          return new Promise((resolve, reject) => held.push({ algorithm, data, resolve, reject }));
        }
        return originalDigest(algorithm, data);
      },
    });
    window.__r4ReleaseHeldDigests = () => {
      const pending = held.splice(0);
      for (const item of pending) originalDigest(item.algorithm, item.data).then(item.resolve, item.reject);
      return pending.length;
    };
  }, { seed: seedStorage, holdDigest: holdInitialFingerprint });
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  const actualClose = context.close.bind(context);
  context.close = async (...args) => {
    const label = String(openPage.caseName || 'uncategorized').replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 64);
    const imagePath = assertContained(path.join(openPage.runDir, `case-${label}-${crypto.randomUUID()}.png`), openPage.runDir,
      { allowMissingFinal: true });
    try {
      await page.screenshot({ path: imagePath, fullPage: true });
      openPage.screenshots.push({ case: openPage.caseName || 'uncategorized', path: path.relative(ROOT, imagePath).replaceAll('\\', '/') });
    } catch (error) {
      openPage.screenshotErrors.push({ case: openPage.caseName || 'uncategorized', error: String(error) });
    }
    return actualClose(...args);
  };
  try {
    await page.goto(serverBase, { waitUntil: 'load' });
    const defaultProps = { principalId: OWNER_A, csrfToken: 'synthetic-csrf', request: DEFAULT_REQUEST };
    if (JSON.stringify(props) !== JSON.stringify(defaultProps)) {
      await page.evaluate(nextProps => window.__r4render(nextProps), props);
    }
    if (waitForStart) await waitEnabledStart(page);
    else await page.getByRole('button', { name: 'Tạo báo cáo nghiên cứu', exact: true }).waitFor({ state: 'visible' });
    return { context, page, pageErrors };
  } catch (error) {
    await context.close();
    throw error;
  }
}

function componentProps(request = DEFAULT_REQUEST, principalId = OWNER_A) {
  return { principalId, csrfToken: 'synthetic-csrf', request };
}

async function beginCompleted(page, { state = 'completed', jobId = JOB_ID, artifact = artifactBody(jobId) } = {}) {
  await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody(jobId)));
  await replyNext(page, 'GET', `/api/v2/ai/research-jobs/${jobId}`, responseData(200, statusBody({
    jobId, state, sequence: 0, latest: 0, hasMore: false,
  })));
  if (state === 'completed') {
    await replyNext(page, 'GET', `/api/v2/ai/research-jobs/${jobId}/artifact`, responseData(200, artifact));
  }
  await (await waitEnabledStart(page)).click();
  await waitForCalls(page, 'GET', `/api/v2/ai/research-jobs/${jobId}`, 1);
  if (state === 'completed') {
    await page.locator('pre').filter({ hasText: REPORT_TEXT }).waitFor({ state: 'visible' });
  } else {
    await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).waitFor({ state: 'visible' });
  }
}

async function addPendingSentinel(page, principalId = OWNER_A) {
  return page.evaluate(({ principalId }) => {
    const prefix = `r4-research:v2:${encodeURIComponent(principalId)}:`;
    const activeEntry = Array.from({ length: localStorage.length }, (_, index) => localStorage.key(index))
      .filter(key => key && key.startsWith(prefix) && key.includes(':active:'))
      .map(key => [key, JSON.parse(localStorage.getItem(key))])[0];
    if (!activeEntry) throw new Error('expected an active record before denial');
    const active = activeEntry[1];
    const requestId = crypto.randomUUID();
    const body = {
      schema_version: 'research-request/v1', request_id: requestId, idempotency_key: requestId,
      question: 'Synthetic pending sentinel', entity_ids: ['urn:SSI'], as_of: '2026-10-08',
      period_start: '2025-01-01', period_end: '2025-12-31', answer_kind: 'factual_memo',
      horizon_months: null, locale: 'vi', timezone: 'Asia/Ho_Chi_Minh',
    };
    const key = `${prefix}pending:${active.fingerprint}`;
    localStorage.setItem(key, JSON.stringify({
      schema_version: 'r4-pending-research/v1', principal_id: principalId,
      fingerprint: active.fingerprint, intent_json: active.intent_json, transport_body: JSON.stringify(body),
    }));
    return { prefix, activeKey: activeEntry[0], pendingKey: key };
  }, { principalId });
}

async function assertNoCurrentOwnerKeys(page, principalId) {
  const keys = await storage(page);
  assert.equal(keys.some(([key]) => key.startsWith(storagePrefix(principalId))), false,
    `owner-scoped research keys remained for ${principalId}`);
}

async function currentOwnerKeys(page, principalId) {
  return (await storage(page)).filter(([key]) => key.startsWith(storagePrefix(principalId)));
}

async function testDenialClearsCompletedState(open, serverBase, externalRequests, name, spec) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    await beginCompleted(page);
    const records = await addPendingSentinel(page);
    const artifactPath = `/api/v2/ai/research-jobs/${JOB_ID}/artifact`;
    await replyNext(page, 'GET', artifactPath, spec);
    const before = (await calls(page)).length;
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await waitForCalls(page, 'GET', artifactPath, 2);
    await page.waitForFunction(() => !document.querySelector('pre'));
    await page.getByText('Quyền truy cập hoặc nguồn dữ liệu đã thay đổi.', { exact: false }).waitFor();
    await assertNoCurrentOwnerKeys(page, OWNER_A);
    const afterDenial = (await calls(page)).length;
    assert(afterDenial > before);
    assert.equal(await runTimer(page, 60_000), null, 'denial left a completed-artifact timer active');
    await page.waitForTimeout(60);
    assert.equal((await calls(page)).length, afterDenial, 'denial caused another timer request');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
    return { name, owner_keys_removed: true, active_removed: !((await storage(page)).some(([key]) => key === records.activeKey)),
      pending_removed: !((await storage(page)).some(([key]) => key === records.pendingKey)), no_retry_timer: true };
  } finally {
    await context.close();
  }
}

async function testCompletedRecheck(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    await beginCompleted(page);
    assert((await timerDelays(page)).includes(60_000), 'completed rights recheck did not schedule its stated one-minute interval');
    const artifactPath = `/api/v2/ai/research-jobs/${JOB_ID}/artifact`;
    await replyNext(page, 'GET', artifactPath, responseData(200, artifactBody(JOB_ID, 'SYNTHETIC FOCUS REFRESH')));
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await waitForCalls(page, 'GET', artifactPath, 2);
    await page.locator('pre').filter({ hasText: 'SYNTHETIC FOCUS REFRESH' }).waitFor({ state: 'visible' });
    await replyNext(page, 'GET', artifactPath, responseData(200, artifactBody(JOB_ID, 'SYNTHETIC TIMER REFRESH')));
    assert.equal(await runTimer(page, 60_000), 60_000);
    await waitForCalls(page, 'GET', artifactPath, 3);
    await page.locator('pre').filter({ hasText: 'SYNTHETIC TIMER REFRESH' }).waitFor({ state: 'visible' });
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testTwoScheduledArtifactRechecks(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    await beginCompleted(page);
    const artifactPath = `/api/v2/ai/research-jobs/${JOB_ID}/artifact`;
    const initialPosts = (await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length;
    assert.equal(initialPosts, 1);
    assert((await timerDelays(page)).includes(60_000), 'first scheduled rights check was not 60 seconds');

    await replyNext(page, 'GET', artifactPath,
      responseData(200, artifactBody(JOB_ID, 'SYNTHETIC SECOND SCHEDULED REFRESH')));
    assert.equal(await runTimer(page, 60_000), 60_000, 'first scheduled timer was missing');
    await waitForCalls(page, 'GET', artifactPath, 2);
    await page.locator('pre').filter({ hasText: 'SYNTHETIC SECOND SCHEDULED REFRESH' }).waitFor({ state: 'visible' });
    await page.waitForFunction(() => window.__apiHarness.timerDelays().includes(60_000), null, { timeout: 1500 });

    await replyNext(page, 'GET', artifactPath, responseData(403, { error_code: 'source_forbidden' }));
    assert.equal(await runTimer(page, 60_000), 60_000, 'second scheduled rights check was not re-armed');
    await waitForCalls(page, 'GET', artifactPath, 3);
    await page.waitForFunction(() => !document.querySelector('pre'));
    await page.getByText('Quyền truy cập hoặc nguồn dữ liệu đã thay đổi.', { exact: false }).waitFor();
    await assertNoCurrentOwnerKeys(page, OWNER_A);
    assert.deepEqual(await timerDelays(page), [], 'definitive denial left a later timer armed');
    const afterDenial = await calls(page);
    assert.equal(afterDenial.filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length, 1, 'scheduled revalidation caused another admission');
    await page.waitForTimeout(60);
    assert.equal((await calls(page)).length, afterDenial.length, 'denial caused a later timer request');
    assert.equal(await runTimer(page, 60_000), null, 'a third scheduled timer remained after denial');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testGenericConflictAndTransientDenial(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    await beginCompleted(page);
    const artifactPath = `/api/v2/ai/research-jobs/${JOB_ID}/artifact`;
    await replyNext(page, 'GET', artifactPath, responseData(409, { error_code: 'request_conflict' }));
    await page.evaluate(() => window.dispatchEvent(new Event('focus')));
    await waitForCalls(page, 'GET', artifactPath, 2);
    await page.locator('pre').filter({ hasText: REPORT_TEXT }).waitFor({ state: 'visible' });
    assert((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key.includes(':active:')));

    const { context: retryContext, page: retryPage, pageErrors: retryErrors } = await open(serverBase, externalRequests);
    try {
      await replyNext(retryPage, 'POST', '/api/v2/ai/research-jobs', responseData(503, { error_code: 'provider_deferred' }));
      await (await waitEnabledStart(retryPage)).click();
      await waitForCalls(retryPage, 'POST', '/api/v2/ai/research-jobs', 1);
      await retryPage.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).waitFor();
      const pendingKeys = await currentOwnerKeys(retryPage, OWNER_A);
      assert(pendingKeys.some(([key]) => key.includes(':pending:')));
      const timerBefore = (await calls(retryPage)).filter(call => call.method === 'POST').length;
      await retryPage.waitForTimeout(100);
      assert.equal((await calls(retryPage)).filter(call => call.method === 'POST').length, timerBefore,
        'temporary 503 triggered a second POST');
      assert(retryErrors.length === 0, retryErrors.join('\n'));
    } finally {
      await retryContext.close();
    }
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testPendingPostRetryReload(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  let firstBody;
  try {
    const token = await deferNext(page, 'POST', '/api/v2/ai/research-jobs');
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
    firstBody = (await calls(page)).find(call => call.method === 'POST').body;
    await failDeferred(page, token);
    await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).waitFor();
    const pendingEntriesBeforeReload = (await currentOwnerKeys(page, OWNER_A))
      .filter(([key]) => key.startsWith(`${storagePrefix(OWNER_A)}pending:`));
    assert.equal(pendingEntriesBeforeReload.length, 1, 'expected one owner-scoped pending request before reload');
    const [pendingKey, pendingRawBeforeReload] = pendingEntriesBeforeReload[0];
    const pendingBeforeReload = JSON.parse(pendingRawBeforeReload);
    assert.equal(pendingBeforeReload.schema_version, 'r4-pending-research/v1');
    assert.equal(pendingBeforeReload.principal_id, OWNER_A);
    assert.equal(pendingBeforeReload.fingerprint, fingerprint(DEFAULT_REQUEST));
    assert.equal(pendingBeforeReload.intent_json, JSON.stringify(semanticObject(DEFAULT_REQUEST)));
    const savedTransportBody = JSON.parse(pendingBeforeReload.transport_body);
    const originalTransport = JSON.parse(firstBody);
    assert.equal(pendingBeforeReload.transport_body, firstBody, 'saved pending body differs from the first POST bytes');
    assert.equal(savedTransportBody.request_id, originalTransport.request_id);
    assert.equal(savedTransportBody.idempotency_key, originalTransport.idempotency_key);
    assert.equal(savedTransportBody.request_id, savedTransportBody.idempotency_key);
    await page.reload({ waitUntil: 'load' });
    await waitEnabledStart(page, 'Thử lại yêu cầu đang chờ');
    const pendingEntriesAfterReload = (await currentOwnerKeys(page, OWNER_A))
      .filter(([key]) => key.startsWith(`${storagePrefix(OWNER_A)}pending:`));
    assert.deepEqual(pendingEntriesAfterReload, [[pendingKey, pendingRawBeforeReload]],
      'reload did not preserve the exact owner-scoped pending metadata');
    const activeKey = `${storagePrefix(OWNER_A)}active:${pendingBeforeReload.fingerprint}`;
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ jobId: JOB_ID })));
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, { ...admissionBody(), duplicate: true }));
    await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).click();
    await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
    const retryCalls = (await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs');
    assert.equal(retryCalls.length, 1, 'reload retry issued more than one admission POST');
    const retryBody = retryCalls[0].body;
    assert.equal(retryBody, firstBody, 'reload retry changed the saved POST bytes');
    const [first, retry] = [JSON.parse(firstBody), JSON.parse(retryBody)];
    assert.equal(first.idempotency_key, retry.idempotency_key);
    assert.equal(first.request_id, retry.request_id);
    assert.equal(retry.idempotency_key, savedTransportBody.idempotency_key);
    assert.equal(retry.request_id, savedTransportBody.request_id);
    try {
      await page.waitForFunction(({ pendingKey: expectedPendingKey, activeKey: expectedActiveKey,
        principalId, fingerprint: expectedFingerprint, intentJson, jobId }) => {
        if (localStorage.getItem(expectedPendingKey) !== null) return false;
        const raw = localStorage.getItem(expectedActiveKey);
        if (raw === null) return false;
        let active;
        try {
          active = JSON.parse(raw);
        } catch {
          return false;
        }
        return active && active.schema_version === 'r4-active-research/v1'
          && active.principal_id === principalId
          && active.fingerprint === expectedFingerprint
          && active.intent_json === intentJson
          && active.job_id === jobId;
      }, {
        pendingKey, activeKey, principalId: OWNER_A,
        fingerprint: pendingBeforeReload.fingerprint,
        intentJson: pendingBeforeReload.intent_json, jobId: JOB_ID,
      }, { timeout: 5000 });
    } catch (error) {
      const diagnostics = {
        owner_cache: await currentOwnerKeys(page, OWNER_A).catch(readError => [{ error: String(readError) }]),
        calls: await calls(page).catch(readError => [{ error: String(readError) }]),
        visible_text: await page.locator('body').innerText({ timeout: 1000 })
          .then(value => value.slice(0, 5000)).catch(readError => `[unavailable: ${String(readError)}]`),
        page_errors: [...pageErrors],
      };
      error.message = `bounded pending-to-active ACK timed out after 5000ms; diagnostics=${JSON.stringify(diagnostics)}\n${error.message}`;
      throw error;
    }
    await waitForCalls(page, 'GET', statusPath, 1);
    await page.getByText('Đang chờ', { exact: true }).waitFor({ state: 'visible', timeout: 2000 });
    const ownerKeysAfterAck = await currentOwnerKeys(page, OWNER_A);
    assert.equal(ownerKeysAfterAck.some(([key]) => key === pendingKey), false, 'exact pending key remained after ACK');
    assert.equal(ownerKeysAfterAck.some(([key]) => key.includes(':pending:')), false,
      'owner-scoped pending keys remained after ACK');
    const activeEntry = ownerKeysAfterAck.find(([key]) => key === activeKey);
    assert(activeEntry, 'exact active key was absent after ACK');
    const activeAfterAck = JSON.parse(activeEntry[1]);
    assert.deepEqual(activeAfterAck, {
      schema_version: 'r4-active-research/v1', principal_id: OWNER_A,
      fingerprint: pendingBeforeReload.fingerprint, intent_json: pendingBeforeReload.intent_json, job_id: JOB_ID,
    });
    assert(pageErrors.length === 0, pageErrors.join('\n'));
    const retryPostsAfterAck = (await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs');
    assert.equal(retryPostsAfterAck.length, 1, 'admission POST count changed before ACK/status/cache assertions completed');
  } finally {
    await context.close();
  }
}

async function testSemanticIntentKeys(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    const identities = [];
    const submitPending = async () => {
      await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(503, { error_code: 'provider_deferred' }));
      const label = await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).count()
        ? 'Thử lại yêu cầu đang chờ' : 'Tạo báo cáo nghiên cứu';
      const expectedPostCount = (await calls(page)).filter(call => call.method === 'POST'
        && call.path === '/api/v2/ai/research-jobs').length + 1;
      await (await waitEnabledStart(page, label)).click();
      await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', expectedPostCount);
      const call = (await calls(page)).filter(item => item.method === 'POST').at(-1);
      const body = JSON.parse(call.body);
      const records = (await currentOwnerKeys(page, OWNER_A)).filter(([key]) => key.includes(':pending:'))
        .map(([, value]) => JSON.parse(value));
      const record = records.find(item => item.transport_body === call.body);
      assert(record, 'POST did not use its persisted pending record');
      identities.push({ fingerprint: record.fingerprint, body: call.body, idempotency_key: body.idempotency_key });
    };

    await submitPending();
    const initial = identities[0];
    await page.evaluate(props => window.__r4render(props), componentProps({
      ...DEFAULT_REQUEST, entity_ids: [...DEFAULT_REQUEST.entity_ids].reverse(),
    }));
    await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).waitFor();
    await submitPending();
    assert.equal(identities[1].fingerprint, initial.fingerprint, 'entity order changed semantic identity');
    assert.equal(identities[1].idempotency_key, initial.idempotency_key, 'entity order rotated the pending key');
    assert.equal(identities[1].body, initial.body, 'entity order changed exact retry bytes');

    const variants = [
      { name: 'question whitespace', request: { ...DEFAULT_REQUEST, question: `${DEFAULT_REQUEST.question} ` } },
      { name: 'entity set', request: { ...DEFAULT_REQUEST, entity_ids: ['urn:SSI'] } },
      { name: 'as_of', request: { ...DEFAULT_REQUEST, as_of: '2026-10-07' } },
      { name: 'period_start', request: { ...DEFAULT_REQUEST, period_start: '2024-01-01', period_end: '2024-12-31' } },
      { name: 'period_end', request: { ...DEFAULT_REQUEST, period_end: '2025-11-30' } },
    ];
    for (const variant of variants) {
      await page.evaluate(props => window.__r4render(props), componentProps(variant.request));
      await waitEnabledStart(page);
      await submitPending();
      const current = identities.at(-1);
      assert.notEqual(current.fingerprint, initial.fingerprint, `${variant.name} did not change intent fingerprint`);
      assert.notEqual(current.idempotency_key, initial.idempotency_key, `${variant.name} reused prior transport key`);
    }
    const transport = JSON.parse(identities.at(-1).body);
    assert.equal(transport.schema_version, 'research-request/v1');
    assert.equal(transport.answer_kind, 'factual_memo');
    assert.equal(transport.horizon_months, null);
    assert.equal(transport.locale, 'vi');
    assert.equal(transport.timezone, 'Asia/Ho_Chi_Minh');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testFingerprintHydrationGatesSubmission(open, serverBase, externalRequests) {
  const intentJson = JSON.stringify(semanticObject(DEFAULT_REQUEST));
  const requestFingerprint = fingerprint(DEFAULT_REQUEST);
  const activeKey = `${storagePrefix(OWNER_A)}active:${requestFingerprint}`;
  const activeRecord = {
    schema_version: 'r4-active-research/v1', principal_id: OWNER_A,
    fingerprint: requestFingerprint, intent_json: intentJson, job_id: JOB_ID,
  };
  const preloadedActive = await openPage(serverBase, externalRequests, componentProps(), {
    seedStorage: { [activeKey]: JSON.stringify(activeRecord) },
    holdInitialFingerprint: true, waitForStart: false,
  });
  try {
    const { context, page, pageErrors } = preloadedActive;
    const capabilitiesPath = '/api/v2/ai/research-capabilities';
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
    await waitForCalls(page, 'GET', capabilitiesPath, 1);
    await page.getByText('Nghiên cứu dữ kiện từ nguồn đã được kiểm chứng.', { exact: false }).waitFor();
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ jobId: JOB_ID })));
    const create = page.getByRole('button', { name: 'Tạo báo cáo nghiên cứu', exact: true });
    if (await create.isEnabled()) await create.click();
    else await create.click({ force: true });
    await page.waitForTimeout(80);
    assert.equal((await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length, 0,
    'submission raced cache hydration and sent a new-key POST');
    const beforeRelease = await currentOwnerKeys(page, OWNER_A);
    assert.equal(beforeRelease.some(([key]) => key.includes(':pending:')), false,
      'early click created a new pending admission record');
    assert.equal(beforeRelease.some(([key, value]) => key === activeKey && value === JSON.stringify(activeRecord)), true,
      'early click altered the saved current-identity active record');
    assert.equal(await page.evaluate(() => window.__r4ReleaseHeldDigests()), 1,
      'test did not hold exactly one mount-time fingerprint digest');
    await waitForCalls(page, 'GET', statusPath, 1);
    await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).waitFor();
    assert.equal((await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length, 0,
    'reattaching the saved active job sent a POST');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await preloadedActive.context.close();
  }

  const emptyCache = await openPage(serverBase, externalRequests, componentProps(), {
    holdInitialFingerprint: true, waitForStart: false,
  });
  try {
    const { context, page, pageErrors } = emptyCache;
    await waitForCalls(page, 'GET', '/api/v2/ai/research-capabilities', 1);
    await page.getByText('Nghiên cứu dữ kiện từ nguồn đã được kiểm chứng.', { exact: false }).waitFor();
    const create = page.getByRole('button', { name: 'Tạo báo cáo nghiên cứu', exact: true });
    if (await create.isEnabled()) await create.click();
    else await create.click({ force: true });
    await page.waitForTimeout(60);
    assert.equal((await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length, 0,
    'empty-cache submission was admitted before identity hydration completed');
    assert.equal((await currentOwnerKeys(page, OWNER_A)).length, 0);
    assert.equal(await page.evaluate(() => window.__r4ReleaseHeldDigests()), 1);
    const readyButton = await waitEnabledStart(page);
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(503, { error_code: 'provider_deferred' }));
    await readyButton.click();
    await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
    assert((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key.includes(':pending:')),
      'valid empty cache could not begin a new pending admission after hydration');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await emptyCache.context.close();
  }
}

async function testMaxQuestionActiveRecordSurvivesReload(open, serverBase, externalRequests) {
  const base = 'Câu hỏi "tổng hợp" về doanh thu và lợi nhuận?\n';
  const question = `${base}${'é'.repeat(4000 - base.length)}`;
  assert.equal(question.length, 4000, 'synthetic v1 request must use the legal question-length boundary');
  const request = { ...DEFAULT_REQUEST, question };
  const requestFingerprint = fingerprint(request);
  const activeKey = `${storagePrefix(OWNER_A)}active:${requestFingerprint}`;
  const { context, page, pageErrors } = await open(serverBase, externalRequests, componentProps(request));
  try {
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID_2}`;
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody(JOB_ID_2)));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ jobId: JOB_ID_2 })));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'GET', statusPath, 1);
    await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).waitFor();
    const cached = (await currentOwnerKeys(page, OWNER_A)).find(([key]) => key === activeKey);
    assert(cached, 'valid mock 202 did not persist the active job record');
    assert(cached[1].length > 4096,
      'boundary request did not exercise serialization expansion beyond the active-record cap');
    const active = JSON.parse(cached[1]);
    assert.equal(active.intent_json, JSON.stringify(semanticObject(request)));
    assert.equal(active.job_id, JOB_ID_2);

    await page.reload({ waitUntil: 'load' });
    await page.evaluate(nextProps => window.__r4render(nextProps), componentProps(request));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ jobId: JOB_ID_2 })));
    await waitForCalls(page, 'GET', statusPath, 1);
    await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).waitFor();
    assert.equal((await calls(page)).filter(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs').length, 0,
    'reload of a valid max-length active record allowed a duplicate admission');
    assert.equal(await page.getByRole('button', { name: 'Tạo báo cáo nghiên cứu', exact: true }).isDisabled(), true,
      'reload did not reattach the cached job identity');
    assert.equal((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key === activeKey), true,
      'reload treated the component’s own active record as corrupt');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testCorruptOwnerCacheCannotBecomeAuthority(open, serverBase, externalRequests) {
  const intentJson = JSON.stringify(semanticObject(DEFAULT_REQUEST));
  const requestFingerprint = fingerprint(DEFAULT_REQUEST);
  const prefix = storagePrefix(OWNER_A);
  const activeKey = `${prefix}active:${requestFingerprint}`;
  const pendingKey = `${prefix}pending:${requestFingerprint}`;
  const invalidBody = {
    ...semanticObject(DEFAULT_REQUEST), request_id: 'not-a-uuid', idempotency_key: 'not-a-uuid',
  };
  const pending = {
    schema_version: 'r4-pending-research/v1', principal_id: OWNER_A,
    fingerprint: requestFingerprint, intent_json: intentJson, transport_body: JSON.stringify(invalidBody),
  };
  const { context, page, pageErrors } = await openPage(serverBase, externalRequests, componentProps(), {
    seedStorage: {
      [activeKey]: JSON.stringify({
        schema_version: 'r4-active-research/v1', principal_id: OWNER_A,
        fingerprint: requestFingerprint, intent_json: intentJson, job_id: 'not-a-uuid',
      }),
      [pendingKey]: JSON.stringify(pending),
    },
  });
  try {
    const requests = await calls(page);
    assert.equal(requests.some(call => call.method === 'GET'
      && call.path.startsWith('/api/v2/ai/research-jobs/')), false,
    'corrupt active cache was used to poll an unvalidated job id');
    assert.equal(requests.some(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs'), false,
    'cache hydration automatically replayed a corrupt pending request');
    assert.equal((await currentOwnerKeys(page, OWNER_A)).length, 0,
      'corrupt active or pending record survived strict cache validation');

    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(503, { error_code: 'provider_deferred' }));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
    const post = (await calls(page)).find(call => call.method === 'POST'
      && call.path === '/api/v2/ai/research-jobs');
    const body = JSON.parse(post.body);
    assert.match(body.request_id, /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    assert.equal(body.idempotency_key, body.request_id);
    assert.notEqual(body.request_id, 'not-a-uuid');
    assert((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key === pendingKey),
      'valid replacement request did not persist its fresh pending identity');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testMalformedResponsesNeverBecomeDisplayOrCache(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(200, { schema_version: 'research-admission/v1' }));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
    await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).waitFor();
    let current = await currentOwnerKeys(page, OWNER_A);
    assert(current.some(([key]) => key.includes(':pending:')));
    assert.equal(current.some(([key, value]) => key.includes(':active:') || String(value).includes('undefined')), false);
    assert.equal((await page.locator('body').innerText()).includes('undefined'), false);

    await page.evaluate(props => window.__r4render(props), componentProps({
      ...DEFAULT_REQUEST, question: 'Synthetic status validation request?',
    }));
    await waitEnabledStart(page);
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody(JOB_ID_2)));
    await replyNext(page, 'GET', `/api/v2/ai/research-jobs/${JOB_ID_2}`, responseData(200, {
      ...statusBody({ jobId: JOB_ID_2 }), sequence: '0',
    }));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'GET', `/api/v2/ai/research-jobs/${JOB_ID_2}`, 1);
    await page.getByText('Chưa lấy được trạng thái.', { exact: false }).waitFor();
    current = await currentOwnerKeys(page, OWNER_A);
    assert(current.some(([key]) => key.includes(':active:')));
    assert.equal((await page.locator('body').innerText()).includes('undefined'), false);

    await page.evaluate(props => window.__r4render(props), componentProps({
      ...DEFAULT_REQUEST, question: 'Synthetic artifact validation request?',
    }));
    await waitEnabledStart(page);
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody(JOB_ID)));
    await replyNext(page, 'GET', `/api/v2/ai/research-jobs/${JOB_ID}`, responseData(200, statusBody({
      jobId: JOB_ID, state: 'completed',
    })));
    await replyNext(page, 'GET', `/api/v2/ai/research-jobs/${JOB_ID}/artifact`, responseData(200, {
      ...artifactBody(), rendered_text: undefined,
    }));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'GET', `/api/v2/ai/research-jobs/${JOB_ID}/artifact`, 1);
    await page.getByText('Chưa kiểm tra lại được quyền xem báo cáo', { exact: false }).waitFor();
    assert.equal(await page.locator('pre').count(), 0);
    assert.equal((await page.locator('body').innerText()).includes('undefined'), false);
    current = await currentOwnerKeys(page, OWNER_A);
    assert(current.some(([key]) => key.includes(':active:')));
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testTerminalBacklogDrainsBySequence(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({
      state: 'completed', sequence: 2, latest: 6, hasMore: true,
      events: [1, 2].map(sequence => ({ sequence, event_type: 'progress', payload: {} })),
    })));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({
      state: 'completed', after: 2, sequence: 4, latest: 6, hasMore: true,
      events: [3, 4].map(sequence => ({ sequence, event_type: 'progress', payload: {} })),
    })));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({
      state: 'completed', after: 4, sequence: 6, latest: 6, hasMore: false,
      events: [5, 6].map(sequence => ({ sequence, event_type: 'progress', payload: {} })),
    })));
    const artifactPath = `${statusPath}/artifact`;
    await replyNext(page, 'GET', artifactPath, responseData(200, artifactBody()));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'GET', statusPath, 3);
    await page.locator('pre').filter({ hasText: REPORT_TEXT }).waitFor({ state: 'visible' });
    const statusCalls = (await calls(page)).filter(call => call.method === 'GET'
      && new URL(`http://127.0.0.1${call.path}`).pathname === statusPath);
    assert.deepEqual(statusCalls.map(call => new URL(`http://127.0.0.1${call.path}`).searchParams.get('after')),
      ['0', '2', '4']);
    const allCalls = await calls(page);
    assert.equal(allCalls.findIndex(call => call.path === artifactPath) > allCalls.findIndex(call => call.path === `${statusPath}?after=4`), true,
      'artifact was requested before terminal event backlog drained');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testCancelUsesAuthoritativeResponse(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ sequence: 0, latest: 0 })));
    const cancelPath = `${statusPath}/cancel`;
    await replyNext(page, 'POST', cancelPath, responseData(202, runSnapshot(JOB_ID, 'queued', true)));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ cancelRequested: true })));
    await (await waitEnabledStart(page)).click();
    await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).click();
    await waitForCalls(page, 'POST', cancelPath, 1);
    await page.getByText('Đã yêu cầu hủy; đang đối soát.', { exact: true }).waitFor();
    assert.equal(await page.getByText('Đã hủy', { exact: true }).count(), 0,
      'cancel response was converted into an invented terminal state');
    const cancelCall = (await calls(page)).find(call => call.method === 'POST' && call.path === cancelPath);
    assert.equal(cancelCall.headers['x-csrftoken'], 'synthetic-csrf');
    await waitForCalls(page, 'GET', statusPath, 2);
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testTemporaryStatusFailureRetriesReadsOnly(open, serverBase, externalRequests) {
  const { context, page, pageErrors } = await open(serverBase, externalRequests);
  try {
    const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
    await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
    await replyNext(page, 'GET', statusPath, responseData(503, { error_code: 'provider_deferred' }));
    await (await waitEnabledStart(page)).click();
    await waitForCalls(page, 'GET', statusPath, 1);
    assert((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key.includes(':active:')));
    await replyNext(page, 'GET', statusPath, responseData(200, statusBody()));
    assert.equal(await runTimer(page, 5_000), 5_000);
    await waitForCalls(page, 'GET', statusPath, 2);
    const apiCalls = await calls(page);
    assert.equal(apiCalls.filter(call => call.method === 'POST' && call.path === '/api/v2/ai/research-jobs').length, 1,
      'transient read failure caused a new job POST');
    assert(pageErrors.length === 0, pageErrors.join('\n'));
  } finally {
    await context.close();
  }
}

async function testLateResponsesAreIgnored(open, serverBase, externalRequests) {
  const cases = [
    {
      name: 'late status after owner change',
      async run(page) {
        await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
        const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
        const token = await deferNext(page, 'GET', statusPath);
        await (await waitEnabledStart(page)).click();
        await waitForCalls(page, 'GET', statusPath, 1);
        await page.evaluate(props => window.__r4render(props), componentProps(DEFAULT_REQUEST, OWNER_B));
        await page.waitForTimeout(50);
        await respondDeferred(page, token, responseData(200, statusBody({ jobId: JOB_ID, state: 'completed' })));
        await page.waitForTimeout(80);
        assert.equal(await page.locator('pre').count(), 0);
        assert.equal((await currentOwnerKeys(page, OWNER_B)).length, 0);
        assert.equal((await calls(page)).some(call => call.path === `${statusPath}/artifact`), false);
      },
    },
    {
      name: 'late artifact after intent change',
      async run(page) {
        const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
        await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
        await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ state: 'completed' })));
        const artifactPath = `${statusPath}/artifact`;
        const token = await deferNext(page, 'GET', artifactPath);
        await (await waitEnabledStart(page)).click();
        await waitForCalls(page, 'GET', artifactPath, 1);
        const nextRequest = { ...DEFAULT_REQUEST, question: 'A different synthetic intent?' };
        await page.evaluate(props => window.__r4render(props), componentProps(nextRequest));
        await waitEnabledStart(page);
        await respondDeferred(page, token, responseData(200, artifactBody()));
        await page.waitForTimeout(80);
        assert.equal(await page.locator('pre').count(), 0);
        assert.equal((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key.includes(':active:')
          && key.includes(fingerprint(nextRequest))), false);
      },
    },
    {
      name: 'late admission after owner change',
      async run(page) {
        await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(503, { error_code: 'provider_deferred' }));
        await (await waitEnabledStart(page)).click();
        await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 1);
        await page.getByRole('button', { name: 'Thử lại yêu cầu đang chờ', exact: true }).waitFor();
        const ownerARecordBeforeChange = (await currentOwnerKeys(page, OWNER_A))
          .find(([key]) => key.includes(':pending:'));
        assert(ownerARecordBeforeChange, 'synthetic ambiguous POST did not leave an OWNER_A pending record');
        const token = await deferNext(page, 'POST', '/api/v2/ai/research-jobs');
        await (await waitEnabledStart(page, 'Thử lại yêu cầu đang chờ')).click();
        await waitForCalls(page, 'POST', '/api/v2/ai/research-jobs', 2);
        const ownerARecordAtChange = (await currentOwnerKeys(page, OWNER_A))
          .find(([key]) => key === ownerARecordBeforeChange[0]);
        assert.deepEqual(ownerARecordAtChange, ownerARecordBeforeChange,
          'owner-A pending transport identity changed before the response was held');
        await page.evaluate(props => window.__r4render(props), componentProps(DEFAULT_REQUEST, OWNER_B));
        await waitEnabledStart(page);
        await respondDeferred(page, token, responseData(202, admissionBody()));
        await page.waitForTimeout(80);
        const ownerARecordAfterResponse = (await currentOwnerKeys(page, OWNER_A))
          .find(([key]) => key === ownerARecordBeforeChange[0]);
        assert.deepEqual(ownerARecordAfterResponse, ownerARecordBeforeChange,
          'late admission deleted or rewrote the prior owner’s pending bytes');
        assert.equal((await currentOwnerKeys(page, OWNER_A)).some(([key]) => key.includes(':active:')), false,
          'late admission revived an active identifier for the prior owner');
        assert.equal((await currentOwnerKeys(page, OWNER_B)).length, 0);
        assert.equal((await calls(page)).some(call => call.method === 'GET'
          && call.path.startsWith(`/api/v2/ai/research-jobs/${JOB_ID}`)), false);
      },
    },
    {
      name: 'late cancellation after owner change',
      async run(page) {
        const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
        const cancelPath = `${statusPath}/cancel`;
        await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
        await replyNext(page, 'GET', statusPath, responseData(200, statusBody()));
        const token = await deferNext(page, 'POST', cancelPath);
        await (await waitEnabledStart(page)).click();
        await page.getByRole('button', { name: 'Yêu cầu hủy', exact: true }).click();
        await waitForCalls(page, 'POST', cancelPath, 1);
        await page.evaluate(props => window.__r4render(props), componentProps(DEFAULT_REQUEST, OWNER_B));
        await waitEnabledStart(page);
        await respondDeferred(page, token, responseData(202, runSnapshot(JOB_ID, 'queued', true)));
        await page.waitForTimeout(80);
        assert.equal((await currentOwnerKeys(page, OWNER_B)).length, 0);
        assert.equal(await page.getByText('Đã yêu cầu hủy; đang đối soát.', { exact: true }).count(), 0);
      },
    },
    {
      name: 'late artifact after unmount',
      async run(page) {
        const statusPath = `/api/v2/ai/research-jobs/${JOB_ID}`;
        const artifactPath = `${statusPath}/artifact`;
        await replyNext(page, 'POST', '/api/v2/ai/research-jobs', responseData(202, admissionBody()));
        await replyNext(page, 'GET', statusPath, responseData(200, statusBody({ state: 'completed' })));
        const token = await deferNext(page, 'GET', artifactPath);
        await (await waitEnabledStart(page)).click();
        await waitForCalls(page, 'GET', artifactPath, 1);
        await page.evaluate(() => window.__r4unmount());
        await respondDeferred(page, token, responseData(200, artifactBody()));
        await page.waitForTimeout(80);
        assert.equal(await page.locator('#root').innerText(), '');
      },
    },
  ];
  const results = [];
  for (const item of cases) {
    const { context, page, pageErrors } = await open(serverBase, externalRequests);
    try {
      await item.run(page);
      assert(pageErrors.length === 0, pageErrors.join('\n'));
      results.push({ name: item.name, ignored: true });
    } finally {
      await context.close();
    }
  }
  return results;
}

async function compileBundle(runDir) {
  const esbuild = require(path.join(FRONTEND, 'node_modules', 'esbuild'));
  const result = await esbuild.build({
    stdin: { contents: makeEntryScript(), resolveDir: FRONTEND, sourcefile: 'r4_unmounted_card_entry.tsx', loader: 'tsx' },
    bundle: true, write: false, platform: 'browser', format: 'iife', target: ['chrome120'],
    jsx: 'automatic', minify: false, legalComments: 'none',
  });
  assert.equal(result.outputFiles.length, 1);
  const bundlePath = path.join(runDir, 'card.bundle.js');
  writeNew(bundlePath, result.outputFiles[0].contents, runDir);
  return bundlePath;
}

function cleanupOutcome(priorStatus, browserClosed, serverClosed, cleanupErrors) {
  const passed = browserClosed && serverClosed && cleanupErrors.length === 0;
  return {
    passed,
    status: passed ? priorStatus : 'FAIL_CLEANUP',
    exitCode: passed && priorStatus === 'PASS' ? 0 : 1,
  };
}

function verifyCleanupGateContract() {
  const closeError = cleanupOutcome('PASS', true, true, ['browser.close rejected']);
  assert.deepEqual(closeError, { passed: false, status: 'FAIL_CLEANUP', exitCode: 1 });
  const openServer = cleanupOutcome('PASS', true, false, []);
  assert.deepEqual(openServer, { passed: false, status: 'FAIL_CLEANUP', exitCode: 1 });
  return true;
}

function bounded(promise, timeoutMs, label) {
  let timer;
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`${label} exceeded ${timeoutMs}ms`)), timeoutMs);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

async function main() {
  const runDir = createRunDirectory();
  const tempRoot = ensureDirectory(path.join(runDir, 'tmp'), runDir);
  const runtimeEnvironment = sanitizeProcessEnvironment(tempRoot);
  const summaryPath = path.join(runDir, 'summary.json');
  const errorsPath = path.join(runDir, 'failure.log');
  const screenshots = [];
  const screenshotErrors = [];
  const externalRequests = [];
  const caseFailures = [];
  const cleanupErrors = [];
  let server;
  let browser;
  const summary = {
    schema_version: 'r4-unmounted-card-browser-acceptance/v1',
    run_id: path.basename(runDir),
    status: 'NOT_RUN',
    component: path.relative(ROOT, COMPONENT).replaceAll('\\', '/'),
    generated_page_only: true,
    app_mount: false,
    production_vite: false,
    browser_context: 'new isolated context in Playwright temporary profile under this run directory',
    parent_node_and_esbuild_temp_root: path.relative(ROOT, tempRoot).replaceAll('\\', '/'),
    browser_environment_keys: Object.keys(runtimeEnvironment).sort(),
    api_mode: 'synthetic mocked fetch; local component bundle',
    provider_calls: 0,
    warehouse_reads: 0,
    checks: [],
    case_diagnostic_screenshots: screenshots,
    screenshot_errors: screenshotErrors,
    fake_clock_contract: 'Checks two successive scheduled 60-second rechecks and denial stop behavior; it does not measure wall-clock latency.',
    fake_crypto_contract: 'Holds one mount-time fingerprint digest to expose submission-before-cache-hydration races; it does not measure device crypto latency.',
    max_question_contract: 'Uses only synthetic mock admission/status responses; this is not live compiler or provider acceptance.',
    outside_requests: externalRequests,
  };
  try {
    verifyCleanupGateContract();
    summary.checks.push({ name: 'pure cleanup-failure gate rejects PASS and returns nonzero exit', status: 'PASS' });
    const bundlePath = await compileBundle(runDir);
    const html = makeHtml(componentProps());
    writeNew(path.join(runDir, 'card-test.html'), html, runDir);
    const bundleBytes = fs.readFileSync(bundlePath);
    const htmlBytes = Buffer.from(html, 'utf8');
    server = http.createServer((request, response) => {
      const url = new URL(request.url || '/', 'http://127.0.0.1');
      if (request.method === 'GET' && url.pathname === '/') {
        response.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
        response.end(htmlBytes);
      } else if (request.method === 'GET' && url.pathname === '/card.bundle.js') {
        response.writeHead(200, { 'Content-Type': 'text/javascript; charset=utf-8', 'Cache-Control': 'no-store' });
        response.end(bundleBytes);
      } else if (request.method === 'GET' && url.pathname === '/favicon.ico') {
        response.writeHead(204);
        response.end();
      } else {
        response.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        response.end('private component harness: route not found');
      }
    });
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(0, '127.0.0.1', resolve);
    });
    const address = server.address();
    assert(address && typeof address === 'object');
    const serverBase = `http://127.0.0.1:${address.port}`;

    const { chromium } = require(path.join(FRONTEND, 'node_modules', '@playwright', 'test'));
    browser = await chromium.launch({ channel: 'chrome', headless: true, env: runtimeEnvironment });
    openPage.browser = browser;
    openPage.runDir = runDir;
    openPage.screenshots = screenshots;
    openPage.screenshotErrors = screenshotErrors;

    async function runCase(name, operation) {
      openPage.caseName = name;
      try {
        await operation();
        summary.checks.push({ name, status: 'PASS' });
      } catch (error) {
        caseFailures.push({ name, error: error && error.stack ? error.stack : String(error) });
        summary.checks.push({ name, status: 'FAIL', error: String(error && error.message || error) });
      } finally {
        openPage.caseName = null;
      }
    }

    const denials = [
      ['401 JSON', responseData(401, { error_code: 'authentication_required' })],
      ['401 HTML', responseData(401, '<html>sign in</html>', 'text/html')],
      ['403 JSON', responseData(403, { error_code: 'source_forbidden' })],
      ['403 empty', responseData(403, '', 'text/plain')],
      ['404', responseData(404, { error_code: 'not_found' })],
      ['410', responseData(410, { error_code: 'source_expired' })],
      ['409 source_changed', responseData(409, { error_code: 'source_changed' })],
    ];
    for (const [name, spec] of denials) {
      await runCase(`completed artifact denial clears owner state: ${name}`, async () => {
        const result = await testDenialClearsCompletedState(openPage, serverBase, externalRequests, name, spec);
        assert.equal(result.owner_keys_removed, true);
        assert.equal(result.active_removed, true);
        assert.equal(result.pending_removed, true);
        assert.equal(result.no_retry_timer, true);
      });
    }
    await runCase('completed rights refresh on focus and stated one-minute timer',
      () => testCompletedRecheck(openPage, serverBase, externalRequests));
    await runCase('fake browser-clock contract: two scheduled 60-second artifact checks then denial stops cache and timers',
      () => testTwoScheduledArtifactRechecks(openPage, serverBase, externalRequests));
    await runCase('generic 409 and transient POST 503 preserve identity without duplicate POST',
      () => testGenericConflictAndTransientDenial(openPage, serverBase, externalRequests));
    await runCase('lost 202 response reuses identical saved request after reload',
      () => testPendingPostRetryReload(openPage, serverBase, externalRequests));
    await runCase('semantic changes rotate identity while entity reordering reuses it',
      () => testSemanticIntentKeys(openPage, serverBase, externalRequests));
    await runCase('fake crypto-digest contract: active/pending cache hydration gates early submission and empty cache starts afterward',
      () => testFingerprintHydrationGatesSubmission(openPage, serverBase, externalRequests));
    await runCase('legal 4000-character question active record reattaches after reload without another POST',
      () => testMaxQuestionActiveRecordSurvivesReload(openPage, serverBase, externalRequests));
    await runCase('corrupt owner-scoped active and pending records fail closed before any job read or POST',
      () => testCorruptOwnerCacheCannotBecomeAuthority(openPage, serverBase, externalRequests));
    await runCase('malformed admission, status, and artifact bodies fail closed',
      () => testMalformedResponsesNeverBecomeDisplayOrCache(openPage, serverBase, externalRequests));
    await runCase('terminal event backlog drains by the returned sequence cursor',
      () => testTerminalBacklogDrainsBySequence(openPage, serverBase, externalRequests));
    await runCase('cancel response is reconciled from authoritative server state',
      () => testCancelUsesAuthoritativeResponse(openPage, serverBase, externalRequests));
    await runCase('temporary status failure retries reads and preserves active job',
      () => testTemporaryStatusFailureRetriesReadsOnly(openPage, serverBase, externalRequests));
    await runCase('late status, artifact, admission, and cancel replies cannot cross owner or intent',
      async () => { summary.late_response_checks = await testLateResponsesAreIgnored(openPage, serverBase, externalRequests); });

    assert.deepEqual(externalRequests, [], 'component harness attempted a request outside its generated local page');
    if (caseFailures.length) {
      summary.status = 'FAIL';
      summary.failures = caseFailures;
      throw new Error(`${caseFailures.length} isolated browser acceptance case(s) failed`);
    }
    summary.status = 'PASS';
  } catch (error) {
    if (summary.status !== 'FAIL') summary.status = 'FAIL';
    summary.runner_error = String(error && error.stack ? error.stack : error);
    if (caseFailures.length && !summary.failures) summary.failures = caseFailures;
  } finally {
    if (browser) {
      try {
        await bounded(browser.close(), 10_000, 'owned Playwright browser close');
      } catch (error) {
        const detail = String(error && error.stack ? error.stack : error);
        summary.browser_close_error = detail;
        cleanupErrors.push({ step: 'browser_close', error: detail });
      }
    }
    if (server) {
      let closePromise;
      try {
        closePromise = new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
        await bounded(closePromise, 5_000, 'owned loopback server close');
      } catch (error) {
        const detail = String(error && error.stack ? error.stack : error);
        cleanupErrors.push({ step: 'server_close', error: detail });
        if (server.listening && typeof server.closeAllConnections === 'function') {
          try {
            server.closeAllConnections();
            await bounded(closePromise, 2_000, 'owned loopback server drain after closeAllConnections');
          } catch (drainError) {
            cleanupErrors.push({ step: 'server_close_drain', error: String(drainError && drainError.stack
              ? drainError.stack : drainError) });
          }
        }
      }
    }
    try {
      summary.browser_closed = !browser || browser.isConnected() === false;
    } catch (error) {
      summary.browser_closed = false;
      cleanupErrors.push({ step: 'browser_state', error: String(error && error.stack ? error.stack : error) });
    }
    if (!summary.browser_closed && !cleanupErrors.some(item => item.step === 'browser_state')) {
      cleanupErrors.push({ step: 'browser_state', error: 'owned Playwright browser still reports connected' });
    }
    summary.server_closed = !server || !server.listening;
    if (!summary.server_closed) cleanupErrors.push({ step: 'server_state', error: 'owned loopback server still reports listening' });
    summary.cleanup_errors = cleanupErrors;
    const outcome = cleanupOutcome(summary.status, summary.browser_closed, summary.server_closed, cleanupErrors);
    summary.cleanup_status = outcome.passed ? 'PASS' : 'FAIL';
    summary.status = outcome.status;
    if (summary.failures || summary.runner_error || cleanupErrors.length || summary.status !== 'PASS') {
      const raw = [];
      for (const failure of summary.failures || []) raw.push(`${failure.name}\n${failure.error}`);
      if (summary.runner_error) raw.push(`runner_error\n${summary.runner_error}`);
      for (const item of cleanupErrors) raw.push(`${item.step}\n${item.error}`);
      if (summary.screenshot_errors && summary.screenshot_errors.length) {
        raw.push(`screenshot_errors\n${JSON.stringify(summary.screenshot_errors)}`);
      }
      try {
        writeNew(errorsPath, `${raw.join('\n\n') || 'Unknown isolated browser failure'}\n`, runDir);
        summary.raw_failure_log = path.relative(ROOT, errorsPath).replaceAll('\\', '/');
      } catch (error) {
        summary.failure_log_write_error = String(error && error.stack ? error.stack : error);
      }
    }
    summary.bundle_sha256 = fs.existsSync(path.join(runDir, 'card.bundle.js'))
      ? crypto.createHash('sha256').update(fs.readFileSync(path.join(runDir, 'card.bundle.js'))).digest('hex') : null;
    summary.source_sha256 = fs.existsSync(COMPONENT)
      ? crypto.createHash('sha256').update(fs.readFileSync(COMPONENT)).digest('hex') : null;
    summary.external_request_count = externalRequests.length;
    writeNew(summaryPath, `${JSON.stringify(summary, null, 2)}\n`, runDir);
  }
  process.stdout.write(`${JSON.stringify({ status: summary.status, run_dir: path.relative(ROOT, runDir).replaceAll('\\', '/'),
    checks: summary.checks, external_request_count: summary.external_request_count })}\n`);
  process.exitCode = cleanupOutcome(summary.status, summary.browser_closed, summary.server_closed, cleanupErrors).exitCode;
}

if (process.argv.length === 3 && process.argv[2] === '--verify-cleanup') {
  try {
    verifyCleanupGateContract();
    process.stdout.write('{"status":"PASS","browser_started":false,"server_started":false}\n');
  } catch (error) {
    process.stderr.write(`${String(error && error.stack ? error.stack : error)}\n`);
    process.exitCode = 1;
  }
} else if (process.argv.length > 2) {
  process.stderr.write('Unsupported option.\n');
  process.exitCode = 2;
} else {
  main().catch(error => {
    process.stderr.write(`${String(error && error.stack ? error.stack : error)}\n`);
    process.exitCode = 1;
  });
}
