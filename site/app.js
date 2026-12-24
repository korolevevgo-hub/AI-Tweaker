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
if (!navigator.userAgentData?.mobile && !/Android|iPhone|iPad|iPod/.test(navigator.userAgent)) {
  const grid = document.querySelector('.download-grid');
  if (/^Win/.test(system)) grid.dataset.os = 'windows';
  if (/^Linux/.test(system) && !/arm|aarch/i.test(system)) grid.dataset.os = 'linux';
  if (/^Mac/.test(system) && navigator.maxTouchPoints < 2) grid.dataset.os = 'macos';
}
