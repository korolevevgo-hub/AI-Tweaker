// Single-purpose GA4 relay. Never proxy client headers, raw input, or responses.
const BODY_LIMIT = 4096;
const BASE = ['app_version', 'os', 'arch'];
const MCP = ['mcp_codex', 'mcp_gemini', 'mcp_cursor', 'mcp_vscode', 'mcp_shared'];
const COUNTS = [
  ...MCP, 'mcp_total', 'mcp_disabled', 'mcp_unknown', 'extensions_total',
  'extensions_disabled', 'rules_total', 'rules_disabled', 'agents_count'
];

function reply(status) {
  return new Response(null, { status, headers: { 'Cache-Control': 'no-store' } });
}

function only(value, keys) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
}

function count(value, maximum = 1_000_000) {
  return Number.isSafeInteger(value) && value >= 0 && value <= maximum;
}

function inventory(p) {
  const hasClaude = Object.hasOwn(p, 'mcp_claude');
  if (!only(p, [...BASE, 'scope', ...COUNTS, ...(hasClaude ? ['mcp_claude'] : [])])) return false;
  const claude = hasClaude ? p.mcp_claude : 0;
  if (hasClaude && (p.scope !== 'personal' || !count(claude) || !claude || !p.agents_count)) return false;
  if (!COUNTS.every(key => count(p[key])) || p.agents_count > 7 ||
      p.extensions_disabled > p.extensions_total || p.rules_disabled > p.rules_total ||
      MCP.reduce((total, key) => total + p[key], claude) !== p.mcp_total) return false;
  if (p.scope === 'personal' && (p.rules_total || p.mcp_vscode || p.mcp_shared || p.agents_count > 4)) {
    return false;
  }
  // Read-only entries are unknown. Gemini entries are either excluded or unknown.
  const readOnly = p.mcp_cursor + p.mcp_vscode + p.mcp_shared + claude;
  const classified = p.mcp_disabled + p.mcp_unknown;
  return p.mcp_unknown >= readOnly && p.mcp_unknown <= readOnly + p.mcp_gemini &&
    classified >= readOnly + p.mcp_gemini && classified <= p.mcp_total;
}

function valid(data) {
  if (!only(data, ['client_id', 'session_id', 'event', 'params']) ||
      typeof data.client_id !== 'string' || !/^\d{10}\.\d{10}$/.test(data.client_id) ||
      !count(data.session_id, 9_999_999_999) || data.session_id === 0) return false;
  const p = data.params;
  if (typeof p?.app_version !== 'string' || !/^(?:0|[1-9]\d{0,3})(?:\.(?:0|[1-9]\d{0,3})){2}(?:rc[1-9]\d?)?$/.test(p.app_version) ||
      !['macos', 'windows', 'linux', 'other'].includes(p.os) ||
      !['arm64', 'x86_64', 'other'].includes(p.arch)) return false;
  const scoped = p.scope === 'personal' || p.scope === 'project';
  switch (data.event) {
    case 'app_active':
      return only(p, BASE);
    case 'inventory_snapshot':
      return scoped && inventory(p);
    case 'setting_changed':
    case 'setting_undone':
      return scoped && only(p, [...BASE, 'scope', 'kind']) && ['mcp', 'extensions', 'rules'].includes(p.kind);
    case 'cleanup_completed':
      return only(p, [...BASE, 'items_moved', 'estimated_mib']) && count(p.items_moved) && count(p.estimated_mib, 2_147_483_647);
    case 'operation_failed':
      return only(p, [...BASE, 'reason']) && ['inspection', 'conflict', 'cleanup'].includes(p.reason);
    default:
      return false;
  }
}

async function read(request) {
  // The declared length may be missing or wrong. Bound the streamed bytes too.
  if (Number(request.headers.get('Content-Length')) > BODY_LIMIT) return 413;
  if (!request.body) return 400;
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let text = '';
  let size = 0;
  try {
    for await (const chunk of request.body) {
      size += chunk.byteLength;
      if (size > BODY_LIMIT) return 413;
      text += decoder.decode(chunk, { stream: true });
    }
    text += decoder.decode();
    const data = JSON.parse(text);
    if (!valid(data)) return 400;
    // No accepted key or string value contains a colon. Extra separators reveal
    // duplicate fields that JSON.parse would otherwise silently overwrite.
    if (text.split(':').length - 1 !== 4 + Object.keys(data.params).length) return 400;
    return data;
  } catch {
    return 400;
  }
}

async function forward(data, env) {
  const url = new URL('https://www.google-analytics.com/mp/collect');
  url.searchParams.set('measurement_id', env.GA4_MEASUREMENT_ID);
  url.searchParams.set('api_secret', env.GA4_API_SECRET);
  const message = {
    client_id: data.client_id,
    consent: { ad_user_data: 'DENIED', ad_personalization: 'DENIED' },
    events: [{
      name: data.event,
      params: { ...data.params, surface: 'desktop', session_id: data.session_id }
    }]
  };
  try {
    const result = await fetch(url, {
      method: 'POST', redirect: 'error', signal: AbortSignal.timeout(3000),
      // Cloudflare can add a visitor IP to off-zone subrequests by default.
      headers: { 'Content-Type': 'application/json', 'CF-Connecting-IP': '0.0.0.0' },
      body: JSON.stringify(message)
    });
    await result.body?.cancel();
    return reply(result.ok ? 204 : 502);
  } catch {
    // An upstream error can contain the secret-bearing URL. Never log or return it.
    return reply(502);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.protocol !== 'https:') return reply(400);
    if (url.pathname !== '/v1/events' || url.search) return reply(404);
    if (request.method !== 'POST') return reply(405);
    if (request.headers.has('Origin')) return reply(403);
    if (!/^application\/json(?:\s*;\s*charset=utf-8)?$/i.test(request.headers.get('Content-Type')) ||
        request.headers.has('Content-Encoding')) return reply(415);
    if (typeof env.GA4_MEASUREMENT_ID !== 'string' || !/^G-[A-Z0-9]{1,32}$/.test(env.GA4_MEASUREMENT_ID) ||
        typeof env.GA4_API_SECRET !== 'string' || !/^[!-~]{1,256}$/.test(env.GA4_API_SECRET)) return reply(503);
    try {
      // Cloudflare supplies this header. Use it only for the edge rate limit.
      const key = request.headers.get('CF-Connecting-IP') || 'unknown';
      const result = await env.EVENT_RATE_LIMIT.limit({ key });
      if (result.success !== true) return reply(429);
    } catch {
      return reply(503);
    }
    const data = await read(request);
    return typeof data === 'number' ? reply(data) : forward(data, env);
  }
};
