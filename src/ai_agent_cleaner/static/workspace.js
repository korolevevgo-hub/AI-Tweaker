'use strict';

const sections = {
  overview: ['Overview', 'Choose where to manage your AI tools.'],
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

function notice(message = '', error = false) {
  $('notice').textContent = message;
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
  if (view === 'rules' && workspace?.scope === 'personal') workspace = null;
  $('filter').value = '';
  notice();
  renderWorkspace();
  if (view === 'privacy') window.updateMetrics?.();
  if (view === 'permissions') window.loadPermissions?.();
  if (view === 'audit') window.loadAudit?.();
  if (view === 'activity') window.loadLogStatus?.();
  if (workspace?.needsRefresh && !$('settings').hidden) inspect(currentLocation());
  window.scrollTo(0, 0);
}

function countKind(kind) {
  return workspace?.items.filter(item => item.kind === kind).length;
}

function overviewRow(kind) {
  const button = element('button', undefined, 'overview-row ' + kind);
  const mark = element('span', undefined, 'mark');
  mark.append(icon(kind));
  const copy = element('span');
  const descriptions = {
    mcp: 'Codex, Gemini CLI, Cursor and more',
    extensions: 'Codex and Claude Code plugins',
    rules: 'AGENTS.md, CLAUDE.md, Cursor rules and more'
  };
  copy.append(element('strong', sections[kind][0]), element('small', descriptions[kind]));
  const count = kind === 'rules' && workspace?.scope === 'personal' ? 'Open project' : countKind(kind);
  button.append(mark, copy, element('span', count, 'number'), icon('arrow'));
  button.onclick = () => go(kind);
  return button;
}

function state(item) {
  if (item.enabled === null) return 'View only';
  if (item.agent === 'Gemini CLI' && item.kind === 'mcp') return item.enabled ? 'Not excluded' : 'Excluded';
  return item.enabled ? 'On' : 'Off';
}

function entryRow(item) {
  const row = element('div', undefined, 'entry');
  const copy = element('div');
  copy.append(element('bdi', item.name), element('code', item.source), element('small', item.hint));
  const label = element('span', state(item), 'state');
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
    entries.append(element('p', needle ? 'Nothing matches your search.' : empty[view], 'no-items'));
  }
  for (const [agent, list] of groups) {
    const group = element('section', undefined, 'item-group');
    group.append(element('h2', agent));
    const box = element('div', undefined, 'list');
    box.append(...list.map(entryRow));
    group.append(box);
    entries.append(group);
  }
}

function renderWorkspace() {
  const config = view === 'overview' || kinds.includes(view);
  const personal = workspace?.scope === 'personal';
  for (const button of document.querySelectorAll('nav button')) {
    if (button.dataset.view === view) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
    const badge = button.querySelector('span');
    if (badge) badge.textContent = personal && button.dataset.view === 'rules'
      ? '' : (countKind(button.dataset.view) ?? '');
  }
  $('pageTitle').textContent = sections[view][0];
  $('subtitle').textContent = view === 'overview' && workspace
    ? 'Select a category to review its configuration.' : sections[view][1];
  $('settings').hidden = !config;
  $('activity').hidden = view !== 'activity';
  $('cleanup').hidden = view !== 'cleanup';
  $('privacy').hidden = view !== 'privacy';
  $('permissions').hidden = view !== 'permissions';
  $('audit').hidden = view !== 'audit';
  document.querySelector('.toolbar').hidden = !config;
  $('personal').setAttribute('aria-pressed', String(Boolean(personal)));
  $('project').setAttribute('aria-pressed', String(!personal));
  $('openProject').hidden = Boolean(workspace);
  $('refresh').hidden = !workspace;
  $('undo').hidden = !workspace?.undo;
  $('undo').title = workspace?.undo?.name || '';
  $('location').hidden = !workspace;
  $('activeRoot').textContent = workspace?.root || '';
  $('changeFolder').hidden = personal;
  $('warnings').hidden = !workspace?.warnings.length;
  $('warnings').replaceChildren(...(workspace?.warnings || []).map(text => element('div', text)));
  $('overview').hidden = view !== 'overview';
  $('inventory').hidden = !workspace || !kinds.includes(view);
  if (view === 'overview') $('overview').replaceChildren(...kinds.map(overviewRow));
  if (!$('inventory').hidden) renderInventory();
  $('fileNote').textContent = workspace
    ? 'States reflect this file. Other settings and trust policies may override them. Restart the affected agent after changes.'
    : 'Only existing settings are listed. AI Tweaker never starts an MCP server or runs plugin code.';
}

function openProject() {
  if (working) return;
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
    if (workspace.scope === 'project') $('projectPath').value = workspace.root;
    if (workspace.scope === 'personal' && view === 'rules') view = 'overview';
    renderWorkspace();
    notice(message);
  } catch (error) {
    workspace = null;
    renderWorkspace();
    notice((message ? message + ' ' : '') + error.message, true);
  } finally {
    lock(false);
  }
}

function currentLocation() {
  return workspace.scope === 'personal' ? {scope: 'personal'} : {scope: 'project', root: workspace.root};
}

function confirmChange(item, undo) {
  if (working || !item.id) return;
  change = {item, undo};
  const gemini = item.agent === 'Gemini CLI' && item.kind === 'mcp';
  const verb = undo ? 'Undo change to' : gemini ? (item.enabled ? 'Exclude' : 'Remove exclusion for')
    : item.enabled ? 'Disable' : 'Enable';
  $('changeTitle').textContent = verb + ' “' + item.name + '”?';
  const where = workspace.scope === 'personal' ? 'Personal settings apply across projects.' : 'This change affects the selected project.';
  $('effect').textContent = undo ? 'Restore the previous file state if it is still safe to do so.'
    : where + ' ' + (gemini ? 'Updates only the exclusion list in this file.' : item.hint);
  $('changePath').textContent = workspace.root + '\n' + item.source + (item.target ? ' → ' + item.target : '');
  const warning = !undo && item.kind !== 'rules' && !item.enabled
    ? 'Enable only sources you trust. Your agent may execute code when it starts. ' : '';
  $('caution').textContent = warning + (undo ? 'Restart the affected agent after restoring.' :
    'You can undo the last change until the next edit or until you close AI Tweaker.');
  $('confirmChange').textContent = undo ? 'Undo change' : 'Apply change';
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
    const message = (undo ? 'Restored ' : 'Updated ') + item.name + '.';
    log(message + ' ' + item.source);
    await inspect(location, message);
  } catch (error) {
    lock(false);
    notice(error.message, true);
  }
};

document.querySelectorAll('nav button').forEach(button => {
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
    notice(error.message, true);
  } finally {
    lock(false);
  }
};
renderWorkspace();
