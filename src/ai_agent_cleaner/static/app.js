const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const agents = new Set();
let rows = [];
let pending = [];
let busy = false;

// Keep exception messages, stack traces, DOM data and URLs out of local logs.
for (const [name, client] of [['error', 'error'], ['unhandledrejection', 'rejection']]) {
  window.addEventListener(name, event => {
    const payload = {client};
    for (const source of ['app', 'i18n', 'add', 'sync', 'profiles', 'doctor', 'usage', 'workspace', 'overview', 'permissions', 'security', 'metrics', 'feedback', 'recovery']) {
      if (event.filename === location.origin + '/' + source + '.js' && event.lineno > 0) {
        Object.assign(payload, {source, line: event.lineno});
        break;
      }
    }
    requestJson('/api/logs', payload).catch(() => {});
  });
}

function size(bytes) {
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  let unit = 0;
  while (bytes >= 1024 && unit < units.length - 1) {
    bytes /= 1024;
    unit++;
  }
  const digits = unit ? 1 : 0;
  return bytes.toLocaleString(document.documentElement.lang, {
    minimumFractionDigits: digits, maximumFractionDigits: digits
  }) + ' ' + t(units[unit]);
}

function total(items) {
  const prefix = items.some(item => !item.size_complete) ? '≥ ' : '';
  return prefix + size(items.reduce((sum, item) => sum + item.size, 0));
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function log(message) {
  if (!$('log').childElementCount) $('log').replaceChildren();
  const item = element('div');
  item.localize = () => { item.textContent = typeof message === 'function' ? message() : message; };
  item.localize();
  $('log').prepend(item);
}

async function requestJson(url, payload) {
  const headers = { 'X-CSRF-Token': token };
  const options = { headers };
  if (payload) {
    headers['Content-Type'] = 'application/json';
    options.method = 'POST';
    options.body = JSON.stringify(payload);
  }
  let response, data;
  try {
    response = await fetch(url, options);
    data = await response.json();
  } catch {
    const describe = () => t('Could not reach AI Tweaker. Reopen the app and try again.');
    throw Object.assign(new Error(describe()), {describe});
  }
  if (!response.ok) {
    const describe = () => {
      const moved = data.moved ? movedMessage(data) + ' ' : '';
      if (url === '/api/clean' && data.moved !== undefined) {
        return moved + t('Could not move an item to the Trash. Check the file and its permissions.');
      }
      const message = data.error || 'Request failed.';
      const split = url === '/api/clean' ? message.indexOf(': ') : -1;
      return moved + (split < 0 ? t(message) : t(message.slice(0, split)) + message.slice(split));
    };
    const error = new Error(describe());
    error.describe = describe;
    throw error;
  }
  if (data?.recoveryWarning) $('recoveryWarning').hidden = false;
  return data;
}

function movedMessage(result) {
  return t('Moved {count} to {destination}.', {count: result.moved, destination: result.trash || t('the system Trash')});
}

let cleanupStatus = null;
let scanned = false;
function setStatus(message) {
  cleanupStatus = message;
  $('status').textContent = typeof message === 'function' ? message() : t(message);
}

async function loadAgents() {
  try {
    const data = await requestJson('/api/agents');
    $('browse').hidden = !data.folderPicker;
    for (const agent of data.agents) {
      const button = element('button', agent.name);
      button.setAttribute('aria-pressed', 'false');
      button.onclick = () => {
        if (agents.has(agent.id)) agents.delete(agent.id);
        else agents.add(agent.id);
        button.classList.toggle('on', agents.has(agent.id));
        button.setAttribute('aria-pressed', String(agents.has(agent.id)));
        resetResults();
      };
      $('agents').append(button);
    }
    $('scan').disabled = false;
  } catch (error) {
    setStatus(error.describe || error.message);
  }
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll('.controls button, .controls input').forEach(node => {
    node.disabled = value;
  });
  document.querySelectorAll('.row input[data-id]').forEach(box => { box.disabled = value; });
  updateSelection();
}

function resetResults() {
  scanned = false;
  rows = [];
  $('count').textContent = $('size').textContent = $('eligible').textContent = '—';
  $('results').className = 'empty';
  $('results').textContent = t('Run a scan to review local data.');
  setStatus('Ready to scan.');
  updateSelection();
}

$('projects').onchange = () => {
  $('rootField').hidden = !$('projects').checked;
  resetResults();
};
$('root').oninput = resetResults;

async function scan() {
  resetResults();
  setBusy(true);
  $('scan').textContent = t('Scanning…');
  setStatus('Scanning…');
  const query = new URLSearchParams();
  if ($('projects').checked) {
    query.set('projects', '1');
    query.set('root', $('root').value.trim());
  }
  agents.forEach(id => query.append('agent', id));
  try {
    const result = await requestJson('/api/scan?' + query);
    rows = result.findings;
    scanned = true;
    render();
    const count = rows.length;
    const bytes = rows.reduce((sum, item) => sum + item.size, 0);
    const prefix = rows.some(item => !item.size_complete) ? '≥ ' : '';
    log(() => t('Scan complete. Items found: {count} · {size}', {count, size: prefix + size(bytes)}));
  } catch (error) {
    setStatus(error.describe || error.message);
    log(() => t('Scan failed.') + ' ' + (error.describe?.() || error.message));
  } finally {
    $('scan').textContent = t('Scan');
    setBusy(false);
  }
}

function rowFor(item) {
  const row = element('label', undefined, item.cleanable ? 'row' : 'row protected');
  const box = element('input');
  box.type = 'checkbox';
  if (item.cleanable) {
    box.dataset.id = item.id;
    box.onchange = updateSelection;
  } else {
    box.disabled = true;
  }
  const label = element('i', t(item.category));
  const path = element('code', item.path);
  path.title = item.path;
  if (!item.cleanable) {
    path.append(element('small', t(item.size_complete ? 'Protected' : 'Protected · incomplete size')));
  }
  row.append(box, label, path, element('span', total([item])));
  return row;
}

function selectWithin(parent, checked) {
  parent.querySelectorAll('.row input[data-id]').forEach(item => { item.checked = checked; });
  updateSelection();
}

function render() {
  const groups = new Map();
  for (const item of rows) {
    if (!groups.has(item.agent_id)) groups.set(item.agent_id, []);
    groups.get(item.agent_id).push(item);
  }
  $('count').textContent = rows.length;
  $('size').textContent = total(rows);
  $('eligible').textContent = total(rows.filter(item => item.cleanable));
  setStatus(rows.length
    ? 'Protected items are for review only. Each file counts toward one row.'
    : 'No matching data found.');
  $('results').className = rows.length ? '' : 'empty';
  $('results').replaceChildren();
  if (!rows.length) $('results').textContent = t('No results');
  for (const group of groups.values()) {
    const article = element('article');
    const heading = element('h3');
    const label = element('label', undefined, 'group-select');
    const box = element('input');
    box.type = 'checkbox';
    box.onchange = () => selectWithin(article, box.checked);
    const name = element('span', group[0].agent_id === 'shared' ? t(group[0].agent_name) : group[0].agent_name);
    const count = group.filter(item => item.cleanable).length;
    name.append(element('small', t('{count} eligible · {size}', {count, size: total(group)})));
    label.append(box, name);
    heading.append(label);
    article.append(heading);
    group.forEach(item => article.append(rowFor(item)));
    $('results').append(article);
  }
}

function syncCheckbox(box, inputs) {
  const checked = inputs.filter(input => input.checked).length;
  box.disabled = busy || !inputs.length;
  box.checked = checked > 0 && checked === inputs.length;
  box.indeterminate = checked > 0 && checked < inputs.length;
}

function selectedRows() {
  const ids = new Set([...document.querySelectorAll('.row input[data-id]:checked')].map(box => box.dataset.id));
  return rows.filter(item => item.cleanable && ids.has(item.id));
}

function updateSelection() {
  const selected = selectedRows();
  $('selected').textContent = selected.length
    ? t('{count} selected · {size}', {count: selected.length, size: total(selected)})
    : t('Nothing selected');
  $('clean').disabled = busy || !selected.length;
  syncCheckbox($('all'), [...document.querySelectorAll('.row input[data-id]')]);
  for (const group of document.querySelectorAll('#results article')) {
    syncCheckbox(group.querySelector('.group-select input'), [...group.querySelectorAll('.row input[data-id]')]);
  }
}

$('scan').onclick = scan;
$('all').onchange = () => selectWithin($('results'), $('all').checked);
$('clean').onclick = () => {
  pending = selectedRows();
  if (busy || !pending.length) return;
  $('confirmText').textContent = t('Move these items to the Trash? Total size {size}.', {size: total(pending)});
  $('confirmPaths').replaceChildren(...pending.map(item => element('li', item.path)));
  $('dialog').returnValue = 'cancel';
  $('dialog').showModal();
};

$('dialog').onclose = async () => {
  const items = pending;
  pending = [];
  if ($('dialog').returnValue !== 'ok' || !items.length || busy) return;
  setBusy(true);
  setStatus('Moving selected items…');
  try {
    const result = await requestJson('/api/clean', { ids: items.map(item => item.id) });
    log(() => movedMessage(result));
  } catch (error) {
    resetResults();
    setStatus(() => (error.describe?.() || error.message) + ' ' + t('Scan again before retrying.'));
    log(error.describe || error.message);
    setBusy(false);
    return;
  }
  await scan();
};

document.addEventListener('languagechange', () => {
  for (const item of $('log').children) item.localize?.();
  const status = cleanupStatus;
  if (scanned) {
    const selected = new Set(selectedRows().map(item => item.id));
    render();
    for (const box of $('results').querySelectorAll('input[data-id]')) {
      box.checked = selected.has(box.dataset.id);
      box.disabled = busy;
    }
  } else if (status) {
    $('results').textContent = t('Run a scan to review local data.');
  }
  if (status) setStatus(status);
  $('scan').textContent = t(busy && !scanned ? 'Scanning…' : 'Scan');
  updateSelection();
});

loadAgents();
