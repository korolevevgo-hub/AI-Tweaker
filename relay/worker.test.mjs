import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import worker from './worker.mjs';

const base = { app_version: '0.4.0', os: 'macos', arch: 'arm64' };
const empty = {
  scope: 'personal', mcp_total: 0, mcp_disabled: 0, mcp_unknown: 0, mcp_codex: 0,
  mcp_gemini: 0, mcp_cursor: 0, mcp_vscode: 0, mcp_shared: 0, extensions_total: 0,
  extensions_disabled: 0, rules_total: 0, rules_disabled: 0, agents_count: 0
};
function report(event = 'app_active', params = {}) {
  return { client_id: '1234567890.9876543210', session_id: 1750000000, event, params: { ...base, ...params } };
}

function fixture(t) {
  const calls = [];
  const env = {
    GA4_MEASUREMENT_ID: 'G-SAMPLE1234', GA4_API_SECRET: 'test-only+/&=',
    EVENT_RATE_LIMIT: { limit: async () => ({ success: true }) }
  };
  const fetch = t.mock.method(globalThis, 'fetch', async (url, options) => {
    calls.push({ url, options });
    return new Response(null, { status: 204 });
  });
  async function send(input, expected, { method = 'POST', path = '/v1/events', headers = {} } = {}) {
    const body = typeof input === 'string' || input instanceof ReadableStream ? input : JSON.stringify(input);
    const request = new Request('https://relay.example' + path, {
      method, body, duplex: 'half',
      headers: {
        'Content-Type': 'application/json', 'CF-Connecting-IP': '192.0.2.1',
        'User-Agent': 'private-agent', Cookie: 'private-cookie', ...headers
      }
    });
    const response = await worker.fetch(request, env);
    assert.equal(response.status, expected);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    assert.equal(response.headers.has('Access-Control-Allow-Origin'), false);
    assert.equal(await response.text(), '');
  }
  return { env, send, calls, fetch };
}

test('uses the configured public GA4 stream only after the runtime secret is set', async t => {
  const config = readFileSync(new URL('./wrangler.toml', import.meta.url), 'utf8');
  const vars = config.split(/^\[vars\]\s*$/m)[1]?.split(/^\[/m)[0];
  const id = vars?.match(/^GA4_MEASUREMENT_ID\s*=\s*"([^"]+)"\s*$/m)?.[1];
  assert.equal(id, 'G-6LPX85RT52');
  assert.doesNotMatch(config, /^\s*GA4_API_SECRET\s*=/m);

  const { calls, env, send } = fixture(t);
  env.GA4_MEASUREMENT_ID = id;
  delete env.GA4_API_SECRET;
  const snapshot = report('inventory_snapshot', empty);
  await send(snapshot, 503);
  assert.equal(calls.length, 0);
  env.GA4_API_SECRET = 'test-only';
  await send(snapshot, 204);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url.searchParams.get('measurement_id'), id);
});

test('forwards exactly one validated event with denied advertising consent, no client headers', async t => {
  const { calls, send, env } = fixture(t);
  const samples = [
    report(), report('app_active', { app_version: '10.211.17', arch: 'other', os: 'other' }),
    report('app_active', { app_version: '1.0.0rc1' }),
    report('inventory_snapshot', empty),
    report('inventory_snapshot', {
      ...empty, mcp_total: 5, mcp_codex: 2, mcp_gemini: 2, mcp_cursor: 1,
      mcp_disabled: 2, mcp_unknown: 2, extensions_total: 2, extensions_disabled: 1, agents_count: 4
    }),
    report('inventory_snapshot', {
      ...empty, mcp_total: 3, mcp_claude: 2, mcp_cursor: 1, mcp_unknown: 3, agents_count: 2
    }),
    report('inventory_snapshot', {
      ...empty, scope: 'project', mcp_total: 2, mcp_vscode: 1, mcp_shared: 1, mcp_unknown: 2,
      rules_total: 2, rules_disabled: 1, agents_count: 2
    }),
    report('setting_changed', { scope: 'personal', kind: 'mcp' }),
    report('setting_changed', { scope: 'personal', kind: 'extensions', os: 'windows', arch: 'x86_64' }),
    report('setting_undone', { scope: 'project', kind: 'rules' }),
    report('cleanup_completed', { items_moved: 0, estimated_mib: 0, os: 'linux' }),
    ...['cleanup', 'conflict', 'inspection'].map(reason => report('operation_failed', { reason }))
  ];
  for (const data of samples) {
    await send(data, 204);
    const { url, options } = calls.at(-1);
    assert.equal(url.origin + url.pathname, 'https://www.google-analytics.com/mp/collect');
    assert.deepEqual(Object.fromEntries(url.searchParams), {
      api_secret: env.GA4_API_SECRET, measurement_id: env.GA4_MEASUREMENT_ID
    });
    assert.equal(options.method, 'POST');
    assert.equal(options.redirect, 'error');
    assert.deepEqual(options.headers, { 'Content-Type': 'application/json', 'CF-Connecting-IP': '0.0.0.0' });
    assert.deepEqual(JSON.parse(options.body), {
      client_id: data.client_id,
      consent: { ad_user_data: 'DENIED', ad_personalization: 'DENIED' },
      events: [{ name: data.event, params: { ...data.params, surface: 'desktop', session_id: data.session_id } }]
    });
  }
  assert.equal(calls.length, samples.length);
});

