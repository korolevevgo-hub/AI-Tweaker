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
const earlierConsent = container + ':' + measurementId;
const consent = earlierConsent + ':clicks-v1';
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
  const listeners = new Map();
  function click(target, button = 0, isTrusted = true) {
    const type = button === 0 ? 'click' : 'auxclick';
    listeners.get(type)({ type, target, isTrusted, button, clientX: 1234, clientY: 5678 });
  }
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
      getElementById: id => ids.get(id),
      addEventListener(type, handler, options) {
        assert.ok(options.capture && options.passive);
        assert.ok(!listeners.has(type), 'One handler per click type');
        listeners.set(type, handler);
      },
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
  return { get: id => ids.get(id), click, scripts, commands, store, window, history, location };
}

for (const options of [
  { host: 'null' }, { host: 'http://localhost' }, { path: '/other/' },
  { host: origin + '.example' }, { store: { get() { throw Error('blocked'); } } }
]) {
  const page = visit({ store: new Map([[storageKey, consent]]), ...options });
  assert.ok(page.get('site-consent').hidden && page.get('site-preferences').hidden);
  assert.equal(page.scripts.length, 0);
}

// Describe only the ancestors used by the delegated click listener.
function hit(section, target, control, ancestors = {}) {
  const nodes = {
    '[data-click-section]': { dataset: { clickSection: section } },
    '[data-click]': { dataset: { click: target } },
    'a, button, input, summary': control && { localName: control },
    ...ancestors
  };
  return {
    id: 'private-id', textContent: 'private text', href: 'https://private.example/secret',
    closest: selector => nodes[selector] || null
  };
}

const { get, click, scripts, commands, store, location } = visit();
const heroLink = hit('hero', 'try_demo', 'a');
const pluginLink = hit('plugins', 'client_guide', 'a');
assert.equal(get('site-consent').hidden, false);
click(heroLink);
click(heroLink, 1);
click(pluginLink);
assert.equal(store.size, 0);
get('site-decline').click();
assert.ok(visit({ store }).get('site-consent').hidden);
click(heroLink);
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
click(heroLink, 0, false);
click(hit('footer', null, 'button', { '#site-consent, #site-preferences': {} }));
click(hit(null, null, 'button', { '#site-consent, #site-preferences': {} }));
assert.deepEqual(commands(), startup, 'Ignore scripts and consent controls');

function expectClick(node, section, target, kind, extra = {}, button = 0) {
  const before = commands().length;
  click(node, button);
  assert.deepEqual(commands().slice(before), [['event', 'site_click', {
    send_to: measurementId, surface: 'website',
    click_section: section, click_target: target, click_kind: kind,
    click_button: ['primary', 'middle', 'secondary', 'other'][button], ...extra
  }]]);
}

// Follow the closest section even when a demo or download panel is nested.
// Label clicks forward to inputs. A disclosure opens after its summary click.
const voidTags = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link',
  'meta', 'param', 'source', 'track', 'wbr']);
