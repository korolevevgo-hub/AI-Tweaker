'use strict';

// This fake browser observes GTM startup and events without loading any tags.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { join } = require('node:path');
const load = name => readFileSync(join(__dirname, '..', 'site', name), 'utf8');
const html = load('index.html');
const script = load('metrics.js');
const container = 'GTM-TXS6G9FB';
const measurementId = 'G-6LPX85RT52';
const consent = container + ':' + measurementId;
const origin = 'https://korolevevgo-hub.github.io';
const storageKey = 'ai-tweaker.site-analytics.gtm.v1';
const denied = {
  analytics_storage: 'denied', ad_storage: 'denied',
  ad_user_data: 'denied', ad_personalization: 'denied'
};
assert.match(html, /<script defer src="metrics\.js"><\/script>/);
assert.doesNotMatch(html, /googletagmanager\.com|google-analytics\.com|<iframe|preconnect|dns-prefetch/i);

function element() {
  return { addEventListener(type, fn) { this[type] = fn; }, focus() {} };
}

function visit({ host = origin, path = '/AI-Tweaker/', store = new Map(), state = null } = {}) {
  const ids = new Map([...html.matchAll(/<[^>]+ id="([^"]+)"[^>]*>/g)]
    .map(([tag, id]) => [id, { ...element(), hidden: tag.includes(' hidden') }]));
  const rows = [...html.matchAll(/data-asset="([^"]+)"/g)]
    .map(([, asset]) => ({ ...element(), dataset: { asset } }));
  const scripts = [];
  const window = element();
  const history = { state, replaceState(value) { this.state = value; } };
  const location = {
    origin: host, pathname: path, search: '?private=secret', hash: '#secret',
    reloads: 0, reload() { this.reloads++; }
  };
  runInNewContext(script, {
    window, history, location,
    document: {
      getElementById: id => ids.get(id), querySelectorAll: () => rows,
      referrer: 'https://private.example/secret',
      createElement(tag) { assert.equal(tag, 'script'); return {}; },
      head: { appendChild(node) { scripts.push(node); } }
    },
    localStorage: {
      getItem: name => store.get(name) ?? null,
      setItem: (name, value) => store.set(name, value),
      removeItem: name => store.delete(name)
    }
  });
  const commands = () => JSON.parse(JSON.stringify(window.dataLayer?.map(entry =>
    entry.event ? entry : Array.from(entry)) || []));
  return { get: id => ids.get(id), rows, scripts, commands, store, window, history, location };
}

for (const options of [
  { host: 'null' }, { host: 'http://localhost' }, { path: '/other/' },
  { host: origin + '.example' }, { store: { get() { throw Error('blocked'); } } }
]) {
  const page = visit({ store: new Map([[storageKey, consent]]), ...options });
  assert.ok(page.get('site-consent').hidden && page.get('site-preferences').hidden);
  assert.equal(page.scripts.length, 0);
}

const { get, rows, scripts, commands, store, location } = visit();
const click = { target: { closest: selector => selector === 'a' } };
assert.equal(get('site-consent').hidden, false);
get('server').change();
rows[0].click(click);
assert.equal(store.size, 0);
get('site-decline').click();
assert.ok(visit({ store }).get('site-consent').hidden);
get('extension').change();
assert.deepEqual(commands(), [['consent', 'default', denied]]);
assert.equal(scripts.length, 0);
assert.equal(location.reloads, 0);

get('site-preferences').click();
get('site-allow').click();
get('site-preferences').click();
get('site-allow').click();
assert.deepEqual(scripts, [{
  src: 'https://www.googletagmanager.com/gtm.js?id=' + container,
  async: true, referrerPolicy: 'no-referrer'
}]);
const startup = commands();
assert.deepEqual(startup[0], ['consent', 'default', denied]);
assert.deepEqual(startup[1], ['consent', 'update', { ...denied, analytics_storage: 'granted' }]);
assert.equal(startup[2][0], 'set');
assert.equal(startup[2][1].page_location, origin + '/AI-Tweaker/');
assert.equal(startup[2][1].page_referrer, '');
assert.equal(startup[2][1].allow_google_signals, false);
assert.equal(startup[2][1].allow_ad_personalization_signals, false);
assert.equal(startup[2][1].surface, 'website');
assert.equal(startup[3].event, 'gtm.js');
assert.ok(Number.isInteger(startup[3]['gtm.start']));
assert.equal(startup.length, 4, 'Only the native Google tag sends page_view');
assert.equal(store.get(storageKey), consent);
for (const id of ['server', 'extension', 'instruction']) get(id).change();
rows[0].click({ target: { closest: () => null } });
for (const row of rows) row.click(click);
assert.deepEqual(commands().slice(4), [
  ...['mcp', 'extension', 'rule'].map(kind =>
    ['event', 'site_demo', { send_to: measurementId, surface: 'website', kind }]),
  ...['macos-arm64', 'macos-x86_64', 'windows-x86_64', 'linux-x86_64']
    .map(download_platform =>
      ['event', 'site_download_click', { send_to: measurementId, surface: 'website', download_platform }])
]);
assert.doesNotMatch(JSON.stringify(commands()), /secret|private|ai-tweaker-|\.dmg|distinct_id/);

const other = visit({ store, path: '/AI-Tweaker/index.html' });
assert.equal(other.scripts.length, 1);
get('site-preferences').click();
get('site-decline').click();
get('server').change();
other.window.storage({ key: storageKey });
other.get('extension').change();
assert.deepEqual(commands().at(-1), ['consent', 'update', denied]);
assert.deepEqual(other.commands().at(-1), ['consent', 'update', denied]);
assert.equal(location.reloads, 1);
assert.equal(other.location.reloads, 1);
assert.equal(visit({ store }).scripts.length, 0);
for (const previous of ['GTM-DIFFERENT', container, container + ':G-DIFFERENT']) {
  store.set(storageKey, previous);
  assert.equal(visit({ store }).scripts.length, 0);
}

const blocked = visit({ store });
store.set = () => { throw Error('quota'); };
blocked.get('site-allow').click();
assert.equal(blocked.scripts.length, 0);
const readOnly = { get: () => consent };
const enabled = visit({ store: readOnly });
enabled.get('site-decline').click();
assert.equal(enabled.location.reloads, 1);
assert.equal(visit({ store: readOnly, state: enabled.history.state }).scripts.length, 0);
console.log('Website GTM checks passed (offline, consent order, payload, opt-out and storage failures).');
