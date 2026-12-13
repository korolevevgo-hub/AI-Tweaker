const S = { rows: [], selected: new Set(), agents: new Set() };
const $ = (id) => document.getElementById(id);
const token = document.querySelector('meta[name="token"]').content;
const size = (n) => { const u = ['Б', 'КБ', 'МБ', 'ГБ']; let i = 0; while (n >= 1024 && i < 3) { n /= 1024; i += 1; } return `${n.toFixed(i ? 1 : 0)} ${u[i]}`; };

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

async function loadAgents() {
  try {
    const data = await requestJson('/api/agents');
    $('agents').innerHTML = data.agents.map((a) => `<button data-id="${a.id}">${a.name}</button>`).join('');
    document.querySelectorAll('#agents button').forEach((button) => {
      button.onclick = () => {
        button.classList.toggle('on');
        if (S.agents.has(button.dataset.id)) S.agents.delete(button.dataset.id);
        else S.agents.add(button.dataset.id);
      };
    });
  } catch (error) { $('status').textContent = `Ошибка загрузки: ${error.message}`; }
}

$('scan').onclick = async () => {
  $('scan').disabled = true; $('scan').textContent = 'Сканирую…'; $('status').textContent = 'Сканирование…';
  try {
    const q = new URLSearchParams({ projects: $('projects').checked ? '1' : '0' });
    S.agents.forEach((id) => q.append('agent', id));
    const data = await requestJson(`/api/scan?${q}`);
    S.rows = data.findings; S.selected.clear(); render();
    $('log').textContent = `Сканирование: ${S.rows.length} объектов, ${size(data.bytes)}`;
  } catch (error) { $('status').textContent = `Ошибка сканирования: ${error.message}`; $('log').textContent = `Ошибка: ${error.message}`; }
  finally { $('scan').disabled = false; $('scan').textContent = 'Сканировать'; }
};

function render() {
  const groups = {};
  S.rows.forEach((x) => { if (!groups[x.agent_id]) groups[x.agent_id] = []; groups[x.agent_id].push(x); });
  $('count').textContent = S.rows.length; $('size').textContent = size(S.rows.reduce((a, x) => a + x.size, 0)); $('agentCount').textContent = Object.keys(groups).length;
  $('status').textContent = S.rows.length ? 'Выберите объекты для очистки.' : 'Следов не найдено.';
  $('results').className = S.rows.length ? '' : 'empty';
  $('results').innerHTML = S.rows.length ? Object.values(groups).map((g) => `<article><h3><label class="group-select"><input type="checkbox" data-group="${g[0].agent_id}"><span>${g[0].agent_name}<small>${g.length} объектов · выбрать всю группу</small></span></label></h3>${g.map((x) => `<label class="row"><input type="checkbox" data-id="${x.id}" data-agent="${x.agent_id}"><i>${x.category}</i><code>${x.path}</code><span>${size(x.size)}</span></label>`).join('')}</article>`).join('') : '✓ Всё чисто';
  document.querySelectorAll('.row input').forEach((box) => { box.onchange = updateSelection; });
  document.querySelectorAll('.group-select input').forEach((box) => {
    box.onchange = () => {
      document.querySelectorAll(`.row input[data-agent="${box.dataset.group}"]`).forEach((item) => { item.checked = box.checked; });
      updateSelection();
    };
  });
  updateSelection();
}

function updateSelection() {
  S.selected = new Set([...document.querySelectorAll('.row input:checked')].map((x) => x.dataset.id));
  $('selected').textContent = S.selected.size ? `${S.selected.size} объектов выбрано` : 'Ничего не выбрано';
  $('clean').disabled = !S.selected.size; $('all').checked = Boolean(S.selected.size && S.selected.size === S.rows.length);
  document.querySelectorAll('.group-select input').forEach((groupBox) => {
    const items = [...document.querySelectorAll(`.row input[data-agent="${groupBox.dataset.group}"]`)];
    const checked = items.filter((item) => item.checked).length;
    groupBox.checked = items.length > 0 && checked === items.length;
    groupBox.indeterminate = checked > 0 && checked < items.length;
  });
}

$('all').onchange = (event) => { document.querySelectorAll('.row input').forEach((x) => { x.checked = event.target.checked; }); updateSelection(); };
$('clean').onclick = () => { $('confirmText').textContent = `${S.selected.size} объектов будут перемещены в Корзину.`; $('dialog').showModal(); };
$('dialog').onclose = async () => {
  if ($('dialog').returnValue !== 'ok') return;
  try {
    const data = await requestJson('/api/clean', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token }, body: JSON.stringify({ ids: [...S.selected] }) });
    $('log').textContent = `Перемещено ${data.moved} объектов в ${data.trash}`; S.rows = S.rows.filter((x) => !S.selected.has(x.id)); S.selected.clear(); render();
  } catch (error) { $('log').textContent = `Ошибка: ${error.message}`; }
};

loadAgents();