const parents = [];
const sections = new Set();
const setup = 'curl -fsSL https://korolevevgo-hub.github.io/AI-Tweaker/install.sh | sh -s --';
const copyCommands = new Map([
  ['plugin-command', ['plugins', setup + ' codex']],
  ['report-command', ['plugins', setup + ' report --html ai-tweaker.html']],
  ['brew-app', ['platforms', 'brew install --cask korolevevgo-hub/tap/ai-tweaker']],
  ['brew-mcp', ['plugins', 'brew install korolevevgo-hub/tap/ai-tweaker-mcp']],
  ['brew-config', ['plugins', 'ai-tweaker-mcp --config mcp']],
  ['brew-path', ['plugins', 'echo "$(brew --prefix)/bin/ai-tweaker-mcp"']]
]);
for (const [markup, closing, tag] of html.matchAll(/<(\/?)([\w-]+)[^>]*>/g)) {
  if (closing) {
    assert.equal(parents.pop()?.tag, tag, 'Unexpected closing tag ' + markup);
    continue;
  }
  const area = markup.match(/data-click-section="([^"]+)"/)?.[1];
  const section = area || parents.at(-1)?.section;
  if (!voidTags.has(tag) && !markup.endsWith('/>')) parents.push({ tag, section });
  if (area) {
    sections.add(area);
    expectClick(hit(area), area, 'content', 'content');
  }
  const key = markup.match(/data-click="([^"]+)"/)?.[1];
  if (key?.startsWith('copy_')) {
    const id = markup.match(/aria-describedby="([^"]+)"/)?.[1];
    assert.ok(copyCommands.has(id), 'Missing or duplicate command for ' + markup);
    const [where, command] = copyCommands.get(id);
    assert.equal(section, where);
    const code = html.split(`<code id="${id}">`)[1]?.split('</code>')[0];
    assert.equal(code?.replace(/<\/?(?:b|span)\b[^>]*>/g, ''), command, 'Check command ' + id);
    copyCommands.delete(id);
  }
  if (['a', 'label', 'select', 'details', 'button'].includes(tag) && !markup.includes('id="site-')) {
    assert.ok(key, 'Missing click target on ' + markup);
  }
  if (!key) continue;
  if (key === 'download') {
    const asset = markup.match(/data-asset="([^"]+)"/)[1];
    const link = { localName: 'a', dataset: { asset } };
    const download_platform = asset.slice('ai-tweaker-'.length).split('.')[0];
    const icon = hit(section, key, null, { 'a, button, input, summary': link });
    expectClick(icon, section, 'download', 'link', { download_platform });
  } else if (tag === 'select') {
    const select = hit(section, key, tag);
    select.value = 'private client';
    expectClick(select, section, key, 'content');
  } else if (tag === 'label' && !markup.includes('for="plugin-client"')) {
    const label = {};
    const input = hit(section, key, null, { label });
    input.localName = 'input';
    label.control = input;
    const before = commands().length;
    click(hit(section, key, null, { label }));
    assert.equal(commands().length, before, 'Skip forwarded label click');
    for (const checked of [true, false]) {
      input.checked = checked;
      expectClick(input, section, key, 'switch', { click_state: checked ? 'on' : 'off' });
    }
  } else if (tag === 'details') {
    for (const open of [false, true]) {
      const summary = { localName: 'summary', closest: selector => selector === 'details' && { open } };
      const node = hit(section, key, null, { 'a, button, input, summary': summary });
      expectClick(node, section, key, 'disclosure', { click_state: open ? 'close' : 'open' });
    }
    expectClick(hit(section, key), section, key, 'content');
  } else {
    const kind = { a: 'link', button: 'button' }[tag] || 'content';
    expectClick(hit(section, key, tag), section, key, kind);
  }
}
assert.equal(parents.length, 0, 'Unclosed tags can change the click section');
assert.equal(copyCommands.size, 0, 'Every command needs a copy button');
assert.deepEqual(sections, new Set(['header', 'hero', 'demo', 'support', 'platforms', 'plugins',
  'faq', 'footer', 'screenshot']));
expectClick(pluginLink, 'plugins', 'client_guide', 'link');
expectClick(hit('plugins', 'private', 'a'), 'plugins', 'content', 'link');
expectClick(hit('plugins', 'guide_windows', 'a'), 'plugins', 'content', 'link');
for (const button of [1, 2, 3]) expectClick(heroLink, 'hero', 'try_demo', 'link', {}, button);
expectClick({ ...hit('screenshot'), id: 'screenshot' }, 'screenshot', 'backdrop', 'content');
expectClick(hit('private', 'private'), 'page', 'content', 'content');
expectClick(hit('hero', 'private'), 'hero', 'content', 'content');
const spoofedLink = { localName: 'a', dataset: { asset: 'private-file.exe' } };
const unknown = hit('hero', 'download', null, { 'a, button, input, summary': spoofedLink });
expectClick(unknown, 'hero', 'content', 'link');
assert.doesNotMatch(JSON.stringify(commands()), /secret|private|ai-tweaker-|\.dmg|distinct_id|korolevevgo-hub\/|install\.(?:sh|ps1)|brew install|npx |curl |scriptblock|--html/);

const other = visit({ store, path: '/AI-Tweaker/index.html' });
assert.equal(other.scripts.length, 1);
get('site-preferences').click();
get('site-decline').click();
click(heroLink);
other.window.storage({ key: storageKey });
other.click(heroLink);
assert.deepEqual(commands().at(-1), ['consent', 'update', denied]);
assert.deepEqual(other.commands().at(-1), ['consent', 'update', denied]);
assert.equal(location.reloads, 1);
assert.equal(other.location.reloads, 1);
assert.equal(visit({ store }).scripts.length, 0);
for (const previous of ['GTM-DIFFERENT', container, earlierConsent, container + ':G-DIFFERENT:clicks-v1']) {
  store.set(storageKey, previous);
  const stale = visit({ store });
  assert.equal(stale.scripts.length, 0);
  assert.equal(stale.get('site-consent').hidden, false);
  stale.click(heroLink);
  assert.deepEqual(stale.commands(), [['consent', 'default', denied]]);
}

// A click can race the storage notification from a tab that just opted out.
const race = visit({ store: new Map([[storageKey, consent]]) });
race.store.set(storageKey, 'off');
race.click(heroLink);
assert.deepEqual(race.commands().at(-1), ['consent', 'update', denied]);
assert.equal(race.location.reloads, 1);

const blocked = visit({ store });
store.set = () => { throw Error('quota'); };
blocked.get('site-allow').click();
assert.equal(blocked.scripts.length, 0);
const readOnly = { get: () => consent };
const enabled = visit({ store: readOnly });
enabled.get('site-decline').click();
assert.equal(enabled.location.reloads, 1);
assert.equal(visit({ store: readOnly, state: enabled.history.state }).scripts.length, 0);
console.log('Website GTM checks passed (offline, consent, click coverage, payload, revocation and storage failures).');
