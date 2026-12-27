'use strict';

(() => {
  const panel = $('doctor');
  const levels = {high: 'High risk', warning: 'Warning', info: 'Review', incomplete: 'Incomplete'};
  // The backend returns fixed codes and relative locations, never executable names,
  // credentials, URLs, arguments or MCP configuration text.
  const checks = {
    unreadable: ['Unreadable settings', 'Check the file size, access rights and links.'],
    invalid: ['Invalid configuration', 'Check the file format, duplicate keys and MCP entries.'],
    limit: ['Too many entries', 'This file would exceed the limit of 256 entries per check.'],
    transport: ['Missing or ambiguous transport', 'Check the transport type and specify one command or URL. Another file may supply missing values.'],
    command: ['Invalid command arguments', 'Check the command and use a list of strings for args.'],
    address: ['Unrecognized server URL', 'Check the HTTP or HTTPS address, hostname and port. Templates are not resolved.'],
    credentials: ['Possible credentials in a URL', 'Use the client’s secure authentication settings. URLs can be logged.'],
    trusted: ['Gemini CLI trust enabled', 'Review the trust setting before allowing tools to run without confirmation.'],
    approval: ['Automatic approval of project MCP servers', 'Turn off enableAllProjectMcpServers and approve trusted servers individually.'],
    writable: ['Other users can edit this file', 'Review ownership and remove write access for other users.'],
    http: ['Unencrypted MCP connection', 'Use an HTTPS endpoint or disable the server until you can verify its transport.'],
    duplicate: ['Repeated destination', 'These entries share a URL or command and arguments. Check whether both are needed.'],
    conflict: ['Same name, different destinations', 'Check which destination each client should use. Settings may intentionally differ.']
  };
  let generation = 0;
  let scope, report, failure;

  function location({source, index}) {
    return index == null ? source : t('{file} · entry {index}', {file: source, index});
  }

  function finding(row) {
    const item = element('li', undefined, 'doctor-finding');
    const header = element('div', undefined, 'doctor-header');
    header.append(element('span', t(levels[row.level]), 'doctor-level ' + row.level));
    const [title, advice] = checks[row.code];
    header.append(element('strong', t(title)));
    item.append(header, element('p', t(advice)), element('code', location(row)));
    if (row.other) item.append(element('code', location(row.other)));
    return item;
  }

  function summary() {
    const card = element('section', undefined, 'doctor-summary');
    const score = element('div', undefined, 'doctor-score');
    score.append(element('span', t('Configuration score')));
    const value = element('strong', report.score ?? '—');
    if (report.score !== null) value.append(element('small', ' / 100'));
    score.append(value);
    const explanation = element('div');
    let message;
    if (report.counts.incomplete) {
      message = 'Incomplete check. Resolve the skipped or invalid settings before scoring.';
    } else if (!report.entries) {
      message = 'No MCP entries found. A score needs at least one entry.';
    } else if (report.counts.high || report.counts.warning) {
      message = 'Review the flagged settings before using these servers.';
    } else {
      message = 'No high-risk settings or warnings found in these checks.';
    }
    explanation.append(element('strong', t(message)));
    if (report.findings.length) {
      const counts = element('div', undefined, 'doctor-counts');
      for (const [level, count] of Object.entries(report.counts)) {
        if (count) counts.append(element('span', t(levels[level]) + ' · ' + count));
      }
      explanation.append(counts);
    }
    const details = element('details');
    details.append(element('summary', t('How the score works')),
      element('p', t('Start at 100. Subtract 25 per high risk and 10 per warning, down to zero. Comparisons are for review only.')));
    explanation.append(details);
    card.append(score, explanation);
    return card;
  }

  function render() {
    const top = element('div', undefined, 'doctor-toolbar');
    const context = element('strong', t(scope === 'project' ? 'Project' : 'Personal'));
    context.prepend(icon(scope));
    const refresh = element('button', t('Run again'));
    refresh.prepend(icon('refresh'));
    refresh.disabled = !report && !failure;
    refresh.onclick = load;
    top.append(context, refresh);
    panel.replaceChildren(top);
    const result = element('div');
    result.setAttribute('role', 'status');
    panel.append(result);
    if (!report) {
      result.append(element('p', failure ? failure() : t('Checking local files…'), failure ? 'security-error' : 'note'));
      return;
    }
    result.append(summary());
    const list = element('details', undefined, 'doctor-files');
    list.append(element('summary', t('Files checked') + ' · ' + report.files.length + ' / ' +
      t('MCP entries') + ' · ' + report.entries));
    for (const file of report.files) list.append(element('code', file));
    if (report.files.length) panel.append(list);
    const note = t('Includes disabled entries in this scope. No servers are started. Network access and system permissions are not tested.');
    panel.append(element('p', note, 'note'));
    if (report.findings.length) {
      const header = element('div', undefined, 'doctor-header');
      header.append(element('h2', t('Findings')));
      if (workspace?.scope === scope) {
        const review = element('button', t('Review MCP servers →'), 'link');
        review.onclick = () => go('mcp');
        header.append(review);
      }
      const findings = element('ol', undefined, 'list doctor-findings');
      for (const row of report.findings) findings.append(finding(row));
      panel.append(header, findings);
      if (report.omitted) panel.append(element('p', t('Additional findings not shown: {count}. All findings count toward the score.',
        {count: report.omitted}), 'note'));
    }
  }

  async function load() {
    const request = ++generation;
    scope = workspace?.scope === 'project' ? 'project' : 'personal';
    report = failure = null;
    render();
    try {
      const data = await requestJson('/api/doctor', checkLocation(scope));
      if (request === generation) report = data;
    } catch (error) {
      if (request === generation) failure = error.describe || (() => error.message);
    }
    if (request === generation) render();
  }

  document.addEventListener('languagechange', () => {
    if (!panel.hidden && scope) render();
  });
  window.loadDoctor = load;
})();
