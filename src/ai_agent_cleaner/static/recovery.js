'use strict';

// The local server chooses the release and the exact assets. Language and
// navigation changes only redraw the result, never repeat a network request.
(() => {
  const check = $('checkUpdates');
  const startup = $('startupChecks');
  const links = document.querySelectorAll('#about [data-destination]');
  const api = payload => requestJson('/api/updates', payload);
  let checking = false;
  let result = null;
  let preferenceError = '';
  $('productName').textContent = document.title;
  $('aboutPrivacy').onclick = () => go('privacy');
  $('aboutFeedback').onclick = () => $('feedback').click();
  $('showUpdate').onclick = () => {
    go('about');
    if (view === 'about') $('pageTitle').focus();
  };

  function showResult() {
    const status = $('updateStatus');
    const available = Boolean(result?.available);
    const pkg = result?.package;
    $('updatePreferenceError').hidden = !preferenceError;
    $('updatePreferenceError').textContent = t(preferenceError);
    $('updateResult').hidden = !checking && !result;
    $('updateBadge').hidden = $('showUpdate').hidden = !available;
    status.classList.toggle('issue', Boolean(result?.unavailable));
    status.classList.toggle('success', Boolean(result?.latest));
    status.textContent = checking ? t('Checking…')
      : result?.unavailable ? t('Could not check GitHub. Check your connection or try again later.')
      : available ? t('Stable release {version} is available.', {version: result.latest})
      : result?.latest ? t('No newer stable release. Latest stable version on GitHub is {version}.', {version: result.latest})
      : '';
    $('updateTitle').textContent = available ? status.textContent : '';
    const current = result?.latest === 'v' + $('installedVersion').textContent;
    $('missingPackage').hidden = Boolean(pkg) || !(available || current);
    $('stalePackage').hidden = !result?.stale;
    $('updatePackage').hidden = !pkg;
    check.classList.toggle('primary', !pkg);
    if (!pkg) return;
    $('packagePlatform').textContent = pkg.platform + ' · ' + size(pkg.size);
    $('packageName').textContent = pkg.name;
    $('packageHash').textContent = pkg.sha256;
    $('openChecksum').textContent = pkg.name + '.sha256';
    $('downloadLabel').textContent = available ? t('Download {version}', {version: result.latest}) : t('Download again');
  }

  async function checkRelease(action) {
    if (checking) return;
    checking = check.disabled = true;
    result = null;
    $('openError').hidden = $('downloadStatus').hidden = true;
    $('packageDetails').open = false;
    showResult();
    try {
      const response = await api({action});
      result = response.latest || response.unavailable ? response : null;
    } catch {
      result = {unavailable: true};
    } finally {
      checking = check.disabled = false;
      showResult();
    }
  }

  check.onclick = () => checkRelease('check');
  startup.onchange = async () => {
    startup.disabled = true;
    try {
      const saved = await api({action: 'configure', enabled: startup.checked});
      startup.checked = saved.enabled;
      preferenceError = '';
    } catch {
      startup.checked = !startup.checked;
      preferenceError = 'Could not save your update preference.';
    } finally {
      startup.disabled = false;
      showResult();
    }
  };

  for (const link of links) {
    link.onclick = async () => {
      const target = link.dataset.destination;
      const payload = {action: 'open', target};
      if (target === 'download' || target === 'checksum') {
        if (!result?.package) return;
        payload.version = result.latest;
      }
      const displayed = result;
      for (const button of links) button.disabled = true;
      $('openError').hidden = $('downloadStatus').hidden = true;
      try {
        const response = await api(payload);
        if (payload.version && displayed !== result) return;
        if (response.stale) {
          result = {stale: true};
          showResult();
        } else {
          $('openError').hidden = Boolean(response.opened);
          $('downloadStatus').hidden = !(response.opened && target === 'download');
        }
      } catch {
        $('openError').hidden = false;
      } finally {
        for (const button of links) button.disabled = false;
      }
    };
  }
  document.addEventListener('languagechange', showResult);

  async function initialize() {
    try {
      const settings = await api({action: 'settings'});
      startup.checked = settings.enabled;
      startup.disabled = false;
      if (settings.enabled) return checkRelease('startup');
    } catch {
      preferenceError = 'Could not load your update preference.';
      showResult();
    }
    check.disabled = false;
  }
  initialize();
})();

