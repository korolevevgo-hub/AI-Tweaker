'use strict';

// Only the local server handles consent, identifiers and network delivery.
let updatingMetrics = false;
let metricsState;

function renderMetrics({available, decided, enabled, destination, last_sent, preview}) {
  $('sharingOffer').hidden = $('keepSharingOff').hidden = !available || decided;
  $('sharingLabel').textContent = enabled ? t('Sharing on') : t('Local only');
  $('sharingState').textContent = enabled ? t('On') : t('Off');
  $('sharingDetails').hidden = !available;
  $('sharingDestination').textContent = available
    ? t('The AI Tweaker relay at {destination} forwards reports to Google Analytics 4. The relay sees your IP address during delivery and leaves it out of the reports.', {destination})
    : t('This build has no analytics destination. No reports will be sent.');
  $('sharingEffect').textContent = enabled
    ? t('Turning off sharing clears the local installation ID. A request in progress may finish. Earlier reports remain in Google Analytics.')
    : t('Turning on sharing sends the current snapshot if available. You can turn it off at any time.');
  $('sharingEffect').hidden = !available && !enabled;
  $('changeSharing').hidden = false;
  $('changeSharing').textContent = enabled ? t('Turn off sharing') : t('Turn on sharing');
  $('changeSharing').disabled = !available && !enabled;
  $('changeSharing').onclick = () => updateMetrics(!enabled);
  $('lastSent').hidden = !last_sent;
  $('lastSent').textContent = last_sent
    ? t('Relay accepted a report on {date}. Google Analytics processing is unconfirmed.',
      {date: new Date(last_sent).toLocaleString(document.documentElement.lang)})
    : '';

  $('previewDetails').hidden = !preview;
  $('previewFields').textContent = preview ? JSON.stringify(preview, null, 2) : '';
  if (preview) {
    const scope = preview.scope === 'personal' ? t('Personal') : t('Project');
    const count = (label, n) => label + ' (' + n.toLocaleString(document.documentElement.lang) + ')';
    const counts = [scope, count(t('MCP entries'), preview.mcp_total), count(t('Extensions'), preview.extensions_total)];
    if (preview.scope === 'project') counts.push(count(t('Project rules'), preview.rules_total));
    $('previewHint').textContent = counts.join(' · ');
  } else {
    $('previewHint').textContent = t('Open Personal settings or a project to preview counts here. Incomplete inspections are skipped.');
  }
}

function renderMetricsError(enabled) {
  $('sharingLabel').textContent = t('Check privacy');
  $('sharingState').textContent = t('Unknown');
  $('sharingDestination').textContent = '';
  $('changeSharing').hidden = true;
  $('previewDetails').hidden = $('lastSent').hidden = $('sharingEffect').hidden = true;
  $('previewHint').textContent = t('Preview unavailable.');
  $('sharingError').textContent = enabled === undefined
    ? t('Could not read the sharing preference. Retry to check its status.')
    : t('Could not confirm your choice. Retry to check the saved preference.');
  $('sharingError').hidden = $('retrySharing').hidden = false;
  $('offerError').hidden = enabled !== false;
}

async function updateMetrics(enabled) {
  if (updatingMetrics) return;
  updatingMetrics = true;
  $('changeSharing').disabled = $('declineSharing').disabled = $('keepSharingOff').disabled = true;
  $('retrySharing').hidden = $('offerError').hidden = $('sharingError').hidden = true;
  try {
    const data = await requestJson('/api/metrics', enabled === undefined ? {} : {enabled});
    metricsState = {data};
    renderMetrics(data);
  } catch {
    metricsState = {failed: true, enabled};
    renderMetricsError(enabled);
  } finally {
    updatingMetrics = false;
    $('declineSharing').disabled = $('keepSharingOff').disabled = false;
  }
}

// A language change never reads or alters consent, or sends a new event.
document.addEventListener('languagechange', () => {
  if (!metricsState || updatingMetrics) return;
  if (metricsState.failed) renderMetricsError(metricsState.enabled);
  else renderMetrics(metricsState.data);
});
$('reviewSharing').onclick = () => {
  go('privacy');
  $('pageTitle').focus();
};
$('declineSharing').onclick = $('keepSharingOff').onclick = () => updateMetrics(false);
$('retrySharing').onclick = () => updateMetrics();
updateMetrics();
