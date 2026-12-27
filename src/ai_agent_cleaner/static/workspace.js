'use strict';

const sections = {
  overview: ['Overview', ''],
  doctor: ['MCP Doctor', ''],
  profiles: ['Profiles', ''],
  sync: ['Sync', ''],
  usage: ['Usage', ''],
  mcp: ['MCP servers', 'Inspect connections and control which servers an agent may load.'],
  extensions: ['Extensions', 'Manage configured plugins for Codex and Claude Code.'],
  rules: ['Project rules', 'Pause or restore instruction files in this project.'],
  cleanup: ['Cleanup', 'Review local data and move selected caches and logs to the Trash.'],
  permissions: ['Permissions', 'Review system access and restrict what your agents can do.'],
  audit: ['Security audit', 'Review risky settings for Codex, Claude Code and MCP. No changes are made.'],
  activity: ['Activity', 'Find diagnostic files and review what happened in this session.'],
  privacy: ['Privacy', 'Decide whether to share usage statistics from this installation.']
};
const kinds = ['mcp', 'extensions', 'rules'];
let view = 'overview';
let workspace = null;
let scope = 'personal';
let working = false;
let change = null;

function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  use.setAttribute('href', '#i-' + name);
  svg.setAttribute('aria-hidden', 'true');
  svg.append(use);
  return svg;
}

let currentNotice = '';
function notice(message = '', error = false) {
  currentNotice = message;
  $('notice').textContent = typeof message === 'function' ? message() : t(message);
  $('notice').hidden = !message;
  $('notice').classList.toggle('error', error);
}

function lock(value) {
  working = value;
  for (const id of ['settings', 'scopes', 'undo', 'refresh']) {
    $(id).inert = value;
  }
  $('settings').setAttribute('aria-busy', String(value));
}

function go(next) {
  if (working) return;
  view = next;
  if (view === 'rules' && scope === 'personal') {
    workspace = null;
    scope = 'project';
  }
  $('filter').value = '';
  notice();
  renderWorkspace();
  document.querySelector('nav [aria-current]')?.scrollIntoView({block: 'nearest', inline: 'nearest'});
  if (view === 'doctor') window.loadDoctor();
  if (view === 'profiles') window.loadProfiles();
  if (view === 'sync') window.loadSync();
  if (view === 'usage') window.loadUsage();
  if (view === 'privacy') window.updateMetrics?.();
  if (view === 'permissions') window.loadPermissions?.();
  if (view === 'audit') window.loadAudit?.();
  if (view === 'activity') window.loadLogStatus?.();
  if (workspace && !$('settings').hidden && (workspace.needsRefresh || view === 'overview')) {
    inspect(currentLocation());
  }
  window.scrollTo(0, 0);
}

function countKind(kind) {
  return workspace?.items.filter(item => item.kind === kind).length;
}

function state(item) {
  if (item.enabled === null) return 'View only';
  if (item.agent === 'Gemini CLI' && item.kind === 'mcp') return item.enabled ? 'Not excluded' : 'Excluded';
  return item.enabled ? 'On' : 'Off';
}

function entryRow(item) {
  const row = element('div', undefined, 'entry');
  const copy = element('div');
  copy.append(element('bdi', item.name), element('code', item.source), element('small', t(item.hint)));
  const label = element('span', t(state(item)), 'state');
  row.append(copy, label);
  if (item.id) {
    const button = element('button', undefined, 'switch');
    button.setAttribute('role', 'switch');
    button.setAttribute('aria-checked', String(item.enabled));
    button.setAttribute('aria-label', [item.agent, item.name, item.source].join(' · '));
    button.onclick = () => confirmChange(item, false);
    row.append(button);
  }
  return row;
}

function renderInventory() {
  const needle = $('filter').value.toLowerCase().trim();
  const entries = $('entries');
  entries.replaceChildren();
  const items = (workspace?.items || []).filter(item => item.kind === view);
  $('filter').hidden = !items.length;
  const groups = new Map();
  for (const item of items) {
    if (![item.name, item.agent, item.source].some(value => value.toLowerCase().includes(needle))) continue;
    if (!groups.has(item.agent)) groups.set(item.agent, []);
    groups.get(item.agent).push(item);
  }
  if (!groups.size) {
    const empty = {
      mcp: 'No MCP definitions found. Check the Codex, Gemini CLI or Cursor configuration for this location.',
      extensions: 'No plugin flags found. AI Tweaker lists existing Codex and Claude Code plugin settings.',
      rules: 'No supported rules found. Select the folder containing AGENTS.md or other project instructions.'
    };
    entries.append(element('p', t(needle ? 'Nothing matches your search.' : empty[view]), 'no-items'));
  }
  for (const [agent, list] of groups) {
    const group = element('section', undefined, 'item-group');
    group.append(element('h2', agent === 'Shared' ? t(agent) : agent));
    const box = element('div', undefined, 'list');
    box.append(...list.map(entryRow));
    group.append(box);
    entries.append(group);
  }
}