(() => {
  const page = $('recovery');
  const content = $('recoveryContent');
  const status = $('recoveryStatus');
  const descriptions = {
    add: 'Added', restrict: 'Restricted', enable: 'Enabled', disable: 'Disabled'
  };
  let state;
  let feedback = '';
  let problem;
  let busy = false;
  $('dismissRecoveryWarning').onclick = () => { $('recoveryWarning').hidden = true; };

  function control(label, callback, style, id) {
    const button = element('button', t(label), style);
    button.type = 'button';
    if (id) button.id = id;
    button.onclick = callback;
    return button;
  }

  function dateLabel(entry) {
    return new Date(entry.time).toLocaleString(document.documentElement.lang, {
      year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit'
    });
  }

  function description(entry) {
    return [t(sections[entry.kind][0]), t(descriptions[entry.action])].join(' · ');
  }

  function privacyNote() {
    return t('Earlier settings can contain secrets. Copies are encrypted on this device. Anyone with access to your user profile can also access the key.');
  }

  function confirm(action, entry) {
    if (working || busy || !state) return;
    const dialog = element('dialog');
    dialog.id = 'recoveryDialog';
    dialog.setAttribute('aria-labelledby', 'recoveryTitle');
    const enable = action === 'configure' && !state.enabled;
    const restore = action === 'restore';
    const title = element('h2', restore ? t('Restore this change?')
      : enable ? t('Turn on local history?')
      : action === 'clear' ? t('Clear all recovery points?') : t('Turn off and clear history?'));
    title.id = 'recoveryTitle';
    dialog.append(title);
    const payload = {action};
    if (restore) {
      payload.key = entry.key;
      dialog.append(element('p', description(entry) + ' · ' + dateLabel(entry)));
      const path = element('div', undefined, 'change-path');
      path.append(element('bdi', workspace.root), element('br'), element('bdi', entry.source));
      dialog.append(path, element('p', t(entry.created
        ? 'Undo removes this new file only if it is unchanged. Folders are kept.'
        : entry.kind === 'rules' ? 'Restore the previous rule filename if the file is unchanged.'
        : 'Restore the previous settings only if this file is unchanged. This can grant access or enable tools again.')));
    } else {
      if (action === 'configure') payload.enabled = enable;
      dialog.append(element('p', enable ? privacyNote()
        : t('This permanently deletes recovery points for personal settings and every project. Current settings stay as they are.')));
    }
    const form = element('form');
    form.method = 'dialog';
    const cancel = element('button', t('Cancel'));
    cancel.value = 'cancel';
    cancel.autofocus = true;
    const apply = element('button', restore ? t('Restore') : enable ? t('Turn on history')
      : action === 'clear' ? t('Clear all history') : t('Turn off and clear'), restore || enable ? 'primary' : 'destructive');
    apply.id = 'confirmRecovery';
    apply.value = 'ok';
    form.append(cancel, apply);
    dialog.append(form);
    form.onsubmit = event => {
      event.preventDefault();
      dialog.close();
      if (event.submitter === apply) run(payload);
    };
    dialog.onclose = () => dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
  }

  function settings() {
    const panel = element('div', undefined, 'recovery-options panel');
    const copy = element('div');
    const title = element('h2', t('Local history'));
    title.append(element('span', t(state.enabled ? 'On' : 'Off'), state.enabled ? 'active' : ''));
    copy.append(title, element('p', t('Keep up to {count} recent changes across personal settings and projects, even after restarting.', {count: state.limit})));
    const toggle = control(state.enabled ? 'Turn off history' : 'Turn on history', () => confirm('configure'),
      state.enabled ? '' : 'primary', 'recoveryToggle');
    toggle.setAttribute('aria-haspopup', 'dialog');
    panel.append(copy, toggle, element('p', privacyNote(), 'note'));
    return panel;
  }

  function history() {
    const bar = element('div', undefined, 'recovery-location');
    const location = element('div');
    location.append(icon(state.scope), element('bdi', state.scope === 'personal' ? t('Personal settings') : workspace.root));
    const refresh = control('', () => run(), '', 'recoveryRefresh');
    refresh.append(icon('refresh'));
    refresh.title = t('Refresh settings');
    refresh.setAttribute('aria-label', refresh.title);
    bar.append(location, control('Change', () => go('overview'), 'link'), refresh);
    content.append(bar);

    if (!state.entries.length) {
      const empty = element('div', undefined, 'recovery-empty');
      empty.append(icon('recovery'), element('strong', t('No recovery points here yet')),
        element('p', t('Changes you make here will appear after you save them. To recover cleaned files, use the system Trash.')));
      content.append(empty);
    } else {
      const list = element('ul', undefined, 'list recovery-list');
      for (const entry of state.entries) {
        const row = element('li');
        const copy = element('div');
        const when = element('time', dateLabel(entry));
        when.dateTime = entry.time;
        copy.append(element('strong', description(entry)), element('bdi', entry.source), when);
        row.append(icon(entry.kind), copy);
        if (entry.key) {
          const button = control('Restore', () => confirm('restore', entry));
          button.dataset.recoveryKey = '';
          button.setAttribute('aria-haspopup', 'dialog');
          button.setAttribute('aria-label', t('Restore') + ' · ' + entry.source + ' · ' + dateLabel(entry));
          row.append(button);
        } else {
          row.append(element('span', t('Unavailable'), 'note'));
        }
        list.append(row);
      }
      content.append(list);
      if (state.entries.some(entry => !entry.key)) {
        content.append(element('p', t('Only the most recent matching state of a file can be restored. Files changed elsewhere are protected.'), 'note'));
      }
    }
    const clear = control('Clear all history', () => confirm('clear'), 'link', 'recoveryClear');
    clear.setAttribute('aria-haspopup', 'dialog');
    content.append(clear);
  }

  function render() {
    if (page.hidden) return;
    content.replaceChildren();
    status.hidden = !problem && !feedback;
    status.classList.toggle('issue', Boolean(problem));
    status.textContent = [t(feedback), problem?.()].filter(Boolean).join(' ');
    if (!workspace) {
      content.append(control('Overview', () => go('overview')));
    } else if (!state) {
      content.append(control('Retry', () => run()));
    } else {
      content.append(settings());
      if (state.available && state.enabled) history();
      if (!state.available) content.append(control('Retry', () => run()));
    }
  }

  async function run(payload = {action: 'list'}) {
    if (busy || working || page.hidden) return;
    problem = null;
    feedback = '';
    state = null;
    if (!workspace) {
      problem = () => t('Choose a project folder or Personal settings.');
      render();
      return;
    }
    busy = true;
    lock(true);
    page.inert = true;
    page.setAttribute('aria-busy', 'true');
    status.hidden = false;
    status.classList.remove('issue');
    status.textContent = t('Reading local settings…');
    content.replaceChildren();
    try {
      const result = await requestJson('/api/recovery', {...payload, ...checkLocation(scope)});
      // File restoration and updating local history are separate operations.
      // If the latter fails, report both outcomes and discard stale actions.
      if (payload.action === 'restore' && result.changed) {
        feedback = 'Restored. Restart the affected agent.';
        log(() => t('Restored. Restart the affected agent.'));
        await inspect(currentLocation());
      }
      if (!result.available) {
        // A readable container with a lost key can be reset explicitly.
        // Never offer to overwrite an unsafe or inaccessible location.
        if (result.enabled) state = result;
        problem = () => t('Cannot access local recovery history.');
        return;
      }
      state = result;
      if (state.warning) $('recoveryWarning').hidden = false;
      if (payload.action === 'clear') {
        feedback = 'Recovery history cleared.';
      } else if (payload.action === 'configure') {
        feedback = state.enabled ? 'Local history is on.' : 'Local history is off. Recovery history cleared.';
      }
      if (payload.action === 'clear' || payload.action === 'configure') $('recoveryWarning').hidden = true;
    } catch (error) {
      problem = error.describe || (() => t('Cannot access local recovery history.'));
    } finally {
      page.inert = false;
      page.setAttribute('aria-busy', 'false');
      lock(false);
      busy = false;
      render();
    }
  }

  window.loadRecovery = () => run();
  document.addEventListener('languagechange', () => { if (!busy) render(); });
})();
