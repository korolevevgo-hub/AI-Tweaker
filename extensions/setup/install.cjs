#!/usr/bin/env node
'use strict';

// This file runs directly from the release tarball. No install hooks or dependencies.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const { parseArgs, stripVTControlCharacters } = require('node:util');

const releases = 'https://github.com/korolevevgo-hub/AI-Tweaker/releases/download';
const hosts = { 'darwin-arm64': 'darwin-arm64', 'darwin-x64': 'darwin-x86_64',
  'linux-x64': 'linux-x86_64', 'win32-x64': 'win32-amd64' };
const market = 'ai-tweaker-local';
const pluginId = 'ai-tweaker@' + market;
const windows = process.platform === 'win32';
const executable = windows ? 'ai-tweaker-mcp.exe' : 'ai-tweaker-mcp';
const limit = 128 * 1024 * 1024;
const clients = {
  codex: { cli: 'codex', format: 'codex' },
  claude: { cli: 'claude', format: 'claude' },
  droid: { cli: 'droid', format: 'claude' },
  copilot: { cli: 'copilot' },
  qwen: { cli: 'qwen', format: 'qwen' },
  gigacode: { cli: 'gigacode', format: 'gigacode' },
  gemini: { cli: 'gemini', format: 'gemini' },
  antigravity: { cli: 'agy', format: 'antigravity' }, kiro: { cli: 'kiro-cli' },
  devin: { cli: 'devin' }, 'command-code': { cli: 'cmd' },
  cursor: { format: 'cursor', directory: '.cursor/plugins/local' },
  vibe: { directory: '.vibe/plugins' }, openhands: { directory: '.agents/plugins' },
  kimi: { format: 'kimi' }, vscode: {}, report: {},
  mcp: { config: 'mcp' }, kilo: { config: 'kilo' }, zed: { config: 'zed' },
  opencode: { config: 'opencode' }, 'opencode-v1': { config: 'opencode-v1' },
};

function options(args) {
  const { positionals, values } = parseArgs({ args, allowPositionals: true, options: {
    lang: { type: 'string' }, html: { type: 'string' }, bundle: { type: 'string' },
    'no-report': { type: 'boolean' }, 'dry-run': { type: 'boolean' },
    help: { type: 'boolean', short: 'h' },
  } });
  if (values.help || !args.length) return { help: true };
  const target = positionals[0] === 'agy' ? 'antigravity' : positionals[0];
  if (positionals.length !== 1 || !Object.hasOwn(clients, target))
    throw Error('Choose one client or report. See --help.');
  if (values.lang !== undefined && !['ru', 'en'].includes(values.lang)) throw Error('Use --lang ru or --lang en.');
  if (values['no-report'] && (target === 'report' || values.html || values.lang))
    throw Error('--no-report cannot be combined with report, --lang or --html.');
  if (values.html !== undefined && !/\.html?$/i.test(values.html)) throw Error('Choose a new .html file.');
  if (values.bundle === '') throw Error('Specify a local bundle file.');
  return { target, ...values };
}

function layout(target, version, home) {
  const client = clients[target];
  const format = client.format || 'agent-plugin';
  const name = format === 'codex' ? 'ai-tweaker-codex' : format === 'claude' ? market : 'ai-tweaker';
  const inside = ['codex', 'claude'].includes(format) ? 'plugins/ai-tweaker' : '.';
  const parent = path.join(home, client.directory || '.local/share/ai-tweaker/plugins/' + version + '/' + (client.config ? 'mcp' : target));
  return { ...client, format, name, inside, root: path.join(parent, name) };
}

async function download(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(120000) });
  if (!response.ok || !response.body || !response.url.startsWith('https://'))
    throw Error('Could not download the plugin bundle (HTTP ' + response.status + ').');
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > limit) throw Error('Bundle size limit exceeded.');
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

function localBundle(file) {
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.size > limit) throw Error('Expected a local plugin bundle.');
  return fs.readFileSync(file);
}

function verify(bytes, digest) {
  if (createHash('sha256').update(bytes).digest('hex') !== digest)
    throw Error('SHA-256 mismatch. Stopped before extracting the plugin.');
}

// npx prepends project node_modules/.bin directories. Never select a repository's
// local CLI or a relative PATH entry when registering a personal plugin.
function findProgram(name) {
  if (name === 'tar') {
    const tar = windows ? path.join(process.env.SystemRoot, 'System32', 'tar.exe') : '/usr/bin/tar';
    if (fs.existsSync(tar)) return tar;
  }
  for (const dir of process.env.PATH.split(path.delimiter)) {
    if (!path.isAbsolute(dir) || /[\\/]node_modules[\\/]\.bin[\\/]?$/i.test(dir)) continue;
    for (const suffix of windows ? ['.exe', '.cmd'] : ['']) {
      const file = path.join(dir, name + suffix);
      if (windows && name === 'cmd' && suffix === '.exe') continue; // Windows command processor
      try {
        fs.accessSync(file, fs.constants.X_OK);
        if (fs.statSync(file).isFile()) return file;
      } catch { /* Continue the PATH search. */ }
    }
  }
  throw Error('Could not find ' + name + ' on PATH. Install it first, or use report for a standalone check.');
}