function translateWarning(text) {
  for (const [pattern, template] of [
    [/^Skipped (.+)\. Check its format, permissions, size and links\.$/, 'Skipped {path}. Check its format, permissions, size and links.'],
    [/^Skipped linked or inaccessible folder (.+)\.$/, 'Skipped linked or inaccessible folder {path}.'],
    [/^Could not inspect folder (.+)\.$/, 'Could not inspect folder {path}.'],
    [/^Both versions of (.+) exist\. Resolve the name conflict first\.$/, 'Both versions of {path} exist. Resolve the name conflict first.'],
    [/^Skipped unsafe or inaccessible rule (.+)\.$/, 'Skipped unsafe or inaccessible rule {path}.']
  ]) {
    const match = pattern.exec(text);
    if (match) return t(template, {path: match[1]});
  }
  return t(text);
}

function renderWorkspace() {
  const config = view === 'overview' || kinds.includes(view);
  const personal = scope === 'personal';
  for (const button of document.querySelectorAll('nav button[data-view]')) {
    if (button.dataset.view === view) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  $('pageTitle').textContent = t(sections[view][0]);
  $('subtitle').textContent = t(sections[view][1]);
  $('subtitle').hidden = !sections[view][1];
  $('lastChecked').hidden = !workspace || view !== 'overview';
  if (workspace) {
    $('lastChecked').dateTime = workspace.checkedAt.toISOString();
    const time = workspace.checkedAt.toLocaleTimeString(document.documentElement.lang, {
      hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
    });
    $('lastChecked').textContent = t('Last checked at {time}', {time});
  }
  $('settings').hidden = !config;
  $('doctor').hidden = view !== 'doctor';
  $('profiles').hidden = view !== 'profiles';
  $('sync').hidden = view !== 'sync';
  $('usage').hidden = view !== 'usage';
  $('activity').hidden = view !== 'activity';
  $('cleanup').hidden = view !== 'cleanup';
  $('privacy').hidden = view !== 'privacy';
  $('permissions').hidden = view !== 'permissions';
  $('audit').hidden = view !== 'audit';
  document.querySelector('.toolbar').hidden = !config;
  $('personal').setAttribute('aria-pressed', String(Boolean(personal)));
  $('project').setAttribute('aria-pressed', String(!personal));
  $('openProject').hidden = personal || Boolean(workspace);
  $('refresh').hidden = !workspace && !personal;
  $('undo').hidden = !workspace?.undo;
  $('undo').title = workspace?.undo?.name || '';
  if (workspace?.undo) {
    const labels = {mcp: 'Undo MCP change', extensions: 'Undo plugin change', rules: 'Undo rule change'};
    $('undoLabel').textContent = t(labels[workspace.undo.kind]);
  }
  $('location').hidden = !workspace || (personal && view === 'overview');
  $('activeRoot').textContent = workspace?.root || '';
  $('changeFolder').hidden = personal;
  $('warnings').hidden = !workspace?.warnings.length;
  $('warnings').replaceChildren(...(workspace?.warnings || []).map(text => element('div', translateWarning(text))));
  $('overview').hidden = view !== 'overview' || !workspace;
  $('inventory').hidden = !workspace || !kinds.includes(view);
  if (!workspace) $('overview').replaceChildren();
  $('fileNote').hidden = view === 'overview' && Boolean(workspace);
  if (!$('inventory').hidden) renderInventory();
  $('fileNote').textContent = t(workspace
    ? 'States reflect this file. Other settings and trust policies may override them. Restart the affected agent after changes.'
    : 'Only existing settings are listed. AI Tweaker never starts an MCP server or runs plugin code.');
}

function openProject() {
  if (working) return;
  if (view === 'audit') view = 'overview';
  scope = 'project';
  workspace = null;
  $('filter').value = '';
  notice();
  renderWorkspace();
  $('projectPath').focus();
}

async function inspect(location, message = '') {
  lock(true);
  notice('Reading local settings…');
  try {
    workspace = await requestJson('/api/workspace', location);
    scope = workspace.scope;
    workspace.checkedAt = new Date();
    if (workspace.scope === 'project') $('projectPath').value = workspace.root;
    if (workspace.scope === 'personal' && view === 'rules') view = 'overview';
    if (view === 'overview') {
      workspace.audit = await requestJson('/api/audit', checkLocation(scope)).catch(() => null);
    }
    renderWorkspace();
    if (view === 'overview') renderOverview(workspace);
    notice(message);
  } catch (error) {
    workspace = null;
    scope = location.scope;
    renderWorkspace();
    notice(() => (message ? (typeof message === 'function' ? message() : t(message)) + ' ' : '') +
      (error.describe?.() || error.message), true);
  } finally {
    lock(false);
  }
}

// A second browser tab may have selected a different project on the same server.
function checkLocation(target) {
  return target === 'project' ? {scope: target, expectedRoot: workspace.root} : {scope: target};
}

function currentLocation() {
  return scope === 'personal' ? {scope: 'personal'} : {scope: 'project', root: workspace.root};
}

function confirmChange(item, undo) {
  if (working || !item.id) return;
  change = {item, undo};
  const gemini = item.agent === 'Gemini CLI' && item.kind === 'mcp';
  const question = undo ? 'Undo change to “{name}”?' : gemini
    ? (item.enabled ? 'Exclude “{name}”?' : 'Remove exclusion for “{name}”?')
    : item.enabled ? 'Disable “{name}”?' : 'Enable “{name}”?';
  $('changeTitle').textContent = t(question, {name: item.name});
  const where = workspace.scope === 'personal' ? 'Personal settings apply across projects.' : 'This change affects the selected project.';
  $('effect').textContent = undo ? t('Restore the previous file state if it is still safe to do so.')
    : t(where) + ' ' + t(gemini ? 'Updates only the exclusion list in this file.' : item.hint);
  $('changePath').textContent = workspace.root + '\n' + item.source + (item.target ? ' → ' + item.target : '');
  const warning = !undo && item.kind !== 'rules' && !item.enabled
    ? t('Enable only sources you trust. Your agent may execute code when it starts.') + ' ' : '';
  $('caution').textContent = warning + t(undo ? 'Restart the affected agent after restoring.' :
    'You can undo the last change until the next edit or until you close AI Tweaker.');
  $('confirmChange').textContent = t(undo ? 'Undo change' : 'Apply change');
  $('changeDialog').returnValue = 'cancel';
  $('changeDialog').showModal();
}

$('changeDialog').onclose = async () => {
  const pendingChange = change;
  change = null;
  if (!pendingChange || $('changeDialog').returnValue !== 'ok' || working) return;
  const {item, undo} = pendingChange;
  const location = currentLocation();
  lock(true);
  try {
    await requestJson(undo ? '/api/undo' : '/api/toggle', {id: item.id});
    const {name, source} = item;
    const message = () => t(undo ? 'Restored {name}.' : 'Updated {name}.', {name});
    log(() => message() + ' ' + source);
    await inspect(location, message);
  } catch (error) {
    lock(false);
    notice(error.describe || error.message, true);
  }
};

document.querySelectorAll('nav button[data-view]').forEach(button => {
  button.onclick = () => go(button.dataset.view);
});
$('project').onclick = () => {
  if (!workspace || workspace.scope !== 'project') openProject();
};
$('changeFolder').onclick = openProject;
$('personal').onclick = $('openPersonal').onclick = () => {
  $('filter').value = '';
  inspect({scope: 'personal'});
};
$('refresh').onclick = () => inspect(currentLocation());
$('filter').oninput = renderInventory;
$('undo').onclick = () => confirmChange(workspace.undo, true);
$('openProject').onsubmit = event => {
  event.preventDefault();
  if (!working) inspect({scope: 'project', root: $('projectPath').value});
};
$('browse').onclick = async () => {
  lock(true);
  try {
    const result = await requestJson('/api/browse', {});
    if (result.root) {
      $('projectPath').value = result.root;
      await inspect({scope: 'project', root: result.root});
    }
  } catch (error) {
    notice(error.describe || error.message, true);
  } finally {
    lock(false);
  }
};
document.addEventListener('languagechange', () => {
  renderWorkspace();
  if (view === 'overview' && workspace) renderOverview(workspace);
  notice(currentNotice, $('notice').classList.contains('error'));
});
document.addEventListener('DOMContentLoaded', () => {
  renderWorkspace();
  inspect({scope: 'personal'});
});
