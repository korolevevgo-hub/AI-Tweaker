'use strict';

(() => {
  const personal = $('auditPersonal');
  const project = $('auditProject');
  const run = $('runAudit');
  const report = $('auditReport');
  let generation = 0;
  let scope = 'personal';

  function action(label, callback) {
    const button = element('button', label, 'link');
    button.onclick = callback;
    return button;
  }

  function showFinding(item) {
    const card = element('div', undefined, 'audit-finding');
    const heading = element('div', undefined, 'audit-heading');
    const levels = {high: 'High risk', warning: 'Warning', info: 'Review'};
    heading.append(element('span', levels[item.severity], 'risk ' + item.severity),
      element('span', item.agent, 'audit-agent'));
    card.append(heading, element('h3', item.title), element('p', item.description),
      element('p', item.advice, 'advice'));
    if (item.tab === 'codex' || item.tab === 'claude') {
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
      const cell = element('div', label);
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
      report.append(element('div', text, 'no-items'));
    }
    if (missing) {
      const note = missing === 1 ? 'One optional file was absent.' : missing + ' optional files were absent.';
      report.append(element('p', note, 'note'));
    }
  }

  async function review(next) {
    const current = ++generation;
    scope = next;
    const isProject = scope === 'project';
    const needsProject = isProject && workspace?.scope !== 'project';
    project.setAttribute('aria-pressed', String(isProject));
    personal.setAttribute('aria-pressed', String(!isProject));
    run.disabled = true;
    $('auditContext').textContent = isProject
      ? (needsProject ? 'Select a project to check its configuration.' : workspace.root)
      : 'Personal settings apply across projects.';
    report.replaceChildren();
    if (needsProject) {
      report.append(action('Choose project in Overview →', () => { go('overview'); openProject(); }));
      return;
    }
    report.textContent = 'Checking local files…';
    try {
      const data = await requestJson('/api/audit', {scope});
      if (current !== generation) return;
      render(data);
      log('Security audit · ' + (isProject ? 'Project' : 'Personal') + ' · Files checked ' +
        data.checked + ' · Findings ' + data.findings.length);
    } catch (error) {
      if (current === generation) report.replaceChildren(element('p', error.message, 'security-error'));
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

  async function showLogs(reveal) {
    open.disabled = true;
    error.hidden = true;
    try {
      const data = await requestJson('/api/logs', {});
      path.hidden = !data.available;
      path.textContent = data.directory || '';
      location.textContent = data.available
        ? (data.location === 'adjacent' ? 'Saved beside the application' : 'Saved in your home folder')
        : 'Logging unavailable. Check storage space and folder permissions, then restart.';
      location.classList.toggle('security-error', !data.available);
      if (data.available && reveal) await requestJson('/api/logs', {open: true});
    } catch (exception) {
      if (!reveal) location.textContent = 'Could not check local storage.';
      error.textContent = exception.message;
      error.hidden = false;
    } finally {
      open.disabled = path.hidden;
    }
  }

  open.onclick = () => showLogs(true);
  window.loadLogStatus = () => showLogs(false);
})();
