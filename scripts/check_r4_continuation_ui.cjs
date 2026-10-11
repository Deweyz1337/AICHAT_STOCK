// Fresh, synthetic-only R4 v1 job UI regression. All receipts are written to
// the continuation output tree; the disposable SQLite file uses the path
// explicitly permitted by settings_research_local and always has a new UUID.
const {chromium} = require('../frontend/node_modules/playwright');
const {spawn} = require('node:child_process');
const {randomUUID, randomBytes} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const assert = require('node:assert/strict');

const root = path.resolve(__dirname, '..');
const backend = path.join(root, 'backend');
const outputRoot = path.join(root, 'output', 'r4_continuation_model_independent_20261011');
const attemptId = randomUUID();
const attemptRoot = path.join(outputRoot, `ui-fixture-${attemptId}`);
const commandRoot = path.join(attemptRoot, 'commands');
const permittedDbRoot = path.join(root, 'output', 'r4_continuation_20261008', 'local');
const database = path.join(permittedDbRoot, `continuation-ui-${attemptId}.sqlite3`);
const python = path.join(root, '.venv', 'Scripts', 'python.exe');
const password = randomBytes(24).toString('hex');
const environment = {
  ...process.env,
  R4_LOCAL_ENABLED: 'true',
  R4_LOCAL_FIXTURES: 'true',
  R4_LOCAL_DATABASE: database,
  R4_LOCAL_SESSION_KEY: randomBytes(32).toString('hex'),
  R4_BROWSER_PASSWORD: password,
};
const children = new Set();

fs.mkdirSync(commandRoot, {recursive: true});
fs.mkdirSync(permittedDbRoot, {recursive: true});

