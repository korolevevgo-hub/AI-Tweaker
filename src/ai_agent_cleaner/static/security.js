'use strict';

(() => {
  const personal = $('auditPersonal');
  const project = $('auditProject');
  const run = $('runAudit');
  const report = $('auditReport');
  let generation = 0;
  let scope = 'personal';
  let auditData, auditError;

  // security_audit.py composes its messages from a fixed set of file labels,
  // tool names and optional project contexts. Never run this on user file data.
  const sources = ['Codex settings', 'Claude Code settings', 'Local Claude Code overrides', 'Shared MCP settings',
    'Antigravity CLI settings', 'Antigravity MCP settings'];
  function translateFindingText(text) {
    const [main, context] = text.split(' · ');
    const source = sources.find(label => main.startsWith(label + ' '));
    const tool = main.match(/\b(Bash|PowerShell)\b/)?.[0];
    let translated;
    if (source) {
      translated = t('{source}' + main.slice(source.length), {source: t(source)});
    } else if (tool) {
      translated = t(main.replace(tool, '{tool}'), {tool});
    } else {
      translated = t(main);
    }
    return context ? translated + ' · ' + t(context) : translated;
  }
  window.translateFindingText = translateFindingText;

  function action(label, callback) {
    const button = element('button', t(label), 'link');
    button.onclick = callback;
    return button;
  }

  function showFinding(item) {
    const card = element('div', undefined, 'audit-finding');
    const heading = element('div', undefined, 'audit-heading');
    const levels = {high: 'High risk', warning: 'Warning', info: 'Review'};
    heading.append(element('span', t(levels[item.severity]), 'risk ' + item.severity),
      element('span', item.agent, 'audit-agent'));
    card.append(heading, element('h3', translateFindingText(item.title)),
      element('p', translateFindingText(item.description)), element('p', translateFindingText(item.advice), 'advice'));
    if (['codex', 'claude', 'antigravity'].includes(item.tab)) {
      card.append(action('Review permissions →', () => window.reviewRestrictions(item.tab)));
    } else if (item.tab === 'mcp') {
      card.append(action('Review MCP servers →', async () => {
        go('mcp');
        if (scope === 'personal' && workspace?.scope !== 'personal') await inspect({scope});
      }));
    }
    return card;
  }

  function render({checked, missing, findings}) {
    const stats = element('div', undefined, 'stats');
    for (const [label, count, level] of [
      ['Files checked', checked, 'files'],
      ['High risk', findings.filter(item => item.severity === 'high').length, 'high'],
      ['Warnings', findings.filter(item => item.severity === 'warning').length, 'warning']
    ]) {
      const cell = element('div', t(label));
      cell.append(element('strong', String(count), count ? level : ''));
      stats.append(cell);
    }
    report.replaceChildren(stats);
    if (findings.length) {
      const list = element('div', undefined, 'list');
      list.append(...findings.map(showFinding));
      report.append(list);
    } else {
      const text = checked ? 'No flagged settings in the files checked.' : 'No supported settings files found here.';
      report.append(element('div', t(text), 'no-items'));
    }
    if (missing) {
      const note = missing === 1 ? t('One optional file was absent.') : t('{count} optional files were absent.', {count: missing});
      report.append(element('p', note, 'note'));
    }
  }

  function needsProject() {
    return scope === 'project' && workspace?.scope !== 'project';
  }

  function renderAudit() {
    $('auditContext').textContent = scope === 'project'
      ? (needsProject() ? t('Select a project to check its configuration.') : workspace.root)
      : t('Personal settings apply across projects.');
    if (needsProject()) {
      report.replaceChildren(action('Choose project in Overview →', openProject));
    } else if (auditError) {
      report.replaceChildren(element('p', auditError(), 'security-error'));
    } else if (auditData) {
      render(auditData);
    } else {
      report.textContent = t('Checking local files…');
    }
  }

  async function review(next) {
    const current = ++generation;
    scope = next;
    const isProject = scope === 'project';
    project.setAttribute('aria-pressed', String(isProject));
    personal.setAttribute('aria-pressed', String(!isProject));
    run.disabled = true;
    auditData = auditError = null;
    renderAudit();
    if (needsProject()) return;
    try {
      const data = await requestJson('/api/audit', checkLocation(scope));
      if (current !== generation) return;
      auditData = data;
      renderAudit();
      log(() => t('Security audit · {scope} · Files checked {checked} · Findings {findings}', {
        scope: t(isProject ? 'Project' : 'Personal'), checked: data.checked, findings: data.findings.length
      }));
    } catch (error) {
      if (current !== generation) return;
      auditError = error.describe || (() => error.message);
      renderAudit();
    } finally {
      if (current === generation) run.disabled = false;
    }
  }

  personal.onclick = () => review('personal');
  project.onclick = () => review('project');
  run.onclick = () => review(scope);
  window.loadAudit = () => review(workspace?.scope === 'project' ? 'project' : 'personal');

  const open = $('openLogs');
  const error = $('logError');
  const path = $('logDirectory');
  const location = $('logLocation');
  let storage, logError;

  function renderLogs() {
    path.hidden = !storage?.available;
    path.textContent = storage?.directory || '';
    if (storage) {
      location.textContent = storage.available
        ? t(storage.location === 'adjacent' ? 'Saved beside the application' : 'Saved in your home folder')
        : t('Logging unavailable. Check storage space and folder permissions, then restart.');
    } else {
      location.textContent = t(logError ? 'Could not check local storage.' : 'Checking storage…');
    }
    location.classList.toggle('security-error', storage ? !storage.available : Boolean(logError));
    error.hidden = !logError;
    error.textContent = logError ? logError() : '';
  }

  async function showLogs(reveal) {
    open.disabled = true;
    logError = null;
    if (!reveal) storage = null;
    renderLogs();
    try {
      storage = await requestJson('/api/logs', {});
      if (storage.available && reveal) await requestJson('/api/logs', {open: true});
    } catch (exception) {
      logError = exception.describe || (() => exception.message);
    } finally {
      renderLogs();
      open.disabled = path.hidden;
    }
  }

  open.onclick = () => showLogs(true);
  window.loadLogStatus = () => showLogs(false);
  document.addEventListener('languagechange', () => {
    if (!$('audit').hidden) renderAudit();
    if (!$('activity').hidden) renderLogs();
  });
})();
