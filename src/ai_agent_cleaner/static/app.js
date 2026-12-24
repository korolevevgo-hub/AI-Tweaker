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
    for (const source of ['app', 'workspace', 'permissions', 'security', 'metrics']) {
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
  return bytes.toFixed(unit ? 1 : 0) + ' ' + units[unit];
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
  $('log').prepend(element('div', message));
}

async function requestJson(url, payload) {
  const headers = { 'X-CSRF-Token': token };
  const options = { headers };
  if (payload) {
    headers['Content-Type'] = 'application/json';
    options.method = 'POST';
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    const moved = data.moved ? 'Moved ' + data.moved + ' to ' + (data.trash || 'the Trash') + '. ' : '';
    throw new Error(moved + (data.error || 'Request failed.'));
  }
  return data;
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
    $('status').textContent = error.message;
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
  rows = [];
  $('count').textContent = $('size').textContent = $('eligible').textContent = '—';
  $('results').className = 'empty';
  $('results').textContent = 'Run a scan to review local data.';
  $('status').textContent = 'Ready to scan.';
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
  $('scan').textContent = 'Scanning…';
  $('status').textContent = 'Scanning…';
  const query = new URLSearchParams();
  if ($('projects').checked) {
    query.set('projects', '1');
    query.set('root', $('root').value.trim());
  }
  agents.forEach(id => query.append('agent', id));
  try {
    const result = await requestJson('/api/scan?' + query);
    rows = result.findings;
    render();
    log('Scan complete. ' + rows.length + ' items, ' + total(rows) + '.');
  } catch (error) {
    $('status').textContent = error.message;
    log('Scan failed. ' + error.message);
  } finally {
    $('scan').textContent = 'Scan';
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
  const label = element('i', item.category);
  const path = element('code', item.path);
  path.title = item.path;
  if (!item.cleanable) {
    path.append(element('small', item.size_complete ? 'Protected' : 'Protected · incomplete size'));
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
  $('status').textContent = rows.length
    ? 'Protected items are for review only. Each file counts toward one row.'
    : 'No matching data found.';
  $('results').className = rows.length ? '' : 'empty';
  $('results').replaceChildren();
  if (!rows.length) $('results').textContent = 'No results';
  for (const group of groups.values()) {
    const article = element('article');
    const heading = element('h3');
    const label = element('label', undefined, 'group-select');
    const box = element('input');
    box.type = 'checkbox';
    box.onchange = () => selectWithin(article, box.checked);
    const name = element('span', group[0].agent_name);
    const count = group.filter(item => item.cleanable).length;
    name.append(element('small', count + ' eligible · ' + total(group)));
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
    ? selected.length + ' selected · ' + total(selected)
    : 'Nothing selected';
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
  $('confirmText').textContent = 'Move these items to the Trash? Total size ' + total(pending) + '.';
  $('confirmPaths').replaceChildren(...pending.map(item => element('li', item.path)));
  $('dialog').returnValue = 'cancel';
  $('dialog').showModal();
};

$('dialog').onclose = async () => {
  const items = pending;
  pending = [];
  if ($('dialog').returnValue !== 'ok' || !items.length || busy) return;
  setBusy(true);
  $('status').textContent = 'Moving selected items…';
  try {
    const result = await requestJson('/api/clean', { ids: items.map(item => item.id) });
    log('Moved ' + result.moved + ' to ' + (result.trash || 'the system Trash') + '.');
  } catch (error) {
    resetResults();
    $('status').textContent = error.message + ' Scan again before retrying.';
    log(error.message);
    setBusy(false);
    return;
  }
  await scan();
};

loadAgents();
