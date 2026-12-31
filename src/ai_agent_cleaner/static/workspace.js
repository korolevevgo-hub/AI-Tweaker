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
  audit: ['Security audit', 'Review risky settings for Codex, Claude Code, Antigravity and MCP. No changes are made.'],
  activity: ['Activity', 'Find diagnostic files and review what happened in this session.'],
  recovery: ['Recovery', 'Review earlier changes to settings and rules on this device.'],
  about: ['About', ''],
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
  for (const id of ['settings', 'scopes', 'undo', 'refresh', 'addEntry']) {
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
  if (view === 'recovery') window.loadRecovery();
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

const addLabels = {mcp: 'Add MCP server', extensions: 'Add plugin', rules: 'Add rule'};

// Project instructions belong to Copilot. Its editor connection belongs in
// VS Code's MCP file. Always show the actual agent and path in the editor.
function additionAgent(kind, agent) {
  return kind === 'mcp' && agent === 'GitHub Copilot' ? 'VS Code' : agent;
}

function chooseAddition(agent) {
  if (!workspace || working) return;
  const options = kinds.filter(kind => workspace.addTargets.some(target =>
    target.kind === kind && (!agent || target.agent === additionAgent(kind, agent) ||
      (target.agent === 'Claude Code / Copilot' && agent === 'Claude Code'))));
  if (options.length === 1) return window.openAddition(options[0], agent);
  if (!options.length) return;
  const dialog = element('dialog', undefined, 'add-choices');
  dialog.setAttribute('aria-labelledby', 'chooseEntry');
  const title = element('h2', agent ? t('Add for {agent}', {agent}) : t('Add'));
  title.id = 'chooseEntry';
  dialog.append(title, element('p', workspace.scope === 'personal' ? t('Personal settings') : workspace.root, 'note'));
  for (const kind of options) {
    const button = element('button', undefined, 'choice');
    button.dataset.kind = kind;
    button.append(icon(kind), element('span', t(addLabels[kind])));
    button.onclick = () => {
      dialog.close();
      window.openAddition(kind, agent);
    };
    dialog.append(button);
  }
  const cancel = element('button', t('Cancel'), 'link');
  cancel.onclick = () => dialog.close();
  dialog.append(cancel);
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}

function agentAddButton(agent, kind) {
  const name = agent === 'Shared' ? t('Shared') : agent;
  const button = element('button', undefined, 'agent-add');
  button.title = t('Add for {agent}', {agent: name});
  button.setAttribute('aria-label', button.title);
  button.setAttribute('aria-haspopup', 'dialog');
  button.append(icon('plus'));
  button.onclick = () => kind ? window.openAddition(kind, agent) : chooseAddition(agent);
  return button;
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
      mcp: 'No MCP servers here yet. Add one using a URL or a local command.',
      extensions: 'No plugin settings here yet. Add a plugin by its marketplace identifier.',
      rules: 'No project rules here yet. Create an instruction file for your agent.'
    };
    entries.append(element('p', t(needle ? 'Nothing matches your search.' : empty[view]), 'no-items'));
  }
  for (const [agent, list] of groups) {
    const group = element('section', undefined, 'item-group');
    const heading = element('h2');
    heading.append(element('span', agent === 'Shared' ? t(agent) : agent), agentAddButton(agent, view));
    group.append(heading);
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
  $('updateNotice').hidden = view !== 'overview';
  $('addEntry').hidden = !config || !workspace;
  $('addEntry').querySelector('span').textContent = t(addLabels[view] || 'Add');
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
  $('recovery').hidden = view !== 'recovery';
  $('about').hidden = view !== 'about';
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
    $('undoLabel').textContent = t(workspace.undo.added ? 'Undo addition' : labels[workspace.undo.kind]);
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
    : 'AI Tweaker saves settings locally. It never starts an MCP server or runs plugin code.');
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

function undoDescription(item) {
  return t(item.created ? 'Undo removes this new file only if it is unchanged. Folders are kept.'
    : 'Restore the previous file state if it is still safe to do so.');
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
  $('effect').textContent = undo ? undoDescription(item)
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
$('addEntry').onclick = () => {
  if (kinds.includes(view)) window.openAddition(view);
  else chooseAddition();
};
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
