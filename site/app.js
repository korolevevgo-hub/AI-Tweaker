'use strict';

const byId = id => document.getElementById(id);
const screenshot = byId('screenshot');
byId('open-shot').addEventListener('click', event => {
  if (!screenshot.showModal || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  screenshot.showModal();
});
screenshot.addEventListener('click', event => {
  if (event.target === screenshot) screenshot.close();
});

const example = {
  server: {
    file: '.codex/config.toml',
    value: on => '[mcp_servers.docs]\nenabled = ' + on
  },
  extension: {
    file: '.claude/settings.json',
    value: on => '"enabledPlugins": {\n  "review@sample": ' + on + ' }'
  },
  instruction: {
    file: 'Project folder',
    value: on => on ? 'AGENTS.md\nRule available' : 'AGENTS.md.ai-tweaker-off\nRule paused'
  }
};
let lastSwitch;
function describe(input) {
  const change = example[input.id];
  byId('file').textContent = change.file;
  byId('change').textContent = change.value(input.checked);
}
for (const name of Object.keys(example)) {
  const input = byId(name);
  input.checked = input.defaultChecked;
  input.addEventListener('change', () => {
    lastSwitch = input;
    byId('undo-demo').disabled = false;
    describe(input);
  });
}
byId('undo-demo').addEventListener('click', () => {
  if (!lastSwitch) return;
  lastSwitch.checked = !lastSwitch.checked;
  describe(lastSwitch);
  lastSwitch.focus();
  lastSwitch = null;
  byId('undo-demo').disabled = true;
});

// Static links work without JavaScript or a release API request.
// Emphasize the OS locally. A Mac browser may hide the actual processor.
const system = navigator.userAgentData?.platform || navigator.platform || '';
const picker = byId('platforms');
if (!navigator.userAgentData?.mobile && !/Android|iPhone|iPad|iPod/.test(navigator.userAgent)) {
  if (/^Win/i.test(system)) picker.dataset.os = 'windows';
  if (/^Linux/i.test(system) && !/arm|aarch/i.test(system)) picker.dataset.os = 'linux';
  if (/^Mac/i.test(system) && navigator.maxTouchPoints < 2) picker.dataset.os = 'macos';
}

const keepDebug = byId('keep-debug');
function updatePreview() {
  byId('preview-size').textContent = (keepDebug.checked ? 477 : 496) + ' MiB in preview';
}
keepDebug.addEventListener('change', updatePreview);
updatePreview();

// Only fixed options from the page supply command arguments, never URL parameters.
const pluginClient = byId('plugin-client');
function updatePluginGuide() {
  const option = pluginClient.selectedOptions[0];
  byId('plugin-guide').hash = option.dataset.guide;
  byId('plugin-format').textContent = option.dataset.note;
  byId('plugin-target').textContent = option.dataset.target;
  document.querySelector('[data-click="copy_plugin"]').textContent = 'Copy';
  document.querySelector('.brew-link').hidden = option.dataset.guide === 'offline-report';
}
pluginClient.addEventListener('change', updatePluginGuide);
updatePluginGuide();

// Choose once across both panels. A command can target a different computer.
for (const group of document.querySelectorAll('.setup-modes')) {
  group.append(byId('setup-methods').content.cloneNode(true));
}
const setupMethods = document.querySelectorAll('.setup-modes button');
function selectSetupMethod(selected) {
  for (const button of setupMethods) {
    button.setAttribute('aria-pressed', String(button.dataset.method === selected.method));
  }
  const note = {
    shell: 'Terminal · No Node.js or Python required',
    windows: 'PowerShell · No Node.js or Python required',
    npx: 'Node.js 22+ · npm · tar'
  }[selected.method];
  for (const code of document.querySelectorAll('.terminal code span')) code.textContent = selected.launcher;
  for (const label of document.querySelectorAll('.requirements span')) label.textContent = note;
  for (const copy of document.querySelectorAll('.terminal button[data-click^="copy_"]')) copy.textContent = 'Copy';
}
for (const button of setupMethods) {
  button.addEventListener('click', () => selectSetupMethod(button.dataset));
}
const initialMethod = picker.dataset.os === 'windows' ? 'windows' : 'shell';
selectSetupMethod(document.querySelector('[data-method="' + initialMethod + '"]').dataset);

// Only copy the command the visitor can see. Keep it selectable in offline previews.
for (const button of document.querySelectorAll('button[data-click^="copy_"]')) {
  const command = byId(button.getAttribute('aria-describedby'));
  let reset;
  button.addEventListener('click', async () => {
    const text = command.textContent;
    try {
      await navigator.clipboard.writeText(text);
      if (text !== command.textContent) return;
      button.textContent = 'Copied';
    } catch {
      if (text !== command.textContent) return;
      window.getSelection()?.selectAllChildren(command);
      button.textContent = 'Copy manually';
    }
    clearTimeout(reset);
    reset = setTimeout(() => { button.textContent = 'Copy'; }, 3000);
  });
}

// The fragment is the shareable state of the page, including first-launch links.
function showSection() {
  const target = byId(location.hash.slice(1));
  const surface = target?.closest('[data-surface]') || document.querySelector('[data-surface]');
  const info = target?.closest('[data-info]');
  let preview = target?.closest('[data-preview]');
  if (info?.matches('#first-launch, #build-macos')) preview = picker;
  preview ||= surface.querySelector('[data-preview]');

  for (const section of document.querySelectorAll('[data-surface], [data-preview], [data-info]')) {
    section.hidden = section !== surface && section !== preview && section !== info;
  }
  for (const link of document.querySelectorAll('.modes a')) {
    if (link.hash === '#' + surface.id) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  const macMethod = target?.closest('#homebrew') || byId('mac-download');
  for (const link of document.querySelectorAll('.mac-method a')) {
    const panel = byId(link.hash.slice(1));
    panel.hidden = panel !== macMethod;
    if (panel.hidden) link.removeAttribute('aria-current');
    else link.setAttribute('aria-current', 'true');
  }
  byId('back-to-top').hash = surface.id;
  for (const link of surface.querySelectorAll('[aria-controls]')) {
    const panel = byId(link.getAttribute('aria-controls'));
    link.setAttribute('aria-expanded', String(!panel.hidden));
  }
  if (target?.matches('details[name="launch"]')) target.open = true;
  if (target?.id === 'first-launch' && picker.dataset.os && !target.querySelector('details[open]')) {
    byId('launch-' + picker.dataset.os).open = true;
  }

  if (info) {
    info.focus({ preventScroll: true });
    info.scrollIntoView();
  } else if (target === preview || target?.matches('#homebrew, #mac-download')) {
    if (target === preview) preview.focus({ preventScroll: true });
    preview.scrollIntoView({ block: 'nearest' });
  } else if (surface === target || target === document.body) {
    window.scrollTo(0, 0);
  }
}

// Without JavaScript, the same links lead to ordinary sections in document order.
document.documentElement.classList.add('enhanced');
document.addEventListener('click', event => {
  if (event.defaultPrevented || event.button || event.ctrlKey || event.metaKey ||
      event.shiftKey || event.altKey) return;
  const link = event.target.closest('a[href^="#"]');
  if (!link || !byId(link.hash.slice(1))) return;
  event.preventDefault();
  const collapse = link.matches('.explore a[aria-expanded="true"]');
  const hash = collapse ? '#' + link.closest('[data-surface]').id : link.hash;
  if (location.hash !== hash) {
    try { history.pushState(history.state, '', hash); }
    catch { location.hash = hash; }
  }
  showSection();
  if (link.hash === '#plugin-picker' && !link.matches('.close')) {
    pluginClient.focus();
    // Some browsers only allow opening the native menu from the select itself.
    try { pluginClient.showPicker?.(); } catch { /* Leave the select focused. */ }
  }
  if (link.matches('.close')) {
    const panel = link.closest('[data-preview]');
    const opener = document.querySelector('[aria-controls="' + panel.id + '"]');
    (opener.hidden ? pluginClient : opener).focus({ preventScroll: true });
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && !screenshot.open && event.target !== pluginClient) {
    document.querySelector('[data-preview]:not([hidden]) .close')?.click();
  }
});
window.addEventListener('hashchange', showSection);
showSection();
// On a fresh deep link, native fragment scrolling can skip the checksum instructions.
if (location.hash) window.addEventListener('load', () => requestAnimationFrame(showSection), { once: true });
