'use strict';

// The overview is a snapshot of one scope. Never infer that configured agents
// or servers are running and never offer a personal edit for a project finding.
function renderOverview(snapshot) {
  const overview = $('overview');
  overview.replaceChildren();
  if (!snapshot) return;
  const summary = element('div', undefined, 'workspace-summary');
  const detected = snapshot.agents;
  const personal = snapshot.scope === 'personal';
  for (const [kind, label, count] of [
    personal ? ['agents', 'Agents', detected.length] : ['rules', 'Project rules', countKind('rules')],
    ['mcp', 'MCP servers', countKind('mcp')],
    ['extensions', 'Extensions', countKind('extensions')]
  ]) {
    const stat = element(kind === 'agents' ? 'div' : 'button', undefined, 'summary-count ' + kind);
    stat.append(element('strong', count, 'number'), element('span', t(label)));
    if (kind !== 'agents') stat.onclick = () => go(kind);
    summary.append(stat);
  }
  const recommendations = element('section', undefined, 'recommendations');
  recommendations.append(element('h2', t('Recommendations')));
  overview.append(summary, recommendations);

  function row(symbol, title, detail, action, callback) {
    const entry = element('div', undefined, 'recommendation ' + symbol);
    const mark = element('span', undefined, 'mark');
    mark.append(icon(symbol));
    const copy = element('div');
    copy.append(element('strong', t(title)), element('p', t(detail)));
    entry.append(mark, copy);
    if (action) {
      const button = element('button', t(action), symbol === 'risk' ? 'primary' : '');
      button.onclick = callback;
      entry.append(button);
    }
    recommendations.append(entry);
  }

  const audit = snapshot.audit;
  const review = () => go('audit');
  if (!audit) {
    row('risk', 'Security check incomplete', 'Open the audit to try again.', 'Open audit', review);
  } else if (audit.findings.length) {
    const [first, ...others] = audit.findings;
    if (first.id === 'codex_full_access' && first.tab === 'codex' && personal) {
      row('risk', 'Codex requests full access', 'Commands could change files outside your project.',
        'Review access', window.reviewCodexAccess);
    } else {
      row(first.severity === 'info' ? 'audit' : 'risk', window.translateFindingText(first.title),
        window.translateFindingText(first.description), 'Open audit', review);
    }
    if (others.length) {
      const more = element('button', t('View all audit findings ({count}) →', {count: audit.findings.length}), 'link more-findings');
      more.onclick = review;
      recommendations.append(more);
    }
  } else if (snapshot.warnings.length) {
    row('risk', 'Some settings could not be read', 'Check the skipped files above, then refresh.', 'Retry', () => inspect(currentLocation()));
  } else if (!detected.length && !snapshot.items.length) {
    row('project', 'No supported settings found', personal
      ? 'Choose a project to check its local configuration.'
      : 'Choose a different folder to check its local configuration.',
    personal ? 'Open project' : 'Change folder', openProject);
  } else if (audit.checked) {
    row('audit', 'No issues in the files checked', 'See which security settings were reviewed.', 'Open audit', review);
  } else {
    row('audit', 'No matching security settings', 'This check covers Codex, Claude Code, Antigravity and shared MCP settings.', 'Open audit', review);
  }
  if (personal) {
    // This bounded read is independent of the full Cleanup scan and its selection.
    snapshot.cachePreview ??= requestJson('/api/cache-preview', {}).catch(() => ({bytes: null}));
    snapshot.cachePreview.then(({bytes}) => {
      if (snapshot !== workspace || !recommendations.isConnected || bytes === 0) return;
      const title = bytes == null ? 'Check local caches' : t('{size} of cached files', {size: size(bytes)});
      const detail = bytes == null ? 'A full scan is needed to estimate cache size.' : 'Review what can be moved to the Trash.';
      row('drive', title, detail, 'Review files', () => {
        go('cleanup');
        if (!busy && !rows.length && !agents.size && !$('projects').checked) scan();
      });
    });
  }
  // Use only the inventory already on screen. Opening Overview must not
  // scan session logs, open a sync folder or change any switches.
  const shortcuts = element('div', undefined, 'overview-shortcuts');
  function shortcut(destination) {
    const link = element('button', undefined, 'link');
    link.append(icon(destination), element('span', t(sections[destination][0])));
    link.onclick = () => go(destination);
    shortcuts.append(link);
  }
  if (countKind('mcp') || snapshot.warnings.length) shortcut('doctor');
  if (snapshot.items.some(item => item.id)) shortcut('profiles');
  if (personal && detected.some(agent => ['Codex', 'Claude Code'].includes(agent))) shortcut('usage');
  if (snapshot.items.some(item => item.id) || snapshot.undo) shortcut('recovery');
  if (shortcuts.childElementCount) overview.append(shortcuts);
  if (!detected.length) {
    if (!snapshot.items.length && !snapshot.warnings.length) {
      const start = element('div', undefined, 'first-steps');
      const intro = element('div');
      intro.append(element('h2', t('Start with one change')),
        element('p', t('Preview the file before saving. To keep a history after closing the app, turn on Recovery first.')));
      const actions = element('div');
      const add = element('button', t('Add MCP server'));
      add.prepend(icon('plus'));
      add.onclick = () => window.openAddition('mcp');
      const history = element('button', t('Recovery'), 'link');
      history.onclick = () => go('recovery');
      actions.append(add, history);
      start.append(intro, actions);
      overview.append(start);
    }
    return;
  }
  const section = element('section', undefined, 'detected');
  section.append(element('h2', t('Detected agents')));
  const list = element('ul');
  const logos = { 'Codex': 'codex', 'Claude Code': 'claude', 'Gemini CLI': 'gemini', 'Cursor': 'cursor',
    'Google Antigravity': 'antigravity' };
  for (const agent of detected) {
    const item = element('li');
    const glyph = icon('mcp');
    if (Object.hasOwn(logos, agent)) glyph.firstElementChild.setAttribute('href', '#agent-' + logos[agent]);
    item.append(glyph, element('strong', agent), agentAddButton(agent));
    list.append(item);
  }
  section.append(list);
  overview.append(section);
}
