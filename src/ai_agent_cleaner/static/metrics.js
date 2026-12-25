'use strict';

// Only the local server handles consent, identifiers and network delivery.
let updatingMetrics = false;
const emptyPreview = $('previewHint').textContent;

function renderMetrics({available, decided, enabled, destination, last_sent, preview}) {
  $('sharingOffer').hidden = $('keepSharingOff').hidden = !available || decided;
  $('sharingLabel').textContent = enabled ? 'Sharing on' : 'Local only';
  $('sharingState').textContent = enabled ? 'On' : 'Off';
  $('sharingDetails').hidden = !available;
  $('sharingDestination').textContent = available
    ? 'The AI Tweaker relay at ' + destination + ' forwards reports to Google Analytics 4. The relay sees your IP address during delivery and leaves it out of the reports.'
    : 'This build has no analytics destination. No reports will be sent.';
  $('sharingEffect').textContent = enabled
    ? 'Turning off sharing clears the local installation ID. A request in progress may finish. Earlier reports remain in Google Analytics.'
    : 'Turning on sharing sends the current snapshot if available. You can turn it off at any time.';
  $('sharingEffect').hidden = !available && !enabled;
  $('changeSharing').textContent = enabled ? 'Turn off sharing' : 'Turn on sharing';
  $('changeSharing').disabled = !available && !enabled;
  $('changeSharing').onclick = () => updateMetrics(!enabled);
  $('lastSent').hidden = !last_sent;
  $('lastSent').textContent = last_sent
    ? 'Relay accepted a report on ' + new Date(last_sent).toLocaleString() + '. Google Analytics processing is unconfirmed.'
    : '';

  $('previewDetails').hidden = !preview;
  $('previewFields').textContent = preview ? JSON.stringify(preview, null, 2) : '';
  if (preview) {
    const scope = preview.scope === 'personal' ? 'Personal' : 'Project';
    const count = (n, name, plural = name + 's') => n + ' ' + (n === 1 ? name : plural);
    const counts = [scope, count(preview.mcp_total, 'MCP entry', 'MCP entries'), count(preview.extensions_total, 'extension')];
    if (preview.scope === 'project') counts.push(count(preview.rules_total, 'rule'));
    $('previewHint').textContent = counts.join(' · ');
  } else {
    $('previewHint').textContent = emptyPreview;
  }
}

async function updateMetrics(enabled) {
  if (updatingMetrics) return;
  updatingMetrics = true;
  $('changeSharing').disabled = $('declineSharing').disabled = $('keepSharingOff').disabled = true;
  $('retrySharing').hidden = $('offerError').hidden = $('sharingError').hidden = true;
  try {
    const data = await requestJson('/api/metrics', enabled === undefined ? {} : {enabled});
    renderMetrics(data);
  } catch {
    $('sharingLabel').textContent = 'Check privacy';
    $('sharingState').textContent = 'Unknown';
    $('previewDetails').hidden = $('lastSent').hidden = $('sharingEffect').hidden = true;
    $('previewHint').textContent = 'Preview unavailable.';
    $('sharingError').textContent = enabled === undefined
      ? 'Could not read the sharing preference. Retry to check its status.'
      : 'Could not confirm your choice. Retry to check the saved preference.';
    $('sharingError').hidden = $('retrySharing').hidden = false;
    $('offerError').hidden = enabled !== false;
  } finally {
    updatingMetrics = false;
    $('declineSharing').disabled = $('keepSharingOff').disabled = false;
  }
}

$('reviewSharing').onclick = () => {
  go('privacy');
  $('pageTitle').focus();
};
$('declineSharing').onclick = $('keepSharingOff').onclick = () => updateMetrics(false);
$('retrySharing').onclick = () => updateMetrics();
updateMetrics();
