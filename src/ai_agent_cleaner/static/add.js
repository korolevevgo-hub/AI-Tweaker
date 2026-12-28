'use strict';

(() => {
  const titles = {mcp: 'New MCP server', extensions: 'New plugin setting', rules: 'New project rule'};
  const endpoint = '/api/add';

  window.openAddition = function (kind, preferredAgent) {
    if (working || $('addDialog') || !workspace) return;
    const snapshot = workspace;
    const targets = snapshot.addTargets.filter(item => item.kind === kind);
    if (!targets.length) return;

    const dialog = element('dialog');
    dialog.id = 'addDialog';
    dialog.setAttribute('aria-labelledby', 'addTitle');
    const heading = element('div', undefined, 'add-heading');
    const title = element('h2');
    title.id = 'addTitle';
    const scope = element('span', undefined, 'add-scope');
    heading.append(icon(kind), title, scope);
    const form = element('form');
    form.autocomplete = 'off';
    const body = element('div', undefined, 'add-body');
    const fields = element('fieldset', undefined, 'add-fields');
    const path = element('div', undefined, 'add-path');
    path.id = 'addPath';
    const filename = element('bdi');
    path.append(element('bdi', snapshot.root), filename);
    const review = element('div', undefined, 'add-review');
    const operation = element('strong');
    const snippet = element('pre');
    snippet.id = 'addSnippet';
    snippet.tabIndex = 0;
    review.append(operation, snippet);
    const hint = element('p', undefined, 'add-hint');
    const error = element('p', undefined, 'add-error');
    error.id = 'addError';
    error.setAttribute('role', 'alert');
    const actions = element('div', undefined, 'add-actions');
    const bindings = [];
    let result = null;
    let pending = false;
    let failure;

    function label(node, key) {
      bindings.push(() => { node.textContent = t(key); });
      return node;
    }

    function button(id, key, action, primary = false) {
      const node = label(element('button'), key);
      node.id = id;
      node.type = action ? 'button' : 'submit';
      node.onclick = action;
      if (primary) node.className = 'primary';
      return node;
    }

    function field(parent, id, key, type = 'text', placeholder = '') {
      const wrapper = element('label');
      const control = element(['textarea', 'select'].includes(type) ? type : 'input');
      if (control.tagName === 'INPUT') control.type = type;
      control.id = id;
      control.autocomplete = 'off';
      control.spellcheck = false;
      control.autocapitalize = 'off';
      if (placeholder) control.placeholder = placeholder;
      wrapper.append(label(element('span'), key), control);
      parent.append(wrapper);
      return control;
    }

    function option(select, value, key) {
      const item = element('option', value);
      item.value = value;
      if (key) label(item, key);
      select.append(item);
    }

    const destination = element('div', undefined, 'add-pair');
    fields.append(destination);
    const agent = field(destination, 'addAgent', 'Agent', 'select');
    const source = field(destination, 'addSource', 'Target file', 'select');
    const agents = [...new Set(targets.map(item => item.agent))];
    for (const value of agents) option(agent, value, value === 'Shared' ? 'Shared' : null);
    const preferred = agents.find(value => value === additionAgent(kind, preferredAgent)) ||
      agents.find(value => value.split(' / ').includes(preferredAgent));
    if (preferred) agent.value = preferred;

    const names = {mcp: 'Server name', extensions: 'Plugin identifier', rules: 'File name without extension'};
    const examples = {mcp: 'docs', extensions: 'example@marketplace', rules: 'code-style'};
    const details = element('div', undefined, 'add-pair');
    fields.append(details);
    const name = field(details, 'addName', names[kind], 'text', examples[kind]);
    name.maxLength = kind === 'extensions' ? 129 : 64;
    let transport, url, command, args, enabled, text;
    if (kind === 'mcp') {
      transport = field(details, 'addTransport', 'Connection', 'select');
      option(transport, 'url', 'Server URL');
      option(transport, 'stdio', 'Local command (stdio)');
      url = field(fields, 'addUrl', 'Server URL', 'text', 'https://example.com/mcp');
      url.inputMode = 'url';
      const note = label(element('small'), 'Use HTTPS or local HTTP. Omit credentials, query strings and fragments.');
      url.parentElement.append(note);
      command = field(fields, 'addCommand', 'Executable or path', 'text', 'mcp-server');
      args = field(fields, 'addArgs', 'Arguments · one per line', 'textarea', '--port\n8080');
      args.rows = 3;
      args.parentElement.append(label(element('small'), 'Enter arguments separately. Shell syntax is not expanded.'));
      transport.onchange = () => {
        const local = transport.value === 'stdio';
        url.parentElement.hidden = local;
        command.parentElement.hidden = args.parentElement.hidden = !local;
        clearError();
      };
      transport.onchange();
    } else if (kind === 'extensions') {
      enabled = field(fields, 'addEnabled', 'Enable plugin', 'checkbox');
      enabled.parentElement.className = 'add-check';
    } else {
      text = field(fields, 'addText', 'Rule text', 'textarea');
      text.rows = 7;
    }
    const hints = {
      mcp: 'AI Tweaker saves the configuration without installing or starting the server. Your agent may run it. Use only trusted sources.',
      extensions: 'AI Tweaker only saves a setting. Your agent may install or update even a disabled plugin. Use only trusted sources.',
      rules: 'Use only trusted instructions. Project rules can be committed to Git. Keep secrets out of the file.'
    };
    label(hint, hints[kind]);
    const cancel = button('addCancel', 'Cancel', () => leave(false));
    const back = button('addBack', 'Back', () => leave(true));
    const preview = button('addPreview', 'Preview change', null, true);
    const confirm = button('addConfirm', 'Confirm', apply, true);
    actions.append(cancel, back, preview, confirm);
    body.append(path, fields, review, hint, error);
    form.append(body, actions);
    dialog.append(heading, form);

    function selected() {
      return targets.find(item => item.source === source.value);
    }

    function updatePath() {
      const target = selected();
      name.parentElement.hidden = kind === 'rules' && !target.named;
      details.hidden = name.parentElement.hidden;
      const stem = name.value.trim();
      filename.textContent = result ? result.source : target.named && stem
        ? target.source.replace('{name}', () => stem) : target.source;
    }

    function chooseSource() {
      source.replaceChildren();
      // Codex reads the shared instructions unless the project has an override.
      // Show AGENTS.md first and label its shared scope during review.
      for (const item of targets) {
        if (item.agent === agent.value || (agent.value === 'Codex' && item.source === 'AGENTS.md')) {
          option(source, item.source);
        }
      }
      if (agent.value === 'Cursor' && kind === 'rules') source.value = '.cursor/rules/{name}.mdc';
      source.parentElement.hidden = source.options.length === 1;
      updatePath();
    }
    agent.onchange = chooseSource;
    source.onchange = updatePath;
    name.oninput = updatePath;
    chooseSource();

    function translate() {
      for (const bind of bindings) bind();
      title.textContent = t(result ? 'Review addition' : titles[kind]);
      scope.textContent = t(snapshot.scope === 'personal' ? 'Personal' : 'Project');
      if (result) {
        const label = result.agent === 'Shared' ? t('Shared') : result.agent;
        operation.textContent = label + ' · ' + t(result.created ? 'Create new file' : 'Update existing file');
      }
      error.textContent = failure ? failure() : '';
    }

    function render() {
      const reviewing = Boolean(result);
      fields.hidden = preview.hidden = reviewing;
      review.hidden = back.hidden = confirm.hidden = !reviewing;
      snippet.textContent = result?.snippet || '';
      updatePath();
      translate();
      body.scrollTop = 0;
      // Enter can open a preview, but confirming always needs a separate action.
      if (dialog.open) (reviewing ? back : details.hidden ? text : name).focus({preventScroll: true});
    }

    function clearError() {
      failure = null;
      error.textContent = '';
    }

    function setPending(value) {
      pending = value;
      dialog.setAttribute('aria-busy', String(value));
      fields.disabled = value;
      for (const node of actions.children) node.disabled = value;
    }

    function report(problem) {
      failure = problem.describe || (() => problem.message);
      error.textContent = failure();
      error.scrollIntoView({block: 'nearest'});
    }

    function payload() {
      const body = {action: 'preview', context: snapshot.addContext, kind, source: source.value};
      if (kind !== 'rules' || selected().named) body.name = name.value.trim();
      if (kind === 'mcp') {
        if (transport.value === 'url') body.url = url.value.trim();
        else {
          body.command = command.value.trim();
          body.args = args.value.split('\n').filter(line => line.length);
        }
      } else if (kind === 'extensions') body.enabled = enabled.checked;
      else body.text = text.value;
      return body;
    }

    async function leave(edit) {
      if (pending) return;
      clearError();
      if (result) {
        setPending(true);
        try {
          await requestJson(endpoint, {action: 'cancel', key: result.key});
        } catch (problem) {
          if (edit) failure = problem.describe || (() => problem.message);
        } finally {
          result = null;
          setPending(false);
        }
      }
      if (edit) render();
      else dialog.close();
    }

    async function apply() {
      if (pending || !result) return;
      clearError();
      setPending(true);
      try {
        const saved = await requestJson(endpoint, {action: 'apply', key: result.key});
        if (!saved.changed) throw new Error(t('Request failed.'));
      } catch (problem) {
        setPending(false);
        await leave(true);
        report(problem);
        return;
      }
      const added = result.name;
      result = null;
      dialog.close();
      $('filter').value = '';
      log(() => t('Entry added.'));
      await inspect(currentLocation(), () => t('Added {name}.', {name: added}));
    }

    form.oninput = clearError;
    form.onsubmit = async event => {
      event.preventDefault();
      if (pending || result) return;
      clearError();
      setPending(true);
      try {
        result = await requestJson(endpoint, payload());
      } catch (problem) {
        report(problem);
      } finally {
        setPending(false);
      }
      if (result) render();
    };
    dialog.oncancel = event => {
      event.preventDefault();
      leave(false);
    };
    dialog.onclose = () => {
      document.removeEventListener('languagechange', translate);
      dialog.remove();
    };
    document.addEventListener('languagechange', translate);
    document.body.append(dialog);
    render();
    (details.hidden ? text : name).autofocus = true;
    dialog.showModal();
  };
})();
