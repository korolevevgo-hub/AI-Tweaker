'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { spawnSync, execFileSync } = require('node:child_process');
const { options, layout, verify, stage, clients, download } = require('./install.cjs');

const version = '0.4.0';
function sandbox(t) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'AI Tweaker тест '));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  return tmp;
}

test('arguments are strict and reporting is opt-out', () => {
  for (const name of Object.keys(clients)) assert.deepEqual(options([name]), { target: name });
  assert.equal(options(['codex', '--lang', 'ru', '--html', 'First report.html']).lang, 'ru');
  assert.equal(options(['qwen', '--no-report'])['no-report'], true);
  assert(options([]).help);
  for (const invalid of [['codex', 'claude'], ['toString'], ['__proto__'], ['../codex'],
    ['report', '--no-report'], ['mcp', '--no-report', '--html', 'x.html'], ['codex', '--lang', 'de'],
    ['vscode', '--html', 'config.toml'], ['codex', '--html'], ['cursor', '--consent']])
    assert.throws(() => options(invalid));
});

test('native formats have the correct marketplace layout and discovery paths', t => {
  const home = sandbox(t);
  const plan = name => layout(name, version, home);
  assert.equal(options(['agy']).target, 'antigravity');
  assert.equal(plan('antigravity').cli, 'agy');
  for (const name of ['kilo', 'zed', 'opencode', 'opencode-v1']) {
    assert.equal(plan(name).root, plan('mcp').root);
    assert.equal(plan(name).config, name);
  }
  for (const target of ['codex', 'claude', 'droid']) assert.equal(plan(target).inside, 'plugins/ai-tweaker');
  assert.equal(plan('droid').format, 'claude');
  assert.equal(plan('codex').name, 'ai-tweaker-codex');
  for (const target of ['gemini', 'qwen', 'gigacode', 'kimi', 'antigravity']) assert.equal(plan(target).format, target);
  for (const [target, dir] of Object.entries({
    cursor: '.cursor/plugins/local', openhands: '.agents/plugins', vibe: '.vibe/plugins',
  })) assert.equal(plan(target).root, path.join(home, dir, 'ai-tweaker'));
  for (const target of ['vscode', 'copilot', 'mcp', 'kiro', 'devin', 'command-code'])
    assert.equal(plan(target).format, 'agent-plugin');
});

test('repeat setup preserves matching files and refuses foreign files and links', t => {
  const home = sandbox(t), plan = layout('cursor', version, home);
  const from = path.join(home, 'source');
  fs.mkdirSync(from);
  fs.writeFileSync(path.join(from, 'plugin.json'), '{}');
  stage(from, plan, home);
  const file = path.join(plan.root, 'plugin.json'), first = fs.statSync(file).ino;
  stage(from, plan, home);
  assert.equal(fs.statSync(file).ino, first);
  fs.writeFileSync(file, 'user edit');
  assert.throws(() => stage(from, plan, home), /untouched/);
  assert.equal(fs.readFileSync(file, 'utf8'), 'user edit');
  if (process.platform !== 'win32') {
    fs.symlinkSync(from, path.join(home, '.vibe'));
    assert.throws(() => stage(from, layout('vibe', version, home), home), /through a link/);
    assert.deepEqual(fs.readdirSync(from), ['plugin.json']);
  }
});

test('release download checks status, HTTPS and SHA-256', async t => {
  const bytes = Buffer.from('real bundle');
  const hash = createHash('sha256').update(bytes).digest('hex');
  verify(bytes, hash);
  assert.throws(() => verify(Buffer.from('other bundle'), hash), /SHA-256/);
  const url = 'https://example.invalid/bundle';
  const fetch = t.mock.method(globalThis, 'fetch', async () => ({ ok: true, url, body: [bytes] }));
  assert.deepEqual(await download(url), bytes);
  fetch.mock.mockImplementation(async () => ({ ok: false, status: 404 }));
  await assert.rejects(download(url), /404/);
  fetch.mock.mockImplementation(async () => ({ ok: true, url: 'http://example.invalid', body: [bytes] }));
  await assert.rejects(download(url), /download/);
});

