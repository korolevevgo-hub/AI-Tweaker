'use strict';

(() => {
  const page = $('usage');
  const fields = {input: 'Uncached input', cached: 'Cache reads', write: 'Cache writes', output: 'Output tokens'};
  const groups = {agents: 'Agents', models: 'Models', projects: 'Projects'};
  let days = 7;
  let group = 'agents';
  let report;
  let loading = false;
  let failure;

  const locale = () => document.documentElement.lang;
  const number = value => value.toLocaleString(locale());
  const displayName = name => ['Unknown', 'Other'].includes(name) ? t(name) : name;

  function button(label, handler, className = '') {
    const node = element('button', t(label), className);
    node.type = 'button';
    node.onclick = handler;
    return node;
  }

  function cost(row) {
    if (!row.total || row.unpriced >= row.total) return '—';
    const options = {style: 'currency', currency: 'USD', maximumFractionDigits: row.cost < 1 ? 4 : 2};
    const amount = new Intl.NumberFormat(locale(), options);
    const value = row.cost > 0 && row.cost < 0.0001 ? '< ' + amount.format(0.0001) : amount.format(row.cost);
    return value + (row.unpriced ? ' *' : '');
  }

  function lastActive(value) {
    return value ? new Date(value).toLocaleString(locale(), {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
    }) : '—';
  }

  function segment(label, choices, current, action) {
    const block = element('div', undefined, 'segmented');
    block.setAttribute('role', 'group');
    block.setAttribute('aria-label', t(label));
    for (const [id, text] of Object.entries(choices)) {
      const tab = button(text, () => {
        if (id !== String(current)) action(id);
      });
      tab.setAttribute('aria-pressed', String(id === String(current)));
      block.append(tab);
    }
    return block;
  }

  function tokenDetails(row) {
    const details = element('dl', undefined, 'usage-details');
    for (const [key, text] of Object.entries(fields)) {
      const cell = element('div');
      cell.append(element('dt', t(text), 'usage-' + key), element('dd', number(row[key])));
      details.append(cell);
    }
    return details;
  }

  function dailyChart(daily) {
    const chart = element('div', undefined, 'usage-chart');
    const caption = element('div', '', 'usage-caption');
    caption.setAttribute('role', 'status');
    const max = Math.max(1, ...daily.map(day => day.total));
    const axis = element('div', undefined, 'usage-axis');
    axis.append(element('span', number(max)), element('span', '0'));
    const bars = element('div', undefined, 'usage-bars');
    const labels = element('div', undefined, 'usage-labels');
    const sparse = daily.length > 7;
    const compactDate = new Intl.DateTimeFormat(locale(), sparse
      ? {day: 'numeric', month: 'numeric'} : {weekday: 'short'});
    daily.forEach((day, i) => {
      // The service labels local calendar days. Parsing YYYY-MM-DD as UTC
      // would shift the bars one day west of the Greenwich meridian.
      const date = new Date(day.name + 'T12:00:00');
      const detail = date.toLocaleDateString(locale(), {day: 'numeric', month: 'short'}) + ' · ' +
        t('{count} tokens', {count: number(day.total)}) + ' · ' + cost(day);
      const bar = button('', () => { caption.textContent = detail; }, 'usage-bar');
      bar.setAttribute('aria-label', detail);
      bar.onfocus = bar.onmouseenter = () => { caption.textContent = detail; };
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('aria-hidden', 'true');
      svg.setAttribute('viewBox', '0 0 100 100');
      svg.setAttribute('preserveAspectRatio', 'none');
      let top = 100;
      for (const key of Object.keys(fields)) {
        const height = 100 * day[key] / max;
        top -= height;
        const rect = document.createElementNS(svg.namespaceURI, 'rect');
        rect.setAttribute('y', String(top));
        rect.setAttribute('width', '100');
        rect.setAttribute('height', String(height));
        rect.setAttribute('class', 'usage-' + key);
        svg.append(rect);
      }
      bar.append(svg);
      bars.append(bar);
      if (!sparse || (i % 7 === 0 && i < daily.length - 4) || i === daily.length - 1) {
        labels.append(element('span', compactDate.format(date)));
      }
      if (i === daily.length - 1) caption.textContent = detail;
    });
    if (sparse) chart.classList.add('usage-month');
    chart.append(axis, bars, labels, caption);
    return chart;
  }

  function summary(data) {
    const totals = data.totals;
    const card = element('section', undefined, 'panel usage-summary');
    const header = element('div', undefined, 'usage-totals');
    for (const [label, value] of [['Total tokens', number(totals.total)], ['Estimated cost', cost(totals)]]) {
      const stat = element('div');
      stat.append(element('span', t(label)), element('strong', value));
      header.append(stat);
    }
    card.append(header);
    if (days > 1) card.append(dailyChart(data.daily));
    card.append(tokenDetails(totals));
    if (totals.reasoning) card.append(element('p',
      t('Output includes {count} reasoning tokens.', {count: number(totals.reasoning)}), 'note'));
    return card;
  }

  function breakdown(data) {
    const section = element('section', undefined, 'usage-breakdown');
    const controls = segment('Group usage by', groups, group, id => {
      group = id;
      const next = breakdown(data);
      section.replaceWith(next);
      next.querySelector('[aria-pressed=true]').focus({preventScroll: true});
    });
    const table = element('table');
    const head = table.createTHead().insertRow();
    for (const name of [groups[group], 'Total tokens', 'Estimated cost', 'Last activity']) {
      const header = element('th', t(name));
      header.scope = 'col';
      head.append(header);
    }
    const body = table.createTBody();
    for (const item of data[group]) {
      const row = body.insertRow();
      const label = element('th');
      label.scope = 'row';
      const name = element('button', undefined, 'usage-name');
      name.type = 'button';
      name.setAttribute('aria-expanded', 'false');
      name.append(icon('arrow'));
      if (group === 'agents' && ['Codex', 'Claude Code'].includes(item.name)) {
        const mark = icon('mcp');
        mark.firstElementChild.setAttribute('href', item.name === 'Codex' ? '#agent-codex' : '#agent-claude');
        name.append(mark);
      }
      name.append(element('bdi', displayName(item.name)));
      label.append(name);
      if (group === 'models') label.append(element('small', item.agent));
      row.append(label);
      for (const [title, value] of [['Total tokens', number(item.total)],
        ['Estimated cost', cost(item)], ['Last activity', lastActive(item.last)]]) {
        const cell = row.insertCell();
        cell.append(element('span', t(title)), element('bdi', value));
      }
      const expansion = body.insertRow();
      expansion.hidden = true;
      expansion.className = 'usage-expansion';
      name.onclick = () => {
        expansion.hidden = !expansion.hidden;
        name.setAttribute('aria-expanded', String(!expansion.hidden));
        if (expansion.childElementCount) return;
        const cell = expansion.insertCell();
        cell.colSpan = 4;
        cell.append(tokenDetails(item));
        if (item.unpriced) cell.append(element('p',
          t('No rate for {count} tokens. Estimates only include priced tokens.', {count: number(item.unpriced)}), 'note'));
        if (group === 'models') {
          const index = data.rates.findIndex(rate => rate.agent === item.agent && rate.model === item.name);
          if (index >= 0) cell.append(button('Model rates', () => rateDialog(data.rates, index), 'link'));
        }
      };
    }
    section.append(controls, table);
    return section;
  }

  function rateDialog(rates, initial = 0) {
    const dialog = element('dialog', undefined, 'usage-rates');
    dialog.setAttribute('aria-labelledby', 'usageRateTitle');
    const title = element('h2', t('Model rates'));
    title.id = 'usageRateTitle';
    const form = element('form');
    const picker = element('select');
    const label = element('label', t('Model'));
    for (const [i, row] of rates.entries()) {
      picker.append(new Option(row.agent + ' · ' + row.model, String(i)));
    }
    picker.selectedIndex = initial;
    label.append(picker);
    const grid = element('div', undefined, 'usage-fields');
    const source = element('p', '', 'note');
    const sources = {standard: 'Standard API rates', custom: 'Custom rates', unknown: 'No standard rates available'};
    const inputs = {};
    for (const [key, name] of Object.entries(fields)) {
      const field = element('label', t(name));
      const input = element('input');
      input.name = key;
      input.type = 'text';
      input.inputMode = 'decimal';
      input.maxLength = 14;
      input.autocomplete = 'off';
      input.placeholder = '—';
      field.append(input);
      grid.append(field);
      inputs[key] = input;
    }

    const status = element('p', '', 'usage-error');
    status.setAttribute('role', 'alert');
    const cancel = button('Cancel', () => dialog.close());
    const save = button('Save rates', null, 'primary');
    save.type = 'submit';
    const actions = element('div', undefined, 'usage-actions');
    actions.append(cancel, save);
    const decimals = new Intl.NumberFormat(locale(), {useGrouping: false, maximumFractionDigits: 6});
    picker.onchange = () => {
      status.textContent = '';
      const rate = rates[picker.selectedIndex];
      source.textContent = t(sources[rate.source] || sources.unknown);
      for (const [key, input] of Object.entries(inputs)) {
        input.value = rate[key] == null ? '' : decimals.format(rate[key]);
      }
    };
    picker.onchange();
    const settings = element('fieldset');
    settings.append(label, source, grid, actions);
    form.append(settings, status);
    dialog.append(title, element('p', t('USD per million tokens. Leave a rate blank to exclude that category. Zero means free.'), 'note'),
      element('p', t('Changes apply locally to all dates. Clear every field to restore standard rates where available.'), 'note'), form);

    dialog.onclose = () => dialog.remove();
    dialog.oncancel = event => { if (settings.disabled) event.preventDefault(); };
    form.onsubmit = async event => {
      event.preventDefault();
      if (settings.disabled) return;
      const {agent, model} = rates[picker.selectedIndex];
      const payload = {agent, model};
      for (const [key, input] of Object.entries(inputs)) {
        const raw = input.value.trim().replace(',', '.');
        if (raw && (!/^(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(raw) || Number(raw) > 1000000)) {
          status.textContent = t('Enter a rate from 0 to 1,000,000 with up to six decimal places.');
          input.focus();
          return;
        }
        payload[key] = raw ? Number(raw) : null;
      }
      settings.disabled = true;
      status.textContent = '';
      try {
        await requestJson('/api/usage/rates', payload);
        dialog.close();
        load();
      } catch (error) {
        settings.disabled = false;
        const known = ['Too many rates.', 'Choose a model from the current report.', 'Could not read local rates.'];
        const text = error.describe?.() || error.message;
        status.textContent = known.some(key => t(key) === text) ? text : t('Could not save your rates. Check local storage and try again.');
        status.scrollIntoView({block: 'nearest'});
      }
    };
    document.body.append(dialog);
    dialog.showModal();
  }

  function render() {
    page.setAttribute('aria-busy', String(loading));
    const toolbar = element('div', undefined, 'usage-toolbar');
    const periods = segment('Time range', {1: 'Today', 7: '7 days', 30: '30 days'}, days, id => {
      days = Number(id);
      load();
    });
    const refresh = button('', load);
    refresh.append(icon('refresh'));
    refresh.setAttribute('aria-label', t('Refresh usage'));
    refresh.title = t('Refresh usage');
    toolbar.append(periods);
    const rates = report?.rates || [];
    if (rates.length) {
      const edit = button('Model rates', () => rateDialog(rates));
      edit.setAttribute('aria-haspopup', 'dialog');
      toolbar.append(edit);
    }
    toolbar.append(refresh);
    for (const button of toolbar.querySelectorAll('button')) button.disabled = loading;
    page.replaceChildren(toolbar);
    if (loading || failure) {
      const text = loading ? t('Reading local usage…') : failure();
      const message = element('p', text, 'no-items');
      message.setAttribute('role', failure ? 'alert' : 'status');
      if (failure) message.append(button('Retry', load));
      page.append(message);
      return;
    }
    if (report.incomplete) {
      const note = element('p', t('Some records were skipped. Totals may be incomplete.'), 'usage-warning');
      note.setAttribute('role', 'status');
      page.append(note);
    }
    if (!report.totals.total) {
      const empty = element('div', undefined, 'no-items');
      empty.append(element('h2', t('No token data for this period')),
        element('p', t('Choose a longer period or refresh after a Codex or Claude Code session.')));
      page.append(empty);
    } else {
      page.append(summary(report));
      if (report.totals.unpriced) {
        const warning = element('p', t('No rate for {count} tokens. Estimates only include priced tokens.',
          {count: number(report.totals.unpriced)}), 'usage-warning');
        if (report.totals.unpriced < report.totals.total) warning.prepend('* ');
        if (rates.length) warning.append(button('Set rates', () => rateDialog(rates), 'link'));
        page.append(warning);
      }
      page.append(breakdown(report));
    }
    page.append(element('p', t('Only local Codex and Claude Code records are counted. Usage stays on this device.'), 'note'),
      element('p', t('USD estimates assume short contexts and the default cache duration. Actual charges and subscriptions may differ.'), 'note'));
  }

  async function load() {
    if (loading) return;
    loading = true;
    failure = null;
    render();
    try {
      report = await requestJson('/api/usage', {days});
    } catch (error) {
      report = null;
      failure = () => (error.describe?.() || error.message) === t('Could not read local rates.')
        ? t('Could not read local rates.') : t('Could not load usage. Try again.');
    } finally {
      loading = false;
      render();
    }
  }

  window.loadUsage = load;
  document.addEventListener('languagechange', () => {
    if (!page.hidden && (report || loading || failure)) render();
  });
})();
