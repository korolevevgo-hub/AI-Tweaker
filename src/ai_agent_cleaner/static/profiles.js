'use strict';

(() => {
  const page = $('profiles');
  const endpoint = '/api/profiles';
  const kinds = {mcp: 'MCP servers', extensions: 'Extensions', rules: 'Project rules'};
  let data;
  let feedback;
  let failure;
  let busy = false;

  function button(text, action, style = '') {
    const node = element('button', t(text), style);
    node.type = 'button';
    node.onclick = action;
    return node;
  }

  function reportError(error) {
    return error.describe ? error.describe() : error.message;
  }

  // Every mutation is bound to the workspace and profile version last shown.
  // Never send a root path or tell the server what to write to a config file.
  async function run(payload = {}, dialog = null) {
    if (busy || !workspace) return;
    busy = true;
    lock(true);
    page.inert = true;
    page.setAttribute('aria-busy', 'true');
    const form = dialog?.querySelector('fieldset');
    if (form) form.disabled = true;
    feedback = failure = null;
    workspace.needsRefresh = true;
    try {
      const undo = payload.action === 'undo';
      if (undo) {
        await requestJson('/api/undo', {id: data.undo.id});
        workspace.undo = null;
      }
      const result = await requestJson(endpoint, !payload.action || undo ? {} : {...payload, context: data.context});
      if (payload.action === 'export') {
        showExport(result.text);
        return;
      }
      if (result.scope !== workspace.scope || result.root !== workspace.root) {
        throw new Error(t('The profile or workspace changed. Refresh and review again.'));
      }
      data = result;
      workspace.undo = result.undo;
      feedback = {
        save: 'Profile saved on this device.',
        import: 'Profile imported. Review each difference before applying it.',
        delete: 'Profile deleted. Agent settings are unchanged.',
        apply: 'Change applied. Restart the affected agent.',
        undo: 'Restart the affected agent after restoring.'
      }[payload.action];
      dialog?.close();
    } catch (error) {
      // Preserve drafts for validation errors. Version conflicts still require
      // an explicit reload before any new action can be applied.
      if (dialog && ['save', 'import'].includes(payload.action)) {
        const warning = dialog.querySelector('[role=alert]');
        warning.textContent = reportError(error);
        warning.scrollIntoView({block: 'nearest'});
        return;
      }
      dialog?.close();
      data = null;
      failure = () => reportError(error);
    } finally {
      if (form) form.disabled = false;
      lock(false);
      busy = false;
      page.inert = false;
      page.setAttribute('aria-busy', 'false');
      render();
    }
  }

  function sheet(title, confirm, onSubmit) {
    const dialog = element('dialog', undefined, 'profile-sheet');
    const heading = element('h2', title);
    heading.id = 'profileTitle';
    dialog.setAttribute('aria-labelledby', heading.id);
    const form = element('form');
    const fields = element('fieldset');
    const content = element('div', undefined, 'profile-fields');
    const alert = element('p', '', 'profile-alert');
    alert.setAttribute('role', 'alert');
    const actions = element('div', undefined, 'profile-actions');
    const cancel = button(confirm ? 'Cancel' : 'Close', () => dialog.close());
    cancel.autofocus = true;
    actions.append(cancel);
    if (confirm) {
      const submit = button(confirm, null, 'primary');
      submit.type = 'submit';
      actions.append(submit);
    }
    fields.append(content, alert, actions);
    form.append(fields);
    dialog.append(heading, form);
    dialog.onclose = () => dialog.remove();
    dialog.oncancel = event => { if (fields.disabled) event.preventDefault(); };
    form.onsubmit = event => {
      event.preventDefault();
      if (!fields.disabled && onSubmit) onSubmit(dialog);
    };
    document.body.append(dialog);
    return {dialog, content, actions, alert};
  }

  function nameDialog(importing) {
    const name = element('input');
    name.type = 'text';
    name.maxLength = 48;
    name.autocomplete = 'off';
    name.spellcheck = false;
    name.required = true;
    const label = element('label', t('Profile name'));
    label.append(name);
    const json = element('textarea');
    const {dialog, content, alert} = sheet(t(importing ? 'Import profile' : 'Save profile'),
      importing ? 'Import for review' : 'Save profile', () => {
        if (!name.value.trim()) {
          alert.textContent = t('Use a unique profile name with 1 to 48 characters.');
          name.focus();
          return;
        }
        if (importing && new TextEncoder().encode(json.value).length > 262144) {
          alert.textContent = t('This profile exceeds the local limits.');
          return;
        }
        run(importing ? {action: 'import', name: name.value.trim(), text: json.value}
          : {action: 'save', name: name.value.trim()}, dialog);
      });
    content.append(label);
    if (importing) {
      const paste = element('label', t('Paste profile JSON'));
      json.spellcheck = false;
      json.autocomplete = 'off';
      json.required = true;
      json.rows = 7;
      paste.append(json);
      content.append(paste, element('p', t('Import only trusted profiles. Names may be sensitive. Importing saves a local copy without changing agent settings.')));
    } else {
      content.append(element('p', t('Saves local names and switch states for this location. Profiles do not back up file contents.')));
    }
    dialog.showModal();
    name.focus();
  }

  function showExport(text) {
    const {dialog, content, actions, alert} = sheet(t('Export profile'));
    const output = element('textarea');
    output.value = text;
    output.readOnly = true;
    output.spellcheck = false;
    output.rows = 10;
    output.setAttribute('aria-label', t('Profile JSON'));
    content.append(element('p', t('The JSON includes local entry names and relative file paths. Review it before copying or sharing.')), output);
    actions.append(button('Copy', async () => {
      try {
        await navigator.clipboard.writeText(text);
        alert.textContent = t('Copied to the clipboard.');
        alert.classList.add('success');
      } catch {
        output.focus();
        output.select();
        alert.classList.remove('success');
        alert.textContent = t('Text selected. Use your system copy shortcut.');
      }
    }, 'primary'));
    dialog.showModal();
  }

  function deleteProfile(profile) {
    const {dialog, content} = sheet(t('Delete this profile?'), 'Delete profile',
      modal => run({action: 'delete', id: profile.id}, modal));
    content.append(element('bdi', profile.name),
      element('p', t('This permanently deletes the saved profile. Agent settings stay as they are.')));
    dialog.showModal();
  }

  function sourceLabel(item) {
    const agent = item.agent === 'Shared' ? t('Shared') : item.agent;
    return [agent, t(kinds[item.kind])].filter(Boolean).join(' · ');
  }

  function difference(item) {
    const delta = element('span', undefined, 'profile-delta');
    delta.append(element('span', t(state({...item, enabled: item.current}))), element('span', '→'),
      element('strong', t(state(item))));
    return delta;
  }

  function confirmEdit(item, undo) {
    const {dialog, content} = sheet(t(undo ? 'Undo change to “{name}”?' : 'Apply change to “{name}”?', {name: item.name}),
      undo ? 'Undo change' : 'Apply change', modal => run(undo ? {action: 'undo'} : {action: 'apply', key: item.key}, modal));
    content.append(element('p', sourceLabel(item)));
    const path = element('code', workspace.root + '\n' + item.source, 'change-path');
    content.append(path);
    if (undo) {
      content.append(element('p', t('Restore the previous file state if it is still safe to do so.')));
    } else {
      content.append(difference(item));
      if (item.kind === 'rules') content.append(element('p', t('Renames the file in place. Git will see the change.')));
      else if (item.enabled) content.append(element('p', t('Enable only sources you trust. Your agent may execute code when it starts.')));
      content.append(element('p', t('You can undo the last change until the next edit or until you close AI Tweaker.')));
    }
    content.append(element('p', t(data.scope === 'personal' ? 'Personal settings apply across projects.' :
      'This change affects the selected project.')));
    dialog.showModal();
  }

  function profileList() {
    const summary = element('div', undefined, 'profile-summary');
    const info = element('div');
    info.append(element('h2', t('Editable entries ({count})', {count: data.count})),
      element('p', t('Save your current switches or import a profile to compare with this location.'), 'note'));
    const actions = element('div', undefined, 'profile-actions');
    const save = button('Save profile', () => nameDialog(false), 'primary');
    save.disabled = !data.count;
    actions.append(button('Import profile', () => nameDialog(true)), save);
    summary.append(info, actions);
    page.append(summary, element('h2', t('Built-in profile')));
    const preset = element('div', undefined, 'profile-row list');
    const description = element('div');
    description.append(element('strong', t('Pause connections')),
      element('p', t('Review how to disable editable MCP servers and extensions. Rules and permissions stay unchanged.'), 'note'));
    preset.append(description, button('Compare', () => run({action: 'review', id: 'safe'})));
    page.append(preset, element('h2', t('Saved profiles')));
    if (!data.profiles.length) {
      page.append(element('p', t('No profiles saved for this location.'), 'no-items'));
      return;
    }
    const list = element('div', undefined, 'list');
    for (const profile of data.profiles) {
      const row = element('div', undefined, 'profile-row');
      const info = element('div');
      info.append(element('bdi', profile.name), element('p', t('Saved entries ({count})', {count: profile.count}), 'note'));
      const buttons = element('div', undefined, 'profile-actions');
      buttons.append(button('Compare', () => run({action: 'review', id: profile.id})),
        button('Export profile', () => run({action: 'export', id: profile.id}), 'link'),
        button('Delete profile', () => deleteProfile(profile), 'link profile-delete'));
      row.append(info, buttons);
      list.append(row);
    }
    page.append(list);
  }

  function comparison(review) {
    const profile = data.profiles.find(row => row.id === review.id);
    const title = element('h2');
    title.append(element('bdi', profile ? profile.name : t('Pause connections')));
    page.append(title, element('p', t('Already matching ({same}) · Changes ({changes}) · Missing ({missing})',
      {same: review.same, changes: review.changes.length, missing: review.missing.length}), 'note'));
    if (!review.changes.length && !review.missing.length) {
      page.append(element('p', t('No differences to apply.'), 'no-items'));
      return;
    }
    const list = element('div', undefined, 'list profile-comparison');
    for (const item of [...review.changes, ...review.missing]) {
      const row = element('div', undefined, 'profile-row');
      const info = element('div');
      info.append(element('bdi', item.name), element('p', sourceLabel(item), 'note'), element('code', item.source));
      row.append(info);
      if (item.key) {
        const actions = element('div', undefined, 'profile-actions');
        actions.append(difference(item), button('Review change', () => confirmEdit(item, false)));
        row.append(actions);
      } else {
        row.append(element('span', t('Unavailable here'), 'note'));
      }
      list.append(row);
    }
    page.append(list);
  }

  function render() {
    page.replaceChildren();
    if (!workspace || !data) {
      const info = element('div', undefined, 'no-items');
      info.setAttribute('role', failure ? 'alert' : 'status');
      info.append(element('p', failure ? failure() : t(workspace ? 'Reading local profiles…' : 'Open Personal settings or a project first.')));
      if (failure) info.append(button('Retry', load));
      if (!workspace || failure) info.append(button('Open Overview', () => go('overview')));
      page.append(info);
      return;
    }
    const bar = element('div', undefined, 'profile-bar');
    if (data.review) bar.append(button('All profiles', load));
    const scope = element('div', undefined, 'profile-scope');
    scope.append(icon(data.scope), element('bdi', data.scope === 'personal' ? t('Personal settings') : workspace.root));
    const refresh = button('', load);
    refresh.append(icon('refresh'));
    refresh.setAttribute('aria-label', t('Refresh profiles'));
    refresh.title = t('Refresh profiles');
    bar.append(scope, button('Change', () => go('overview'), 'link'), refresh);
    page.append(bar);
    if (feedback) {
      const status = element('p', t(feedback), 'profile-status');
      status.setAttribute('role', 'status');
      page.append(status);
    }
    if (data.skipped) page.append(element('p', t('Skipped files or entries ({count}). Check the current location in Overview.',
      {count: data.skipped}), 'profile-warning'));
    if (data.undo) {
      const undo = button('Undo change', () => confirmEdit(data.undo, true), 'link');
      undo.prepend(icon('undo'));
      const panel = element('div', undefined, 'profile-undo');
      panel.append(undo, element('bdi', data.undo.name), element('code', data.undo.source));
      page.append(panel);
    }
    if (data.review) comparison(data.review);
    else profileList();
  }

  function load() {
    if (busy) return;
    data = failure = feedback = null;
    render();
    if (workspace) run();
  }
  window.loadProfiles = load;
  document.addEventListener('languagechange', () => {
    if (!page.hidden) render();
  });
})();
