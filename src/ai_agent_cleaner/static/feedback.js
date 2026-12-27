'use strict';

(() => {
  const repository = 'https://github.com/korolevevgo-hub/AI-Tweaker';
  const issues = repository + '/issues/new';
  const security = repository + '/security/advisories/new';

  // Block likely credentials, private paths and contact details before a report
  // can be copied or saved. Never silently change what the author wrote.
  const sensitive = [
    /(?:^|[\s"'`=:([{])(?:~?[\\/]|[a-z]:[\\/]|%userprofile%|\$home\b)/i,
    /\b(?:file|https?|ssh):\/\/|[^\s@]+@[^\s@]+\.[^\s@]+/i,
    /(?:password|passwd|pwd|secret|token|authorization|api[-_ ]?key|private[-_ ]?key)["']?\s*(?:[:=]|\bis\s+)|\bbearer\s+\S|-----BEGIN .*PRIVATE KEY/i,
    /(?:\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-|AKIA|AIza)|eyJ[a-z0-9_-]+\.)[a-z0-9_-]{6,}|[a-z0-9_+-]{36,}/i,
  ];

  function button(label, handler, className) {
    const node = element('button', label, className);
    node.type = 'button';
    node.onclick = handler;
    return node;
  }

  function link(label, destination) {
    const node = element('a', label);
    node.target = '_blank';
    node.rel = 'noopener noreferrer';
    node.href = destination;
    node.append(icon('external'));
    return node;
  }

  function field(label, control) {
    const node = element('label', undefined, 'feedback-field');
    node.append(label, control);
    return node;
  }

  function openFeedback() {
    const dialog = element('dialog');
    dialog.id = 'feedbackDialog';
    dialog.setAttribute('aria-labelledby', 'feedbackTitle');
    const header = element('div', undefined, 'feedback-heading');
    const title = element('h2', t('Feedback'));
    title.id = 'feedbackTitle';
    const close = button('×', () => dialog.close(), 'feedback-close');
    close.setAttribute('aria-label', t('Close feedback'));
    header.append(title, close);

    const editor = element('div', undefined, 'feedback-body');
    const kind = element('div', undefined, 'segmented');
    kind.setAttribute('role', 'group');
    kind.setAttribute('aria-label', t('Feedback type'));
    const bug = button(t('Report a bug'), () => selectKind(false));
    const idea = button(t('Suggest a feature'), () => selectKind(true));
    kind.append(bug, idea);
    const category = element('select');
    const active = document.querySelector('nav [data-view][aria-current]')?.dataset.view;
    const areas = {overview: 'General', doctor: 'MCP Doctor', profiles: 'Profiles', sync: 'Sync', usage: 'Usage', mcp: 'MCP servers', extensions: 'Extensions', rules: 'Project rules',
      permissions: 'Permissions', audit: 'Security audit', cleanup: 'Cleanup', activity: 'Activity', privacy: 'Privacy'};
    for (const [view, name] of Object.entries(areas)) {
      category.append(new Option(t(name), name, false, active === view));
    }
    const description = element('textarea');
    const expected = element('textarea');
    for (const area of [description, expected]) {
      area.maxLength = 2000;
      area.spellcheck = false;
      area.autocomplete = 'off';
    }
    description.rows = 3;
    expected.rows = 2;
    const details = field(t('What happened?'), description);
    const outcome = field(t('What did you expect? (optional)'), expected);
    function selectKind(feature) {
      bug.setAttribute('aria-pressed', String(!feature));
      idea.setAttribute('aria-pressed', String(feature));
      details.firstChild.textContent = feature ? t('What would you like to do?') : t('What happened?');
      description.placeholder = feature ? t('Describe your suggestion.') : t('Include the steps to reproduce it.');
      outcome.firstChild.textContent = feature ? t('How would this help? (optional)') : t('What did you expect? (optional)');
    }
    selectKind(false);

    const include = element('input');
    include.type = 'checkbox';
    include.checked = true;
    const version = document.querySelector('.local small').textContent.trim();
    const os = /Windows/.test(navigator.userAgent) ? 'Windows'
      : /Macintosh/.test(navigator.userAgent) ? 'macOS'
      : /Linux/.test(navigator.userAgent) ? 'Linux' : 'Other';
    const context = 'AI Tweaker ' + version + ' · ' + os;
    const checkbox = element('label', undefined, 'feedback-context');
    checkbox.append(include, t('Include AI Tweaker {version} · {os}', {version, os: os === 'Other' ? t('Other') : os}));
    const guidance = element('p', t('Leave out names, private paths, secrets and logs.'));
    const privateHelp = element('details');
    privateHelp.append(element('summary', t('Reporting a vulnerability?')),
      element('p', t('Keep details private. If private reporting is unavailable, ask for a private contact in a public issue without describing the vulnerability.')),
      link(t('Report privately on GitHub'), security));
    const status = element('p', undefined, 'feedback-status');
    status.setAttribute('role', 'status');
    const preview = element('div', undefined, 'feedback-body');
    const markdown = element('textarea');
    markdown.readOnly = true;
    markdown.spellcheck = false;
    markdown.rows = 10;
    markdown.setAttribute('aria-label', t('Markdown preview'));

    function showPreview() {
      if (!description.value.trim()) {
        status.textContent = t('Add a description before previewing.');
        description.focus();
        return;
      }
      for (const area of [description, expected]) {
        if (sensitive.some(pattern => pattern.test(area.value))) {
          status.textContent = t('Remove possible credentials, paths, links or email addresses before sharing.');
          area.focus();
          return;
        }
      }
      // Indent free text as Markdown code so links, HTML and mentions remain inert.
      const quote = value => value.trim().replace(/^/gm, '    ');
      const feature = idea.getAttribute('aria-pressed') === 'true';
      // Keep the export format stable for the local validator and issue triage.
      const lines = [
        '# AI Tweaker · ' + (feature ? 'Feature request' : 'Bug report'),
        category.value,
        include.checked ? context : '',
        feature ? '## Suggestion' : '## What happened',
        quote(description.value)
      ];
      if (expected.value.trim()) {
        lines.push(feature ? '## Benefit' : '## Expected behavior', quote(expected.value));
      }
      markdown.value = lines.filter(Boolean).join('\n\n') + '\n';
      status.textContent = '';
      title.textContent = t('Review feedback');
      editor.hidden = true;
      preview.hidden = false;
      markdown.focus();
      dialog.scrollTop = 0;
    }

    async function copyReport() {
      try {
        await navigator.clipboard.writeText(markdown.value);
        status.textContent = t('Copied to the clipboard.');
      } catch {
        markdown.focus();
        markdown.select();
        status.textContent = t('Text selected. Use your system copy shortcut.');
      }
    }

    async function saveReport() {
      save.disabled = true;
      try {
        if (window.pywebview || !$('browse').hidden) {
          const result = await requestJson('/api/feedback/save', {markdown: markdown.value});
          status.textContent = result.saved ? t('Saved on this device.') : t('Save canceled.');
        } else {
          const download = element('a');
          download.href = URL.createObjectURL(new Blob([markdown.value], {type: 'text/markdown;charset=utf-8'}));
          download.download = 'AI-Tweaker-feedback.md';
          download.click();
          setTimeout(() => URL.revokeObjectURL(download.href), 30000);
          status.textContent = t('Check your browser downloads.');
        }
      } catch {
        status.textContent = t('Could not save. Try a new .md filename in a private folder or copy the text.');
      } finally {
        save.disabled = false;
      }
    }

    const editActions = element('div', undefined, 'feedback-actions');
    editActions.append(button(t('Cancel'), () => dialog.close()), button(t('Preview report'), showPreview, 'primary'));
    editor.append(kind, field(t('Area'), category), details, outcome, checkbox, guidance, privateHelp, editActions);
    const actions = element('div', undefined, 'feedback-actions');
    const save = button(t('Save Markdown'), saveReport);
    actions.append(button(t('Edit'), () => {
      preview.hidden = true;
      editor.hidden = false;
      title.textContent = t('Feedback');
      status.textContent = '';
      description.focus();
    }), save, button(t('Copy'), copyReport), link(t('Open GitHub'), issues));
    preview.append(element('p', t('Report headings are in English. Your text stays in the language you wrote it in.')),
      element('p', t('GitHub issues are public. Check this draft, then copy and paste it into a new issue. The app never submits it for you.')), markdown, actions);
    preview.hidden = true;
    dialog.append(header, editor, preview, status);
    dialog.onclose = () => dialog.remove();
    document.body.append(dialog);
    dialog.showModal();
    description.focus();
  }

  $('feedback').onclick = openFeedback;
})();