test('only accepts positive personal Claude counts as read-only entries in a complete snapshot', async t => {
  const { send, fetch } = fixture(t);
  const personal = { ...empty, mcp_claude: 1, mcp_total: 1, mcp_unknown: 1, agents_count: 1 };
  await send(report('inventory_snapshot', { ...empty, mcp_claude: 0 }), 400);
  await send(report('app_active', { mcp_claude: 1 }), 400);
  for (const fields of [
    { scope: 'project' }, { mcp_total: 2 }, { mcp_unknown: 0 }, { mcp_disabled: 1 },
    { agents_count: 0 }, { mcp_codex: undefined }, { source: '.claude.json' }, { name: 'private' },
    ...[null, -1, 1.5, '1', true, 1_000_001].map(mcp_claude => ({ mcp_claude }))
  ]) {
    await send(report('inventory_snapshot', { ...personal, ...fields }), 400);
  }
  assert.equal(fetch.mock.callCount(), 0);
});

test('rejects unknown fields, malformed IDs, unsupported categories and inconsistent counts', async t => {
  const { send, fetch } = fixture(t);
  const invalid = [
    null, 'invalid', [], { ...report(), params: null }, { ...report(), user_id: 'x' },
    JSON.stringify(report()).replace('{"client_id"', '{"client_id":"hidden","client_id"'),
    JSON.stringify(report()).replace('"os":', '"os":"hidden","os":'),
    ...['a.b', '1234567890-1234567890', 1234, '1234567890.01234567890'].map(client_id => ({ ...report(), client_id })),
    ...[0, -2, 1.1, true, '42', 1e10].map(session_id => ({ ...report(), session_id })),
    report('app_active', { path: '/private' }), report('app_active', { os: 'mac' }),
    report('app_active', { arch: ['arm64'] }), report('app_active', { surface: 'desktop' }),
    ...['1', '01.2.3', '10000.0.1', '1.2.3+private', '1.0.0rc0', '1.0.0rc100', '1.0.0rc1-foo', 'x.y.z', null, ['0.4.0']]
      .map(app_version => report('app_active', { app_version })),
    report('custom'), report('constructor'), report('setting_changed', { scope: 'private', kind: 'mcp' }),
    report('setting_undone', { scope: 'personal', kind: 'secret' }),
    report('operation_failed', { reason: 'raw exception' }),
    report('cleanup_completed', { items_moved: 0, estimated_mib: 2 ** 31 }),
    report('cleanup_completed', { items: 1, estimated_mib: 0 }),
    report('cleanup_completed', { items_moved: true, estimated_mib: 1 }), report('inventory_snapshot'),
    ...[{ mcp_total: 1 }, { mcp_disabled: 1 }, { scope: 'unknown' }, { mcp_unknown: 1 }, { rules_total: 1 },
      { mcp_total: 1, mcp_cursor: 1 }, { extensions_disabled: 1 }, { extra: 'x' }, { agents_count: 8 },
      { mcp_total: 1, mcp_codex: 1, mcp_unknown: 1 }, { rules_total: -1 }, { extensions_total: 1.2 },
      { extensions_total: 1_000_001 }, { extensions_total: '0' }, { agents_count: undefined }
    ].map(fields => report('inventory_snapshot', { ...empty, ...fields }))
  ];
  for (const data of invalid) await send(data, 400);
  assert.equal(fetch.mock.callCount(), 0);
});

test('bounds bytes even for streamed bodies and disallows cross-origin and proxy requests', async t => {
  const { send, fetch } = fixture(t);
  await send(undefined, 405, { method: 'OPTIONS' });
  await send(undefined, 405, { method: 'GET' });
  await send(report(), 404, { path: '/v1/events?target=elsewhere' });
  await send(report(), 404, { path: '/other' });
  await send(report(), 403, { headers: { Origin: 'https://example.com' } });
  await send(report(), 415, { headers: { 'Content-Type': 'text/plain' } });
  await send(report(), 415, { headers: { 'Content-Encoding': 'gzip' } });
  await send(report(), 413, { headers: { 'Content-Length': '4097' } });
  await send(new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(JSON.stringify(report())));
      controller.enqueue(new Uint8Array(4096).fill(32));
      controller.close();
    }
  }), 413);
  await send(new ReadableStream({
    start(controller) { controller.enqueue(new Uint8Array([0xff])); controller.close(); }
  }), 400);
  assert.equal(fetch.mock.callCount(), 0);
});

test('fails closed without both settings and a working rate limiter', async t => {
  const { send, env, fetch } = fixture(t);
  for (const field of Object.keys(env)) {
    const original = env[field];
    delete env[field];
    await send(report(), 503);
    env[field] = original;
  }
  env.EVENT_RATE_LIMIT.limit = async () => { throw Error('private'); };
  await send(report(), 503);
  env.EVENT_RATE_LIMIT.limit = async () => ({ success: false });
  await send(report(), 429);
  env.GA4_MEASUREMENT_ID = 'GTM-INVALID';
  await send(report(), 503);
  assert.equal(fetch.mock.callCount(), 0);
});

test('only upstream success returns 204 and failure details never leave the worker', async t => {
  const { send, fetch } = fixture(t);
  for (const status of [200, 202, 302, 400, 429, 500]) {
    fetch.mock.mockImplementation(async () => new Response('private error', { status }));
    await send(report(), status < 300 ? 204 : 502);
  }
  fetch.mock.mockImplementation(async url => { throw Error(url.toString()); });
  await send(report(), 502);
});