function run(file, args, cwd, capture = false) {
  const opts = { cwd, stdio: capture ? ['ignore', 'pipe', 'pipe'] : 'inherit', encoding: 'utf8' };
  const name = path.basename(file);
  if (windows && /\.cmd$/i.test(file)) {
    // Windows npm shims need cmd.exe. Accept only simple quoted arguments.
    const words = [file, ...args];
    if (words.some(w => /["%&|<>^!\r\n]/.test(w))) throw Error('Unsupported path for a Windows CLI shim.');
    args = ['/d', '/v:off', '/s', '/c', '"' + words.map(w => '"' + w + '"').join(' ') + '"'];
    file = path.join(process.env.SystemRoot, 'System32', 'cmd.exe');
    opts.windowsVerbatimArguments = true;
  }
  const result = spawnSync(file, args, opts);
  if (result.error || result.status !== 0)
    throw Error(name + ' did not finish successfully. Check the client version, permissions and any prompts.');
  return result.stdout;
}

function identical(source, dest) {
  const a = fs.lstatSync(source), b = fs.lstatSync(dest);
  if (a.isFile()) return b.isFile() && a.size === b.size &&
    (windows || (a.mode & 0o111) === (b.mode & 0o111)) && fs.readFileSync(source).equals(fs.readFileSync(dest));
  if (!a.isDirectory() || !b.isDirectory()) return false;
  const names = fs.readdirSync(source);
  const existing = new Set(fs.readdirSync(dest));
  return existing.size === names.length && names.every(name => existing.has(name) &&
    identical(path.join(source, name), path.join(dest, name)));
}

function stage(folder, plan, home) {
  const parent = path.dirname(plan.root);
  let current = home;
  for (const part of path.relative(home, parent).split(path.sep)) {
    current = path.join(current, part);
    const stat = fs.lstatSync(current, { throwIfNoEntry: false });
    if (!stat) fs.mkdirSync(current, { mode: 0o700 });
    else if (!stat.isDirectory()) throw Error('Refusing to install through a link or file: ' + current);
  }
  if (fs.lstatSync(plan.root, { throwIfNoEntry: false })) {
    if (!identical(folder, plan.root)) throw Error('Existing files differ. Left them untouched: ' + plan.root);
    return;
  }
  const tmp = fs.mkdtempSync(path.join(parent, '.setup-'));
  try {
    const staged = path.join(tmp, plan.name);
    fs.cpSync(folder, staged, { recursive: true, force: false, errorOnExist: true });
    fs.renameSync(staged, plan.root);
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
}

function codexMarketplace(cli, root, tmp) {
  const { marketplaces } = JSON.parse(run(cli, ['plugin', 'marketplace', 'list', '--json'], tmp, true));
  const known = marketplaces.find(m => m.name === market);
  if (!known) return false;
  if (!known.root || !fs.existsSync(known.root) || !fs.existsSync(root) ||
      fs.realpathSync(known.root) !== fs.realpathSync(root))
    throw Error('A different ai-tweaker-local marketplace is registered. Review it in Codex before switching, or run report without installing.');
  return true;
}

function register(target, plan, cli, tmp, version, known) {
  const root = plan.root;
  const call = (args, capture) => run(cli, args, tmp, capture);
  if (target === 'codex') {
    if (!known) call(['plugin', 'marketplace', 'add', root]);
    call(['plugin', 'add', pluginId]);
    const listing = JSON.parse(call(['plugin', 'list', '--marketplace', market, '--json'], true));
    if (!listing.installed.some(p => p.pluginId === pluginId && p.enabled && p.installed && p.version === version))
      throw Error('Codex did not confirm an enabled AI Tweaker ' + version + '. Check your plugins.');
  } else if (['claude', 'droid', 'copilot'].includes(target)) {
    call(['plugin', 'marketplace', 'add', root]);
    call(['plugin', 'install', pluginId, ...(target === 'droid' ? ['--scope', 'user'] : [])]);
  } else if (['qwen', 'gigacode', 'gemini'].includes(target)) {
    if (target === 'gemini') call(['extensions', 'validate', root]);
    call(['extensions', 'install', root]);
    const listing = stripVTControlCharacters(call(['extensions', 'list'], true));
    const label = 'ai-tweaker (' + version + ')';
    if (!listing.split(/\r?\n/).some(line => line.trim().replace(/^✓\s*/, '') === label))
      throw Error('The client did not confirm AI Tweaker ' + version + '. Check its extension list.');
  } else if (target === 'antigravity') {
    call(['plugin', 'validate', root]);
    call(['plugin', 'install', root]);
  } else if (target === 'kiro') call(['powers', 'install', root]);
  else if (target === 'devin') call(['plugins', 'install', '--local', root]);
  else if (target === 'command-code') call(['plugins', 'add', root]);
  else if (target === 'kimi') return console.log('In Kimi Code run /plugins install ' + root);
  else if (target === 'vscode') return console.log('VS Code → Chat: Install Plugin from Source → ' + root);
  else if (plan.config) {
    console.log('Merge this private entry into the client’s MCP settings. Keep the existing servers.');
    return run(path.join(root, 'bin', executable), ['--config', plan.config], tmp);
  }
  console.log('AI Tweaker · ' + target + ' · ' + version + ' installed. ' +
    (target === 'cursor' ? 'Run Developer: Reload Window.' : target === 'vibe' ? 'Run /reload-plugins.' :
      'Restart your client and check its plugin list.'));
}

function report(binary, opts, tmp) {
  const args = ['--report', 'overview'];
  if (opts.lang) args.push('--lang', opts.lang);
  if (!opts.html) return run(binary, args, tmp);
  const output = JSON.parse(run(binary, [...args, '--format', 'bundle'], tmp, true));
  console.log(output.text);
  fs.writeFileSync(opts.html, output.html, { flag: 'wx', mode: 0o600 });
  console.log('HTML · ' + path.resolve(opts.html));
}

async function main(args) {
  const opts = options(args);
  if (opts.help) {
    console.log('AI Tweaker · choose one target\n  ' + Object.keys(clients).join(' | ') +
      '\n  --lang en|ru   --html NEW.html   --no-report   --dry-run   --bundle FILE.tar.gz');
    return;
  }
  if (Number(process.versions.node.split('.')[0]) < 22) throw Error('Node.js 22+ is required.');
  const { version } = require('./package.json');
  const host = hosts[process.platform + '-' + process.arch];
  const digest = require('./bundles.json')[host];
  if (!host || !digest) throw Error('No matching build. See the local build guide in extensions/INSTALL.md.');
  const home = os.homedir();
  const plan = layout(opts.target, version, home);
  const url = releases + '/plugins-v' + version + '/ai-tweaker-plugins-' + version + '-' + host + '.tar.gz';
  if (opts['dry-run']) {
    console.log('Dry run · SHA-256 ' + digest + '\n' + (opts.bundle || url));
    if (opts.target !== 'report') console.log(opts.target + ' → ' + plan.root);
    if (!opts['no-report']) console.log('Local overview' + (opts.html ? ' → ' + opts.html : ''));
    return;
  }
  if (opts.html && (fs.lstatSync(opts.html, { throwIfNoEntry: false }) || !fs.statSync(path.dirname(opts.html)).isDirectory()))
    throw Error('Choose a new HTML filename in an existing directory. Nothing was overwritten.');
  const tar = findProgram('tar');
  const cli = plan.cli && findProgram(plan.cli);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ai-tweaker-'));
  try {
    const known = opts.target === 'codex' && codexMarketplace(cli, plan.root, tmp);
    console.error('AI Tweaker ' + version + ' · ' + host + ' · ' + (opts.bundle ? 'checking bundle…' : 'downloading bundle…'));
    const bytes = opts.bundle ? localBundle(opts.bundle) : await download(url);
    verify(bytes, digest);
    const archive = path.join(tmp, 'bundle.tar.gz');
    fs.writeFileSync(archive, bytes, { flag: 'wx' });
    run(tar, ['-xzf', archive], tmp);
    const binary = path.join(tmp, 'bin', executable);
    fs.accessSync(binary, fs.constants.X_OK);
    if (opts.target !== 'report') {
      const folder = path.join(tmp, 'clients', plan.format, plan.name);
      fs.cpSync(path.join(tmp, 'bin'), path.join(folder, plan.inside, 'bin'), { recursive: true });
      stage(folder, plan, home);
      register(opts.target, plan, cli, tmp, version, known);
    }
    if (!opts['no-report']) report(binary, opts, tmp);
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
}

module.exports = { options, layout, verify, stage, clients, download };
if (require.main === module) main(process.argv.slice(2)).catch(error => {
  console.error('AI Tweaker · ' + error.message);
  process.exitCode = 1;
});