function runPython(label, args, timeoutMs = 120000) {
  return new Promise((resolve, reject) => {
    const logPath = path.join(commandRoot, `${label}.log`);
    const log = fs.createWriteStream(logPath, {flags: 'wx'});
    const child = spawn(python, ['manage.py', ...args, '--settings=config.settings_research_local'], {
      cwd: backend,
      env: environment,
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    children.add(child);
    let settled = false;
    const finish = (error, result) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      children.delete(child);
      log.end();
      if (error) reject(error);
      else resolve(result);
    };
    child.stdout.pipe(log, {end: false});
    child.stderr.pipe(log, {end: false});
    const timer = setTimeout(() => {
      child.kill();
      finish(new Error(`${label} timed out after ${timeoutMs}ms; see ${logPath}`));
    }, timeoutMs);
    child.once('error', error => finish(new Error(`${label} could not start: ${error.message}; see ${logPath}`)));
    child.once('close', (code, signal) => {
      if (code === 0) finish(null, {label, exit_code: 0, signal: signal || null, log: logPath});
      else finish(new Error(`${label} exited ${code === null ? `after ${signal}` : `with code ${code}`}; see ${logPath}`));
    });
  });
}

function startServer(port) {
  const stdout = fs.createWriteStream(path.join(commandRoot, 'server.stdout.log'), {flags: 'wx'});
  const stderr = fs.createWriteStream(path.join(commandRoot, 'server.stderr.log'), {flags: 'wx'});
  const child = spawn(python, ['manage.py', 'runserver', `127.0.0.1:${port}`, '--noreload',
    '--settings=config.settings_research_local'], {
    cwd: backend,
    env: environment,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  children.add(child);
  child.stdout.pipe(stdout);
  child.stderr.pipe(stderr);
  return {child, stdout, stderr};
}

async function privatePort() {
  const listener = net.createServer();
  await new Promise((resolve, reject) => {
    listener.once('error', reject);
    listener.listen(0, '127.0.0.1', resolve);
  });
  const port = listener.address().port;
  await new Promise(resolve => listener.close(resolve));
  return port;
}

async function waitForServer(base, server, errors) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (server.child.exitCode !== null) throw new Error(`runserver exited early (${server.child.exitCode})`);
    try {
      const response = await fetch(`${base}/api/v2/ai/research-capabilities`, {signal: AbortSignal.timeout(1500)});
      if (response.ok) return;
      errors.push({stage: 'capabilities', status: response.status, body: await response.text()});
    } catch (error) {
      if (attempt === 99) errors.push({stage: 'capabilities', error: error.message});
    }
    await new Promise(resolve => setTimeout(resolve, 150));
  }
  throw new Error(`Local server did not become ready; see ${path.join(commandRoot, 'server.stderr.log')}`);
}

async function stopServer(server) {
  if (!server) return;
  const {child, stdout, stderr} = server;
  if (child.exitCode === null && child.signalCode === null) child.kill();
  if (child.exitCode === null && child.signalCode === null) {
    await Promise.race([
      new Promise(resolve => child.once('close', resolve)),
      new Promise(resolve => setTimeout(resolve, 5000)),
    ]);
  }
  if (child.exitCode === null && child.signalCode === null) child.kill('SIGKILL');
  children.delete(child);
  stdout.end();
  stderr.end();
}

async function main() {
  let server;
  let browser;
  let page;
  const httpErrors = [];
  const commandResults = [];
  const browserErrors = [];
  const networkEvidence = [];
  try {
    commandResults.push(await runPython('migrate', ['migrate', '--noinput']));
    commandResults.push(await runPython('create-owner', ['shell', '-c',
      "import os; from django.contrib.auth import get_user_model; get_user_model().objects.create_superuser('r4-continuation-qa', password=os.environ['R4_BROWSER_PASSWORD'])"]));
    commandResults.push(await runPython('provision-owner', ['provision_research_owner', 'r4-continuation-qa']));

    const port = await privatePort();
    const base = `http://127.0.0.1:${port}`;
    server = startServer(port);
    await waitForServer(base, server, httpErrors);
    browser = await chromium.launch({channel: 'chrome', headless: true});
    page = await browser.newPage({viewport: {width: 1100, height: 900}});
    page.on('pageerror', error => browserErrors.push(error.message));
    page.on('response', response => {
      const url = response.url();
      if (url.includes('/api/v2/ai/research-jobs')) {
        networkEvidence.push({method: response.request().method(), url: url.replace(base, ''), status: response.status()});
      }
    });

    await page.goto(`${base}/research`);
    await page.locator('#id_username').fill('r4-continuation-qa');
    await page.locator('#id_password').fill(password);
    await Promise.all([
      page.waitForURL(url => url.pathname === '/research'),
      page.locator('input[type=submit]').click(),
    ]);
    assert.equal(await page.locator('body').getAttribute('data-mode'), 'fixture');
    assert.match(await page.locator('body').innerText(), /DEMO.*số liệu hiển thị không phải dữ kiện tài chính/s);

    const admission = page.waitForResponse(response => response.url().endsWith('/api/v2/ai/research-jobs')
      && response.request().method() === 'POST');
    await page.getByRole('button', {name: 'Tạo báo cáo thử'}).click();
    const accepted = await admission;
    assert.equal(accepted.status(), 202, 'fixture job admission must return HTTP 202');
    const acceptedBody = await accepted.json();
    const firstJobId = acceptedBody.job_id;
    assert.ok(firstJobId);
    await page.locator('#job').filter({hasText: firstJobId}).waitFor({timeout: 15000});
    await page.locator('#cancel').waitFor({state: 'visible'});
    commandResults.push(await runPython('worker-complete', ['research_fixture_worker']));
    await page.locator('#status').filter({hasText: 'Đã hoàn tất'}).waitFor({timeout: 20000});
    await page.locator('#report').filter({hasText: '123.456789'}).waitFor({timeout: 10000});
    await page.locator('#events li').first().waitFor({state: 'attached', timeout: 10000});
    const completedJob = await page.locator('#job').innerText();
    const eventRows = await page.locator('#events li').allInnerTexts();
    assert.ok(eventRows.length > 0, 'the UI should render polled job events');
    const artifactResponse = networkEvidence.find(item => item.url.includes(`/research-jobs/${firstJobId}/artifact`));
    assert.ok(artifactResponse && artifactResponse.status === 200, 'completed job must read its artifact over the UI path');
    await page.screenshot({path: path.join(attemptRoot, 'fixture-job-completed.png'), fullPage: true});

    await page.reload();
    await page.locator('#report').filter({hasText: '123.456789'}).waitFor({timeout: 15000});
    assert.equal(await page.locator('#job').innerText(), completedJob, 'reload should restore the completed job');
    assert.ok((await page.locator('#report').innerText()).includes('DEMO'), 'reloaded artifact remains visibly synthetic');

    const cancelledAdmission = page.waitForResponse(response => response.url().endsWith('/api/v2/ai/research-jobs')
      && response.request().method() === 'POST');
    await page.getByRole('button', {name: 'Tạo báo cáo thử'}).click();
    const cancelledAccepted = await cancelledAdmission;
    assert.equal(cancelledAccepted.status(), 202);
    const cancelledJobId = (await cancelledAccepted.json()).job_id;
    await page.locator('#job').filter({hasText: cancelledJobId}).waitFor({timeout: 15000});
    await page.getByRole('button', {name: 'Yêu cầu hủy', exact: true}).click();
    await page.locator('#status').filter({hasText: 'Đã yêu cầu hủy'}).waitFor({timeout: 10000});
    commandResults.push(await runPython('worker-cancel', ['research_fixture_worker']));
    await page.locator('#status').filter({hasText: 'Đã hủy'}).waitFor({timeout: 20000});
    await page.reload();
    await page.locator('#job').filter({hasText: cancelledJobId}).waitFor({timeout: 15000});
    await page.locator('#status').filter({hasText: 'Đã hủy'}).waitFor({timeout: 15000});
    assert.deepEqual(browserErrors, []);
    await page.screenshot({path: path.join(attemptRoot, 'fixture-job-cancelled-reloaded.png'), fullPage: true});

    const receipt = {
      schema_version: 'r4-continuation-fixture-ui-receipt/v1',
      passed: true,
      mode: 'synthetic v1 fixture only',
      checks: [
        'fresh isolated SQLite UUID path under the profile-authorized local directory',
        'authenticated fixture job admission returned HTTP 202',
        'fixture worker completed the job without a provider call',
        'UI polling rendered job state and events',
        'UI fetched and displayed the published synthetic artifact',
        'reload restored the completed job and artifact',
        'cancellation request was recovered by the fixture worker',
        'reload restored the cancelled job state',
        'no browser JavaScript errors',
      ],
      database: database,
      database_created_for_this_attempt: true,
      database_is_default: false,
      attempt_output: attemptRoot,
      local_base: base,
      model_or_provider_calls: 0,
      knowledge_connected: false,
      browser_errors: browserErrors,
      http_errors: httpErrors,
      network_evidence: networkEvidence,
      commands: commandResults,
    };
    fs.writeFileSync(path.join(attemptRoot, 'receipt.json'), JSON.stringify(receipt, null, 2), {flag: 'wx'});
    console.log(`Synthetic v1 fixture UI PASS; receipt: ${path.join(attemptRoot, 'receipt.json')}`);
  } catch (error) {
    if (page) {
      try { await page.screenshot({path: path.join(attemptRoot, 'fixture-ui-failure.png'), fullPage: true}); } catch {}
    }
    fs.writeFileSync(path.join(attemptRoot, 'failure.json'), JSON.stringify({
      schema_version: 'r4-continuation-fixture-ui-failure/v1',
      passed: false,
      message: error.message,
      stack: error.stack,
      database: database,
      database_created_for_this_attempt: fs.existsSync(database),
      database_is_default: false,
      attempt_output: attemptRoot,
      browser_errors: browserErrors,
      http_errors: httpErrors,
      network_evidence: networkEvidence,
      commands: commandResults,
    }, null, 2), {flag: 'wx'});
    throw error;
  } finally {
    if (browser) await browser.close();
    await stopServer(server);
    for (const child of children) child.kill();
  }
}

main().catch(error => {
  console.error(`${error.message}\nEvidence: ${attemptRoot}`);
  process.exitCode = 1;
});
