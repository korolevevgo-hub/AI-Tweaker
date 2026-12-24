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

// Local previews work offline. On Pages, only link to an anonymously accessible,
// stable release of the displayed version with all four verified asset names.
async function enableDownloads() {
  if (location.hostname !== 'korolevevgo-hub.github.io') return;
  const repo = 'korolevevgo-hub/ai-agent-cleaner';
  const tag = byId('version').querySelector('span').textContent;
  const response = await fetch('https://api.github.com/repos/' + repo + '/releases/tags/' + tag, {
    credentials: 'omit', referrerPolicy: 'no-referrer'
  });
  if (!response.ok) return;
  const release = await response.json();
  if (release.draft || release.prerelease || release.tag_name !== tag || !release.published_at) return;
  const rows = [...document.querySelectorAll('[data-asset]')];
  const base = 'https://github.com/' + repo + '/releases/download/' + tag + '/';
  const available = name => release.assets.some(asset =>
    asset.name === name && asset.state === 'uploaded' && asset.size > 0 && asset.browser_download_url === base + name
  );
  if (!rows.every(row => available(row.dataset.asset) && available(row.dataset.asset + '.sha256'))) return;
  for (const row of rows) {
    const format = row.querySelector('strong');
    const link = document.createElement('a');
    link.href = base + row.dataset.asset;
    link.textContent = 'Download ' + format.textContent;
    link.setAttribute('aria-label', 'Download ' + row.dataset.asset);
    format.replaceWith(link);
  }
  byId('version').firstChild.textContent = 'Desktop app ';
  byId('platform-link').firstChild.textContent = 'Downloads';
  const details = document.createElement('a');
  details.href = 'https://github.com/' + repo + '/releases/tag/' + tag;
  details.textContent = 'Release notes and SHA-256 checksums';
  byId('release-status').replaceChildren('AI Tweaker ' + tag + ' is available. ', details);
}
enableDownloads().catch(() => {
  // A network error or rate limit must never create speculative download links.
});
