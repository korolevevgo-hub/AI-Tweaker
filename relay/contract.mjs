// Exercise the real relay with events produced by the Python client, entirely offline.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import worker from './worker.mjs';

const env = {
  GA4_MEASUREMENT_ID: 'G-OFFLINE123',
  GA4_API_SECRET: 'test-only',
  EVENT_RATE_LIMIT: { limit: async () => ({ success: true }) }
};
const reports = JSON.parse(readFileSync(0, 'utf8'));
const forwarded = [];
globalThis.fetch = async (url, options) => {
  assert.equal(url.origin + url.pathname, 'https://www.google-analytics.com/mp/collect');
  forwarded.push(JSON.parse(options.body));
  return new Response(null, { status: 204 });
};
for (const report of reports) {
  const request = new Request('https://relay.example.org/v1/events', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(report)
  });
  const result = await worker.fetch(request, env);
  assert.equal(result.status, 204, report.event);
}
assert.equal(forwarded.length, reports.length);
for (const [index, packet] of forwarded.entries()) {
  const { event, params, session_id, client_id } = reports[index];
  assert.equal(packet.client_id, client_id);
  assert.deepEqual(packet.events, [{ name: event, params: { ...params, session_id, surface: 'desktop' } }]);
}
