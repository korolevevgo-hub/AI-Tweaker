'use strict';

(() => {
  const endpoint = '/api/permissions';
  const systemNames = { macos: 'macOS', windows: 'Windows', linux: 'Linux', other: 'System' };
  const dialog = $('permissionDialog');
  let selected = 'system';
  let snapshot;
  let pending;
  let busy = false;

  function message(text = '', error = false) {
    const status = $('permissionMessage');
    status.hidden = !text;
    status.classList.toggle('error', error);
    status.textContent = text;
  }

  function button(text, handler) {
    const node = element('button', text);
    node.type = 'button';
    node.onclick = handler;
    return node;
  }

  function confirm(agent, item, undo) {
    if (busy) return;
    pending = { agent, item, undo };
    $('permissionTitle').textContent = undo ? 'Undo this restriction?' : agent.name + ' · ' + item.title;
    $('permissionEffect').textContent = undo
      ? 'Restore the previous file, including its earlier permissions. This can give the agent more access.'
      : item.description;
    $('permissionChange').textContent = agent.source + '\n' + (undo ? 'Undo ' + item.title : item.change);
    $('permissionCaution').textContent = 'This affects personal settings across projects. Restart the agent to apply it.' +
      (undo ? '' : ' You can undo here during this session unless the file changes elsewhere.');
    $('confirmPermission').textContent = undo ? 'Restore settings' : 'Restrict';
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
      const tab = button(name, () => {
        selected = id;
        message();
        render();
        tabs.querySelector('[aria-pressed=true]').focus();
      });
      tab.setAttribute('aria-pressed', String(selected === id));
      tabs.append(tab);
    }
    const agent = agents.find(a => a.id === selected);
    const heading = element('div', undefined, 'permissions-heading');
    const info = element('div');
    info.append(element('h2', agent ? 'Personal restrictions' : 'System settings'));
    if (agent) info.append(element('code', agent.source));
    heading.append(info);
    if (agent?.undo) {
      const undo = button('Undo last restriction', () => confirm(agent, agent.undo, true));
      undo.prepend(icon('undo'));
      heading.append(undo);
    }
    page.append(heading);
    page.append(element('p', agent
      ? 'Only explicit restrictions in this file are shown. Project settings, managed policies and launch options can change effective access.'
      : system.note, 'permissions-note'));
    if (agent?.notice) page.append(element('p', agent.notice, 'permission-notice'));
    const rows = agent ? agent.controls : system.items;
    if (!rows.length) return;
    const list = element('div', undefined, 'list');
    for (const item of rows) {
      const row = element('div', undefined, 'entry permission-row');
      const copy = element('div');
      copy.append(element('strong', item.title), element('small', item.description));
      if (item.hint) copy.append(element('small', item.hint, 'permission-hint'));
      row.append(copy);
      if (!agent) {
        const open = button('Open', () => update({ panel: item.id }));
        open.setAttribute('aria-label', 'Open ' + item.title);
        open.append(icon('external'));
        row.append(open);
      } else if (item.key) {
        const restrict = button('Restrict', () => confirm(agent, item, false));
        restrict.setAttribute('aria-label', 'Restrict ' + item.title);
        row.append(restrict);
      } else {
        row.append(element('span', item.blocked ? 'Restricted' : 'Review', item.blocked ? 'restricted' : 'state'));
      }
      list.append(row);
    }
    page.append(list);
    if (!agent) page.append(element('p', 'Select the app or the terminal running it in system settings. AI Tweaker cannot verify the switches there.', 'note'));
  }

  async function update(action = {}) {
    if (busy) return;
    busy = true;
    $('permissions').setAttribute('aria-busy', 'true');
    $('permissions').inert = true;
    message();
    try {
      if (action.panel) {
        await requestJson(endpoint, action);
        message('Check the permission in system settings.');
        return;
      }
      if (action.item) {
        await requestJson(endpoint, { id: action.item.key });
        if (workspace?.scope === 'personal') workspace.needsRefresh = true;
        const text = action.agent.name + ' · ' + action.item.title +
          (action.undo ? ' restored.' : ' restricted.');
        log(text);
        message(text + ' Restart the agent to apply the change.');
      }
      snapshot = await requestJson(endpoint, {});
      render();
    } catch (error) {
      if (!action.panel) $('permissionContent').replaceChildren();
      message(error.message, true);
    } finally {
      $('permissions').inert = false;
      $('permissions').setAttribute('aria-busy', 'false');
      busy = false;
    }
  }

  dialog.onclose = () => {
    const action = pending;
    pending = null;
    if (action && dialog.returnValue === 'ok') update(action);
  };
  $('refreshPermissions').onclick = () => update();
  window.reviewRestrictions = (agent) => {
    selected = agent;
    go('permissions');
  };
  window.loadPermissions = () => update();
})();
