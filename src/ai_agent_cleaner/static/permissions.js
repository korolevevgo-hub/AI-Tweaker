'use strict';

(() => {
  const endpoint = '/api/permissions';
  const systemNames = { macos: 'macOS', windows: 'Windows', linux: 'Linux', other: 'System' };
  const dialog = $('permissionDialog');
  let selected = 'system';
  let snapshot;
  let pending;
  let busy = false;
  let currentMessage;

  function message(text = '', error = false) {
    currentMessage = text;
    const status = $('permissionMessage');
    status.hidden = !text;
    status.classList.toggle('error', error);
    status.textContent = typeof text === 'function' ? text() : text;
  }

  function button(text, handler) {
    const node = element('button', text);
    node.type = 'button';
    node.onclick = handler;
    return node;
  }

  function showSandboxPreview(agent, item) {
    const header = element('div', undefined, 'sandbox-heading');
    const logo = icon('codex');
    logo.firstElementChild.setAttribute('href', '#agent-codex');
    const close = button('×', () => dialog.close('cancel'));
    close.setAttribute('aria-label', t('Close'));
    header.append(logo, element('strong', agent.name), element('span', '·  ' + t('Personal settings')), close);
    dialog.prepend(header);
    $('permissionTitle').textContent = t('Limit Codex to read-only?');
    $('permissionEffect').textContent =
      t('Commands can still read files. Writing to disk will require permission, even inside your project.');

    const comparison = element('div', undefined, 'sandbox-comparison');
    const current = element('div', t('Current'));
    const proposed = element('div', t('Proposed'));
    const modes = { 'danger-full-access': 'Full access', 'workspace-write': 'Workspace write' };
    current.append(element('strong', t(modes[item.current] || 'Default')));
    proposed.append(element('strong', t('Read-only')));
    comparison.append(current, element('span', '→'), proposed);

    const details = element('details');
    const summary = element('summary', t('Preview file change'));
    summary.prepend(icon('arrow'));
    summary.append(element('code', agent.source));
    details.append(summary, element('pre', item.change, 'change-path'));
    $('permissionChange').replaceChildren(comparison, details);
    $('permissionCaution').replaceChildren(t('Restart Codex to apply this across projects.'), element('br'),
      t('You can undo this during the session if the file stays unchanged.'));
    $('confirmPermission').textContent = t('Set read-only');
  }

  function confirm(agent, item, undo, overview = false) {
    if (busy || pending) return;
    pending = { agent, item, undo, overview };
    const sandbox = !undo && agent.id === 'codex' && item.id === 'readonly';
    dialog.classList.toggle('sandbox-review', sandbox);
    dialog.setAttribute('aria-describedby', 'permissionEffect permissionCaution');
    if (sandbox) {
      showSandboxPreview(agent, item);
    } else {
      $('permissionTitle').textContent = undo ? t('Undo this restriction?') : agent.name + ' · ' + t(item.title);
      $('permissionEffect').textContent = undo
        ? t('Restore the previous file, including its earlier permissions. This can give the agent more access.')
        : t(item.description);
      $('permissionChange').textContent = agent.source + '\n' + (undo ? t('Undo {title}', {title: t(item.title)}) : item.change);
      $('permissionCaution').textContent = t('This affects personal settings across projects. Restart the agent to apply it.') +
        (undo ? '' : ' ' + t('You can undo here during this session unless the file changes elsewhere.'));
      $('confirmPermission').textContent = undo ? t('Restore settings') : t('Restrict');
    }
    dialog.returnValue = 'cancel';
    dialog.showModal();
  }

  function render() {
    const { agents, system } = snapshot;
    const tabs = $('permissionTabs');
    const page = $('permissionContent');
    tabs.replaceChildren();
    page.replaceChildren();
    for (const { id, name } of [{ id: 'system', name: systemNames[system.platform] }, ...agents]) {
      const tab = button(system.platform === 'other' && id === 'system' ? t('System') : name, () => {
        selected = id;
        message();
        render();
        tabs.querySelector('[aria-pressed=true]').focus();
      });
      tab.dataset.agent = id;
      tab.setAttribute('aria-pressed', String(selected === id));
      tabs.append(tab);
    }
    const agent = agents.find(a => a.id === selected);
    const heading = element('div', undefined, 'permissions-heading');
    const info = element('div');
    info.append(element('h2', agent ? t('Personal restrictions') : t('System settings')));
    if (agent) info.append(element('code', agent.source));
    heading.append(info);
    if (agent?.undo) {
      const undo = button(t('Undo last restriction'), () => confirm(agent, agent.undo, true));
      undo.prepend(icon('undo'));
      heading.append(undo);
    }
    page.append(heading);
    page.append(element('p', agent
      ? t('Only explicit restrictions in this file are shown. Project settings, managed policies and launch options can change effective access.')
      : t(system.note), 'permissions-note'));
    if (agent?.notice) page.append(element('p', t(agent.notice), 'permission-notice'));
    const rows = agent ? agent.controls : system.items;
    if (!rows.length) return;
    const list = element('div', undefined, 'list');
    for (const item of rows) {
      const row = element('div', undefined, 'entry permission-row');
      const copy = element('div');
      const title = t(item.title);
      copy.append(element('strong', title), element('small', t(item.description)));
      if (item.hint) copy.append(element('small', t(item.hint), 'permission-hint'));
      row.append(copy);
      if (!agent) {
        const open = button(t('Open'), () => update({ panel: item.id }));
        open.setAttribute('aria-label', t('Open {title}', {title}));
        open.append(icon('external'));
        row.append(open);
      } else if (item.key) {
        const restrict = button(t('Restrict'), () => confirm(agent, item, false));
        restrict.setAttribute('aria-label', t('Restrict {title}', {title}));
        row.append(restrict);
      } else {
        row.append(element('span', item.blocked ? t('Restricted') : t('Review'), item.blocked ? 'restricted' : 'state'));
      }
      list.append(row);
    }
    page.append(list);
    if (!agent) page.append(element('p', t('Select the app or the terminal running it in system settings. AI Tweaker cannot verify the switches there.'), 'note'));
  }

  async function update(action = {}) {
    if (busy) return;
    busy = true;
    if (action.overview) lock(true);
    $('permissions').setAttribute('aria-busy', 'true');
    $('permissions').inert = true;
    message();
    try {
      if (action.panel) {
        await requestJson(endpoint, action);
        message(() => t('Check the permission in system settings.'));
        return;
      }
      if (action.item) {
        await requestJson(endpoint, { id: action.item.key });
        if (workspace?.scope === 'personal') workspace.needsRefresh = true;
        const {agent: {name}, item: {title}, undo} = action;
        const text = () => name + ' · ' + t(title) + ' · ' + (undo ? t('Restored') : t('Restricted'));
        log(text);
        if (action.overview) {
          await inspect({scope: 'personal'}, () => t('Restart Codex to apply read-only access. Undo in Permissions → Codex during this session.'));
          return;
        }
        message(() => text() + '. ' + t('Restart the agent to apply the change.'));
      }
      snapshot = await requestJson(endpoint, {});
      render();
    } catch (error) {
      if (action.overview) {
        await inspect({scope: 'personal'});
        notice(error.describe || error.message, true);
        return;
      }
      if (!action.panel) {
        snapshot = null;
        $('permissionContent').replaceChildren();
        $('permissionTabs').replaceChildren();
      }
      message(error.describe || error.message, true);
    } finally {
      if (action.overview) lock(false);
      $('permissions').inert = false;
      $('permissions').setAttribute('aria-busy', 'false');
      busy = false;
    }
  }

  dialog.onclose = () => {
    const action = pending;
    pending = null;
    dialog.querySelector('.sandbox-heading')?.remove();
    if (action && dialog.returnValue === 'ok') update(action);
  };
  window.reviewCodexAccess = async () => {
    if (working || pending || view !== 'overview' || workspace?.scope !== 'personal') return;
    if (busy) {
      notice(() => t('Please wait for the permissions check to finish.'), true);
      return;
    }
    // The audit can be stale. Offer only a fresh, version-bound personal action.
    const trigger = document.activeElement;
    let agent, item;
    lock(true);
    notice();
    try {
      const {agents} = await requestJson(endpoint, {});
      agent = agents.find(entry => entry.id === 'codex');
      item = agent?.controls.find(entry => entry.id === 'readonly');
      if (!item?.key || item.current !== 'danger-full-access') {
        await inspect({scope: 'personal'});
        notice(() => t('The full access setting could not be verified. Review Permissions → Codex.'), true);
        return;
      }
    } catch (error) {
      notice(error.describe || error.message, true);
      return;
    } finally {
      lock(false);
    }
    trigger?.focus({preventScroll: true});
    confirm(agent, item, false, true);
  };
  $('refreshPermissions').onclick = () => update();
  window.reviewRestrictions = (agent) => {
    selected = agent;
    go('permissions');
  };
  window.loadPermissions = () => update();
  document.addEventListener('languagechange', () => {
    if ($('permissions').hidden) return;
    if (snapshot) render();
    if (typeof currentMessage === 'function') message(currentMessage, $('permissionMessage').classList.contains('error'));
  });
})();
