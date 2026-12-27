'use strict';

(() => {
  const page = $('sync');
  const kinds = {mcp: 'MCP servers', extensions: 'Extensions', rules: 'Project rules'};
  const invalidName = 'Use a unique profile name with 1 to 48 characters.';
  const disclosure = 'Anyone with folder access can read the profile name, scope, timestamp, entry names, relative paths and switch states.';
  let data;
  let busy = false;
  let draft = '';
  let feedback;
  let failure;

  function button(label, action, style = '') {
    const node = element('button', t(label), style);
    node.type = 'button';
    node.onclick = action;
    return node;
  }

  function openProfiles() {
    go('profiles');
  }

  function chooseFolder() {
    run({action: 'select'});
  }

  function canPickFolder() {
    return !$('browse').hidden;
  }

  // The folder stays on the server. Use only a reviewed, single-use key
  // for transfers, never a path or a list of entries supplied by the UI.
  async function run(payload = {}) {
    if (busy || !workspace) return;
    busy = true;
    lock(true);
    page.inert = true;
    page.setAttribute('aria-busy', 'true');
    workspace.needsRefresh = true;
    const pull = data?.review?.direction === 'pull';
    feedback = failure = null;
    try {
      const result = payload.action === 'select'
        ? await requestJson('/api/sync/select', {})
        : await requestJson('/api/sync', payload.action ? {...payload, context: data.context} : {});
      if (result.scope !== workspace.scope || result.root !== workspace.root) {
        throw new Error(t('The profile or workspace changed. Refresh and review again.'));
      }
      data = result;
      draft = data.review?.name || '';
      if (payload.action === 'confirm') {
        feedback = pull ? 'Profile imported. Review each difference before applying it.' :
          'Snapshot saved. Your sync service handles delivery to other devices.';
      }
      if (payload.action === 'disconnect') feedback = 'Folder disconnected. Shared files stay in place.';
    } catch (error) {
      failure = error.describe || (() => error.message);
      if (!(pull && payload.action === 'confirm' && failure() === t(invalidName))) {
        // Hide stale transfer actions but keep a way to forget a broken mount.
        data = data?.folder && payload.action !== 'disconnect'
          ? {folder: data.folder, scope: data.scope, context: data.context} : null;
      }
    } finally {
      lock(false);
      busy = false;
      page.inert = false;
      page.setAttribute('aria-busy', 'false');
      render();
      if (failure && data?.review) page.querySelector('input').focus();
      else if (payload.action && !page.hidden) page.scrollIntoView({block: 'start'});
    }
  }

  function scopeBar() {
    const bar = element('div', undefined, 'sync-bar');
    const scope = element('div', undefined, 'sync-scope');
    scope.append(icon(data.scope), element('bdi', data.scope === 'personal' ? t('Personal settings') : workspace.root));
    bar.append(scope);
    if (!data.review) {
      bar.append(button('Change', () => go('overview'), 'link'));
      const refresh = button('', load);
      refresh.append(icon('refresh'));
      refresh.title = t('Refresh snapshots');
      refresh.setAttribute('aria-label', refresh.title);
      bar.append(refresh);
    }
    return bar;
  }

  function folderPanel() {
    const panel = element('div', undefined, 'sync-folder');
    const details = element('div');
    details.append(element('h2', t('Manual profile sync')));
    const actions = element('div', undefined, 'sync-actions');
    if (data.folder) {
      details.append(element('bdi', data.folder, 'sync-path'));
      if (canPickFolder()) actions.append(button('Change folder', chooseFolder));
      actions.append(button('Disconnect', () => run({action: 'disconnect'}), 'link'));
    } else if (canPickFolder()) {
      details.append(element('p', t('Choose a folder you already sync across devices. The selection lasts until you quit AI Tweaker.')));
      actions.append(button('Choose folder', chooseFolder, 'primary'));
    } else {
      details.append(element('p', t('Folder selection is available in the desktop app.')));
    }
    panel.append(details, actions);
    page.append(panel, element('p', t(disclosure), 'note'));
  }

  function metadata(item) {
    const info = element('div');
    info.append(element('bdi', item.name));
    const parts = [t('Saved entries ({count})', {count: item.count})];
    if (item.created) parts.push(new Date(item.created).toLocaleString(document.documentElement.lang));
    info.append(element('p', parts.join(' · '), 'note'));
    return info;
  }

  function collection(pull) {
    const items = pull ? data.snapshots : data.profiles;
    const header = element('div', undefined, 'sync-heading');
    header.append(element('h2', t(pull ? 'In the shared folder' : 'On this device')));
    if (!pull) header.append(button('Profiles', openProfiles, 'link'));
    page.append(header);
    if (pull && data.incomplete) {
      page.append(element('p', t('The scan reached its limit. Some snapshots may be missing.'), 'sync-warning'));
    }
    if (pull && data.skipped) {
      page.append(element('p', t('Skipped invalid or unreadable snapshots ({count}).', {count: data.skipped}), 'sync-warning'));
    }
    if (!items.length) {
      page.append(element('p', t(pull ? 'No matching snapshots found.' : 'No profiles saved for this location.'), 'no-items'));
      return;
    }
    const list = element('div', undefined, 'list');
    for (const item of items) {
      const row = element('div', undefined, 'sync-row');
      const preview = button(pull ? 'Review import' : 'Review sharing', () =>
        run({action: 'preview', direction: pull ? 'pull' : 'publish', id: item.id}));
      row.append(metadata(item), preview);
      list.append(row);
    }
    page.append(list);
  }

  function cancelPreview() {
    run({action: 'cancel', key: data.review.key});
  }

  function review(snapshot) {
    const pull = snapshot.direction === 'pull';
    const heading = element('div', undefined, 'sync-heading');
    heading.append(element('h2', t(pull ? 'Review import' : 'Review sharing')), button('Cancel', cancelPreview, 'link'));
    page.append(heading, metadata(snapshot), element('bdi', data.folder, 'sync-path'),
      element('p', t(pull ? 'Only import snapshots you trust. Review and apply changes separately in Profiles.' : disclosure), 'sync-warning'));
    const list = element('div', undefined, 'list sync-preview');
    list.tabIndex = 0;
    for (const item of snapshot.entries) {
      const row = element('div', undefined, 'sync-row');
      const info = element('div');
      const agent = item.agent === 'Shared' ? t('Shared') : item.agent;
      info.append(element('bdi', item.name), element('p', [agent, t(kinds[item.kind])].join(' · '), 'note'),
        element('code', item.source));
      row.append(info, element('strong', t(state(item))));
      list.append(row);
    }
    page.append(list);
    const actions = element('div', undefined, 'sync-actions');
    const confirm = button(pull ? 'Create local profile' : 'Save to shared folder', () => {
      const payload = {action: 'confirm', key: snapshot.key};
      if (pull) payload.name = draft.trim();
      run(payload);
    }, 'primary');
    if (pull) {
      const label = element('label', t('Profile name'));
      const input = element('input');
      input.type = 'text';
      input.maxLength = 48;
      input.autocomplete = 'off';
      input.spellcheck = false;
      input.value = draft;
      input.oninput = () => {
        draft = input.value;
        confirm.disabled = !draft.trim();
      };
      confirm.disabled = !draft.trim();
      label.append(input);
      actions.append(label);
    }
    actions.append(confirm);
    page.append(actions);
    if (failure) {
      const alert = element('p', failure(), 'sync-warning');
      alert.setAttribute('role', 'alert');
      page.append(alert);
    }
  }

  function render() {
    page.replaceChildren();
    if (!workspace || !data) {
      const info = element('div', undefined, 'no-items');
      info.setAttribute('role', failure ? 'alert' : 'status');
      info.append(element('p', failure ? failure() : t(workspace ? 'Reading snapshots…' : 'Open Personal settings or a project first.')));
      if (failure) info.append(button('Retry', load));
      if (failure && canPickFolder()) info.append(button('Change folder', chooseFolder));
      if (!workspace || failure) info.append(button('Open Overview', () => go('overview')));
      page.append(info);
      return;
    }
    page.append(scopeBar());
    if (data.review) {
      review(data.review);
      return;
    }
    if (feedback) {
      const status = element('div', undefined, 'sync-status');
      status.setAttribute('role', 'status');
      status.append(element('span', t(feedback)));
      if (feedback === 'Profile imported. Review each difference before applying it.') {
        status.append(button('Profiles', openProfiles, 'link'));
      }
      page.append(status);
    }
    folderPanel();
    if (failure || data.error) {
      const alert = element('p', failure ? failure() : t(data.error), 'sync-warning');
      alert.setAttribute('role', 'alert');
      page.append(alert, button('Retry', load));
      return;
    }
    if (data.folder) {
      collection(false);
      collection(true);
    } else page.append(button('Profiles', openProfiles, 'link'));
  }

  function load() {
    if (busy) return;
    draft = '';
    data = failure = feedback = null;
    render();
    if (workspace) run();
  }
  window.loadSync = load;
  document.addEventListener('languagechange', () => {
    if (!page.hidden) render();
  });
})();