test('packaged CLI verifies before extraction, reports offline and checks Codex activation',
    { skip: process.platform === 'win32' }, t => {
  const tmp = sandbox(t), home = path.join(tmp, 'home');
  const host = { 'darwin-arm64': 'darwin-arm64', 'darwin-x64': 'darwin-x86_64',
    'linux-x64': 'linux-x86_64' }[process.platform + '-' + process.arch];
  if (!host) return t.skip('No released build for this CPU');
  const tree = path.join(tmp, 'tree'), archive = path.join(tmp, 'bundle.tar.gz');
  fs.mkdirSync(home);
  fs.mkdirSync(path.join(tree, 'clients/codex/ai-tweaker-codex/plugins/ai-tweaker'), { recursive: true });
  fs.mkdirSync(path.join(tree, 'bin'));
  fs.writeFileSync(path.join(tree, 'bin/ai-tweaker-mcp'), `#!/bin/sh
echo "$@" >> "$HOME/scans"
echo '{"text":"Private test report","html":"<html>Local</html>"}'
`, { mode: 0o755 });
  fs.writeFileSync(path.join(tmp, 'codex'), `#!/bin/sh
echo "$@" >> "$HOME/cli"
case "$*" in
"plugin marketplace list --json") echo '{"marketplaces":[]}' ;;
"plugin list "*) echo '{"installed":[{"pluginId":"ai-tweaker@ai-tweaker-local","version":"0.4.0","installed":true,"enabled":true}]}' ;;
esac
`, { mode: 0o755 });
  execFileSync('tar', ['-czf', archive, '-C', tree, 'bin', 'clients']);
  const digest = createHash('sha256').update(fs.readFileSync(archive)).digest('hex');
  fs.writeFileSync(path.join(tmp, 'package.json'), JSON.stringify({ version }));
  fs.writeFileSync(path.join(tmp, 'bundles.json'), JSON.stringify({ [host]: digest }));
  fs.copyFileSync(path.join(__dirname, 'install.cjs'), path.join(tmp, 'install.cjs'));
  const invoke = (...args) => spawnSync(process.execPath, ['install.cjs', ...args, '--bundle', archive], {
    cwd: tmp, encoding: 'utf8', env: { HOME: home, TMPDIR: tmp, PATH: tmp + ':/usr/bin:/bin' },
  });
  assert.equal(invoke('codex', '--dry-run').status, 0);
  assert.deepEqual(fs.readdirSync(home), []);
  const res = invoke('report', '--lang', 'ru', '--html', 'a.html');
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /Private test report/);
  assert.equal(fs.readFileSync(path.join(tmp, 'a.html'), 'utf8'), '<html>Local</html>');
  assert.equal(fs.statSync(path.join(tmp, 'a.html')).mode & 0o777, 0o600);
  assert.equal(invoke('codex', '--html', 'a.html').status, 1);
  assert.deepEqual(fs.readdirSync(home), ['scans']);
  assert.equal(fs.readFileSync(path.join(home, 'scans'), 'utf8'), '--report overview --lang ru --format bundle\n');
  const install = invoke('codex', '--no-report');
  assert.equal(install.status, 0, install.stderr);
  const calls = fs.readFileSync(path.join(home, 'cli'), 'utf8');
  assert.match(calls, /marketplace add .*ai-tweaker-codex\nplugin add ai-tweaker@ai-tweaker-local/);
  assert.ok(fs.existsSync(path.join(layout('codex', version, home).root, 'plugins/ai-tweaker/bin/ai-tweaker-mcp')));
  fs.appendFileSync(archive, 'tampered');
  assert.match(invoke('codex').stderr, /SHA-256/);
  assert.equal(fs.readFileSync(path.join(home, 'cli'), 'utf8'), calls + 'plugin marketplace list --json\n');
  fs.writeFileSync(path.join(tmp, 'codex'),
    `#!/bin/sh\necho '{"marketplaces":[{"name":"ai-tweaker-local","root":"/old-profile"}]}'\n`);
  assert.match(invoke('codex').stderr, /different ai-tweaker-local/);
});
