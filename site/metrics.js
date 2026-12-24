'use strict';

(() => {
  if (location.origin !== 'https://korolevevgo-hub.github.io' ||
      !['/AI-Tweaker/', '/AI-Tweaker/index.html'].includes(location.pathname)) return;

  const container = 'GTM-TXS6G9FB';
  const measurementId = 'G-6LPX85RT52';
  const consent = container + ':' + measurementId;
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

  // Only fixed event names and allowlisted categories enter the data layer.
  function capture(event, properties = {}) {
    if (!active) return;
    if (savedChoice() !== consent) return refresh();
    // The container initializes the Google tag once. Route only these actions
    // to the AI Tweaker stream, even if other destinations are added later.
    gtag('event', event, { send_to: measurementId, surface: 'website', ...properties });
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

  for (const [id, kind] of [['server', 'mcp'], ['extension', 'extension'], ['instruction', 'rule']]) {
    document.getElementById(id).addEventListener('change', () => capture('site_demo', { kind }));
  }
  // The download anchors appear only after GitHub confirms the release.
  const platforms = new Map([
    ['ai-tweaker-macos-arm64.dmg', 'macos-arm64'],
    ['ai-tweaker-macos-x86_64.dmg', 'macos-x86_64'],
    ['ai-tweaker-windows-x86_64.exe', 'windows-x86_64'],
    ['ai-tweaker-linux-x86_64.tar.gz', 'linux-x86_64']
  ]);
  for (const row of document.querySelectorAll('[data-asset]')) {
    const platform = platforms.get(row.dataset.asset);
    if (platform) row.addEventListener('click', event => {
      if (event.target.closest('a')) capture('site_download_click', { download_platform: platform });
    });
  }
  refresh();
})();
