'use strict';

(() => {
  if (location.origin !== 'https://korolevevgo-hub.github.io' ||
      !['/AI-Tweaker/', '/AI-Tweaker/index.html'].includes(location.pathname)) return;

  const container = 'GTM-TXS6G9FB';
  const measurementId = 'G-6LPX85RT52';
  // Consent for demo switches and downloads alone doesn't cover site-wide clicks.
  const consent = container + ':' + measurementId + ':clicks-v1';
  const storageKey = 'ai-tweaker.site-analytics.gtm.v1';
  const panel = document.getElementById('site-consent');
  const preferences = document.getElementById('site-preferences');
  const allow = document.getElementById('site-allow');
  const decline = document.getElementById('site-decline');
  let active = false;

  // Basic consent mode. This queue is local until the visitor opts in.
  const layer = window.dataLayer = window.dataLayer || [];
  function gtag() { layer.push(arguments); }
  const denied = {
    analytics_storage: 'denied', ad_storage: 'denied',
    ad_user_data: 'denied', ad_personalization: 'denied'
  };
  gtag('consent', 'default', denied);

  function savedChoice() {
    try { return history.state?.siteAnalyticsOff ? 'off' : localStorage.getItem(storageKey); }
    catch { return undefined; }
  }

  function start() {
    active = true;
    gtag('consent', 'update', { ...denied, analytics_storage: 'granted' });
    gtag('set', {
      page_location: location.origin + location.pathname, page_referrer: '',
      surface: 'website', allow_google_signals: false, allow_ad_personalization_signals: false
    });
    layer.push({ 'gtm.start': Date.now(), event: 'gtm.js' });
    const script = document.createElement('script');
    script.async = true;
    script.referrerPolicy = 'no-referrer';
    script.src = 'https://www.googletagmanager.com/gtm.js?id=' + container;
    document.head.appendChild(script);
  }

  function stop() {
    if (!active) return;
    active = false;
    gtag('consent', 'update', denied);
    // Removing a script element would leave its existing listeners running.
    location.reload();
  }

  function refresh() {
    const choice = savedChoice();
    const enabled = choice === consent;
    preferences.hidden = choice === undefined;
    preferences.textContent = enabled ? 'Site analytics on' : 'Site analytics off';
    decline.textContent = enabled ? 'Turn off' : 'Keep off';
    allow.textContent = enabled ? 'Keep on' : 'Allow';
    panel.hidden = preferences.hidden || enabled || choice === 'off';
    if (!enabled) stop();
    else if (!active) start();
  }

  function choose(value) {
    try {
      localStorage.setItem(storageKey, value);
      if (history.state?.siteAnalyticsOff) history.replaceState({ ...history.state, siteAnalyticsOff: false }, '');
    } catch {
      // Revoke in this tab even if a stale grant is now read-only on disk.
      try { localStorage.removeItem(storageKey); } catch {}
      try { history.replaceState({ ...history.state, siteAnalyticsOff: true }, ''); } catch {}
      panel.hidden = true;
      preferences.textContent = 'Site analytics off for this page';
      stop();
      return;
    }
    refresh();
  }

  preferences.addEventListener('click', () => {
    panel.hidden = false;
    panel.focus();
  });
  allow.addEventListener('click', () => choose(consent));
  decline.addEventListener('click', () => choose('off'));
  window.addEventListener('storage', event => {
    if (event.key === storageKey || event.key === null) refresh();
  });
  window.addEventListener('pageshow', refresh);

  // Never send arbitrary DOM text, attributes, URLs or cursor positions.
  const targets = new Map([
    ['header', ['brand', 'desktop', 'plugins', 'github']],
    ['hero', ['try_demo', 'open_screenshot', 'first_launch', 'downloads']],
    ['demo', ['mcp', 'extension', 'rule', 'undo', 'preview']],
    ['support', ['codex', 'claude_code', 'antigravity', 'gemini_cli', 'cursor', 'vscode', 'cleanup', 'features']],
    ['platforms', ['release_notes', 'source_code', 'first_launch', 'launch_macos', 'launch_windows',
      'launch_linux', 'guide_macos', 'guide_windows', 'guide_linux', 'build_macos',
      'mac_download', 'homebrew', 'copy_brew', 'tap_guide']],
    ['plugins', ['choose_plugin', 'try_demo', 'keep_debug', 'client_picker', 'client_guide',
      'source_guide', 'close_panel', 'plugin_setup', 'skills', 'plugin_privacy',
      'first_report', 'copy_report', 'copy_plugin', 'setup_method',
      'homebrew', 'copy_brew', 'copy_config', 'copy_path', 'tap_guide']],
    ['faq', ['project_personal', 'undo_change', 'recovery_privacy', 'check_updates', 'paused_rule',
      'server_execution', 'privacy_faq']],
    ['footer', ['brand', 'back_to_top']],
    ['screenshot', ['close_button', 'image']]
  ]);
  const kinds = new Map([
    ['a', 'link'], ['button', 'button'], ['input', 'switch'], ['summary', 'disclosure']
  ]);
  const platforms = new Map([
    ['ai-tweaker-macos-arm64.dmg', 'macos-arm64'],
    ['ai-tweaker-macos-x86_64.dmg', 'macos-x86_64'],
    ['ai-tweaker-windows-x86_64.exe', 'windows-x86_64'],
    ['ai-tweaker-linux-x86_64.tar.gz', 'linux-x86_64']
  ]);

  function recordClick(event) {
    if (!active || !event.isTrusted) return;
    if (savedChoice() !== consent) return refresh();
    const node = event.target;
    if (!node?.closest || node.closest('#site-consent, #site-preferences')) return;
    const primary = event.button === 0;
    if ((event.type === 'click') !== primary) return;

    // A primary click on a label also clicks its input. Count the input once,
    // when the browser has already updated its checked state.
    const label = node.closest('label');
    if (primary && label?.control && label.control !== node) return;
    const control = node.closest('a, button, input, summary') || label?.control;
    const section = node.closest('[data-click-section]')?.dataset.clickSection;
    const target = node.closest('[data-click]')?.dataset.click;
    const properties = {
      send_to: measurementId,
      surface: 'website',
      click_section: targets.has(section) ? section : 'page',
      click_target: targets.get(section)?.includes(target) ? target : 'content',
      click_kind: kinds.get(control?.localName) || 'content',
      click_button: ['primary', 'middle', 'secondary'][event.button] || 'other'
    };

    if (primary && properties.click_kind === 'switch') {
      properties.click_state = control.checked ? 'on' : 'off';
    } else if (primary && properties.click_kind === 'disclosure') {
      // The default action toggles <details> after the click handler returns.
      properties.click_state = control.closest('details')?.open ? 'close' : 'open';
    }
    if (node.id === 'screenshot') properties.click_target = 'backdrop';
    if (section === 'platforms' && properties.click_kind === 'link') {
      const platform = platforms.get(control.dataset?.asset);
      if (platform) {
        properties.click_target = 'download';
        properties.download_platform = platform;
      }
    }
    gtag('event', 'site_click', properties);
  }

  document.addEventListener('click', recordClick, { capture: true, passive: true });
  document.addEventListener('auxclick', recordClick, { capture: true, passive: true });
  refresh();
})();
