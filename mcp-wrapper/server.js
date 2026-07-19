const http = require('http');
const fs = require('node:fs');
const crypto = require('node:crypto');

const PORT = Number(process.env.PORT || 8788);
const API_URL = (
  process.env.SECONDBRAIN_API_URL ||
  process.env.SUPERMEMORY_API_URL ||
  'http://secondbrain-api:6767'
).replace(/\/$/, '');
const API_KEY = process.env.SECONDBRAIN_API_KEY || process.env.SUPERMEMORY_API_KEY || '';
const TOKEN = process.env.MCP_BEARER_TOKEN || process.env.SECONDBRAIN_MCP_TOKEN || '';
const SCOPE_PREFIX = '[[memory_scope:';
const SCOPE_SUFFIX = ']]';
const SESSION_SUMMARY_SCHEMA = 'session_summary.v1';
const SESSION_INGEST_SCHEMA = 'session_ingest.v1';
const MAX_SESSION_MARKDOWN_CHARS = 50000;

const secondbrainTools = [
  { name: 'secondbrain_recall', description: 'Search SecondBrain private memories.', inputSchema: { type: 'object', properties: { query: { type: 'string' }, scope: { type: 'string' } }, required: ['query'] } },
  { name: 'secondbrain_save', description: 'Save a private memory to SecondBrain.', inputSchema: { type: 'object', properties: { content: { type: 'string' }, scope: { type: 'string' } }, required: ['content'] } },
  { name: 'secondbrain_session_save', description: 'Save a user-approved Markdown session summary; SecondBrain normalizes it for daily learning.', inputSchema: { type: 'object', properties: { content_markdown: { type: 'string' }, scope: { type: 'string' }, scopes: { type: 'array', items: { type: 'string' } }, session_id: { type: 'string' }, agent: { type: 'string' } }, required: ['content_markdown'] } },
  { name: 'secondbrain_forget', description: 'Delete or invalidate a SecondBrain memory.', inputSchema: { type: 'object', properties: { id: { type: 'string' }, content_or_id: { type: 'string' }, scope: { type: 'string' } } } },
  { name: 'secondbrain_profile', description: 'Get the compiled SecondBrain user profile and wrapper capabilities.', inputSchema: { type: 'object', properties: { scope: { type: 'string' } } } },
  { name: 'secondbrain_document_search', description: 'Search uploaded SecondBrain documents.', inputSchema: { type: 'object', properties: { query: { type: 'string' }, containerTag: { type: 'string' } }, required: ['query'] } },
  { name: 'secondbrain_document_list', description: 'List uploaded SecondBrain documents.', inputSchema: { type: 'object', properties: { limit: { type: 'number' }, page: { type: 'number' }, type: { type: 'string' }, status: { type: 'string' } } } },
  { name: 'secondbrain_document_get', description: 'Get SecondBrain document metadata/details.', inputSchema: { type: 'object', properties: { documentId: { type: 'string' } }, required: ['documentId'] } },
  { name: 'secondbrain_document_delete', description: 'Delete a SecondBrain document.', inputSchema: { type: 'object', properties: { documentId: { type: 'string' } }, required: ['documentId'] } },
  { name: 'secondbrain_document_reprocess', description: 'Reprocess a SecondBrain document.', inputSchema: { type: 'object', properties: { documentId: { type: 'string' } }, required: ['documentId'] } },
  { name: 'secondbrain_document_update_metadata', description: 'Update SecondBrain document metadata.', inputSchema: { type: 'object', properties: { documentId: { type: 'string' }, metadata: { type: 'object' } }, required: ['documentId', 'metadata'] } },
];

function listTools() {
  return secondbrainTools;
}

function normalizeToolName(name) {
  if (typeof name !== 'string') return name;
  if (name.startsWith('supermemory_')) return `secondbrain_${name.slice('supermemory_'.length)}`;
  return name.startsWith('secondbrain_') ? name : `secondbrain_${name}`;
}

function json(res, status, body) {
  const payload = JSON.stringify(body);
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'content-length': Buffer.byteLength(payload) });
  res.end(payload);
}

function unauthorized(req, res) {
  if (!TOKEN) return false;
  if (req.headers.authorization !== `Bearer ${TOKEN}`) {
    json(res, 401, { error: 'unauthorized' });
    return true;
  }
  return false;
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let data = '';
    req.on('data', chunk => {
      data += chunk;
      if (data.length > 1024 * 1024) reject(new Error('request body too large'));
    });
    req.on('end', () => resolve(data ? JSON.parse(data) : {}));
    req.on('error', reject);
  });
}

async function upstream(path, options = {}) {
  const headers = { accept: 'application/json', ...(options.headers || {}) };
  if (API_KEY) headers.authorization = `Bearer ${API_KEY}`;
  if (options.body && !headers['content-type']) headers['content-type'] = 'application/json';
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  const text = await response.text();
  let body;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  if (!response.ok) {
    const err = new Error(`upstream ${response.status}`);
    err.status = response.status;
    err.body = body;
    throw err;
  }
  return body;
}

function stringifyUpstreamJson(value) {
  return JSON.stringify(value).replace(/[^\x00-\x7F]/g, char => `\\u${char.charCodeAt(0).toString(16).padStart(4, '0')}`);
}

function encodeStoredText(value) {
  return String(value ?? '').replace(/[^\x00-\x7F]/g, char => `~u${char.charCodeAt(0).toString(16).padStart(4, '0')}~`);
}

function decodeStoredText(value) {
  if (typeof value !== 'string') return value;
  return value
    .replace(/~u([0-9a-fA-F]{4})~/g, (_, hex) => String.fromCharCode(parseInt(hex, 16)))
    .replace(/\\u([0-9a-fA-F]{4})/g, (_, hex) => String.fromCharCode(parseInt(hex, 16)));
}

function normalizeScope(scope) {
  if (typeof scope !== 'string') return '';
  return scope.trim();
}

function scopeMarker(scope) {
  const normalized = normalizeScope(scope);
  return normalized ? `${SCOPE_PREFIX}${encodeURIComponent(normalized)}${SCOPE_SUFFIX}` : '';
}

function encodeScopedContent(content, scope) {
  const marker = scopeMarker(scope);
  const safeContent = encodeStoredText(content);
  return marker ? `${safeContent}\n\n${marker}` : safeContent;
}

function isSessionScope(scope) {
  return normalizeScope(scope).toLowerCase().startsWith('session:');
}

function parseSessionSchema(content) {
  if (typeof content !== 'string') return null;
  try {
    const parsed = JSON.parse(content.trim());
    if (!parsed || typeof parsed !== 'object') return null;
    return typeof parsed.schema === 'string' ? parsed.schema : null;
  } catch {
    return null;
  }
}

function buildSessionIngest(args = {}) {
  const contentMarkdown = typeof args.content_markdown === 'string' ? args.content_markdown.trim() : '';
  if (!contentMarkdown) throw new Error('content_markdown is required');
  if (contentMarkdown.length > MAX_SESSION_MARKDOWN_CHARS) throw new Error('content_markdown exceeds 50000 characters');
  const requestedScope = normalizeScope(args.scope);
  const digest = crypto.createHash('sha256').update(contentMarkdown, 'utf8').digest('hex');
  const scopeSessionId = isSessionScope(requestedScope) ? requestedScope.slice('session:'.length).trim() : '';
  if (args.session_id != null && typeof args.session_id !== 'string') throw new Error('session_id is invalid');
  const explicitSessionId = typeof args.session_id === 'string' ? args.session_id.trim() : '';
  if (scopeSessionId && explicitSessionId && scopeSessionId !== explicitSessionId) {
    throw new Error('session_id conflicts with session scope');
  }
  const sessionId = explicitSessionId || scopeSessionId || `markdown-${digest.slice(0, 16)}`;
  if (!sessionId) throw new Error('session_id is required');
  if (sessionId.length > 200 || /[\r\n]/.test(sessionId)) throw new Error('session_id is invalid');
  const storageScope = `session:${sessionId}`;
  const scopes = [];
  if (requestedScope && !isSessionScope(requestedScope)) scopes.push(requestedScope);
  if (Array.isArray(args.scopes)) {
    for (const scope of args.scopes) {
      const normalized = normalizeScope(scope);
      if (normalized && !isSessionScope(normalized) && !scopes.includes(normalized)) scopes.push(normalized);
    }
  }
  const envelope = {
    schema: SESSION_INGEST_SCHEMA,
    source_format: 'markdown',
    user_authorized: true,
    session_id: sessionId,
    scopes,
    content_markdown: contentMarkdown,
    ingest_id: digest,
  };
  if (typeof args.agent === 'string' && args.agent.trim()) envelope.agent = args.agent.trim();
  return { envelope, storageScope };
}

async function saveSessionIngest(upstreamImpl, args) {
  const ingest = buildSessionIngest(args);
  const result = await upstreamImpl('/v3/documents', {
    method: 'POST',
    body: stringifyUpstreamJson({ content: encodeScopedContent(JSON.stringify(ingest.envelope), ingest.storageScope) }),
  });
  const metadata = {
    schema: SESSION_INGEST_SCHEMA,
    session_id: ingest.envelope.session_id,
    storage_scope: ingest.storageScope,
    ingest_id: ingest.envelope.ingest_id,
  };
  if (result && typeof result === 'object' && !Array.isArray(result)) return { ...result, ingestion: metadata };
  return { result, ingestion: metadata };
}

function stripScopeMarkers(value) {
  if (typeof value !== 'string') return value;
  return value
    .replace(/\n?\n?\[\[memory_scope:[^\]]+\]\]/g, '')
    .replace(/\s+$/, '')
    .trim();
}

function cloneAndCleanResult(result) {
  if (!result || typeof result !== 'object') return result;
  const next = { ...result };
  for (const key of ['content', 'title', 'summary']) {
    if (typeof next[key] === 'string') next[key] = decodeStoredText(stripScopeMarkers(next[key]));
  }
  if (Array.isArray(next.chunks)) {
    next.chunks = next.chunks.map(chunk => {
      if (!chunk || typeof chunk !== 'object') return chunk;
      const cleanChunk = { ...chunk };
      if (typeof cleanChunk.content === 'string') cleanChunk.content = decodeStoredText(stripScopeMarkers(cleanChunk.content));
      return cleanChunk;
    });
  }
  return next;
}

function cloneAndCleanCollection(result) {
  if (!result || typeof result !== 'object') return result;
  const next = { ...result };
  for (const key of ['memories', 'documents', 'results']) {
    if (Array.isArray(next[key])) next[key] = next[key].map(cloneAndCleanResult);
  }
  return next;
}

function localProfile() {
  const compiled = readCompiledProfile();
  return {
    service: 'secondbrain-mcp',
    upstream: {
      recall: '/v3/search',
      save: '/v3/documents',
      document_list: '/v3/documents/list',
      document_get: '/v3/documents/{documentId}',
      profile: null,
    },
    capabilities: {
      recall: true,
      save: true,
      document_get: true,
      document_list: true,
      full_export: true,
      profile: 'local',
      markdown_session_ingest: true,
    },
    profile: compiled.profile,
    profile_status: compiled.status,
  };
}

function readCompiledProfile() {
  const profilePath = process.env.SECONDBRAIN_PROFILE_PATH || '/data/secondbrain-state/user_profile.json';
  try {
    const profile = JSON.parse(fs.readFileSync(profilePath, 'utf8'));
    if (!profile || typeof profile !== 'object' || profile.schema !== 'user_profile.v1') {
      return {
        profile: null,
        status: { available: false, reason: 'invalid_schema' },
      };
    }
    return {
      profile,
      status: {
        available: true,
        schema: profile.schema,
        generated_at: profile.generated_at || null,
      },
    };
  } catch (error) {
    const reason = error && error.code === 'ENOENT' ? 'not_found' : 'invalid_json';
    return { profile: null, status: { available: false, reason } };
  }
}

function filterScopedSearchResults(searchResult, scope) {
  const marker = scopeMarker(scope);
  if (!searchResult || !Array.isArray(searchResult.results)) return searchResult;
  if (!marker) {
    return { ...searchResult, results: searchResult.results.map(cloneAndCleanResult) };
  }
  const results = [];
  for (const result of searchResult.results) {
    const chunks = Array.isArray(result.chunks) ? result.chunks : [];
    const matchingChunks = chunks.filter(chunk => typeof chunk?.content === 'string' && chunk.content.includes(marker));
    const resultText = JSON.stringify(result);
    if (matchingChunks.length === 0 && !resultText.includes(marker)) continue;
    results.push(cloneAndCleanResult({ ...result, chunks: matchingChunks.length > 0 ? matchingChunks : chunks }));
  }
  return { ...searchResult, results, total: results.length };
}

function createCallTool(upstreamImpl = upstream) {
  return async function callTool(name, args = {}) {
    switch (normalizeToolName(name)) {
    case 'secondbrain_recall':
      return filterScopedSearchResults(
        await upstreamImpl('/v3/search', { method: 'POST', body: stringifyUpstreamJson({ q: args.query, query: args.query, limit: args.scope ? 20 : undefined }) }),
        args.scope,
      );
    case 'secondbrain_save':
      if (isSessionScope(args.scope)) {
        const schema = parseSessionSchema(args.content);
        if (schema === SESSION_INGEST_SCHEMA) {
          throw new Error('session_ingest.v1 is server-managed; use secondbrain_session_save');
        }
        if (schema !== SESSION_SUMMARY_SCHEMA) {
          return await saveSessionIngest(upstreamImpl, {
            content_markdown: args.content,
            scope: args.scope,
            session_id: normalizeScope(args.scope).slice('session:'.length),
          });
        }
      }
      return await upstreamImpl('/v3/documents', { method: 'POST', body: stringifyUpstreamJson({ content: encodeScopedContent(args.content, args.scope) }) });
    case 'secondbrain_session_save':
      return await saveSessionIngest(upstreamImpl, args);
    case 'secondbrain_forget': {
      const id = args.id || args.content_or_id;
      if (!id) throw new Error('id or content_or_id is required');
      return await upstreamImpl(`/v3/documents/${encodeURIComponent(id)}`, { method: 'DELETE' });
    }
    case 'secondbrain_profile':
      return localProfile();
    case 'secondbrain_document_search':
      return await upstreamImpl('/v3/search', { method: 'POST', body: stringifyUpstreamJson({ q: args.query, query: args.query, type: 'document', containerTag: args.containerTag || undefined }) });
    case 'secondbrain_document_list':
      return cloneAndCleanCollection(await upstreamImpl('/v3/documents/list', { method: 'POST', body: stringifyUpstreamJson({ limit: args.limit, page: args.page, type: args.type, status: args.status }) }));
    case 'secondbrain_document_get':
      return cloneAndCleanResult(await upstreamImpl(`/v3/documents/${encodeURIComponent(args.documentId)}`, { method: 'GET' }));
    case 'secondbrain_document_delete':
      return await upstreamImpl(`/v3/documents/${encodeURIComponent(args.documentId)}`, { method: 'DELETE' });
    case 'secondbrain_document_reprocess':
      return await upstreamImpl(`/v3/documents/${encodeURIComponent(args.documentId)}/reprocess`, { method: 'POST' });
    case 'secondbrain_document_update_metadata':
      return await upstreamImpl(`/v3/documents/${encodeURIComponent(args.documentId)}`, { method: 'PATCH', body: stringifyUpstreamJson({ metadata: args.metadata }) });
    default:
      throw new Error(`unknown tool: ${name}`);
    }
  };
}

const callTool = createCallTool();

function mcpResult(id, result) {
  return { jsonrpc: '2.0', id, result };
}

function mcpError(id, code, message, data) {
  return { jsonrpc: '2.0', id, error: { code, message, data } };
}

const server = http.createServer(async (req, res) => {
  try {
    if (req.url === '/health') return json(res, 200, { ok: true, service: 'secondbrain-mcp' });
    if (unauthorized(req, res)) return;
    if (req.method !== 'POST') return json(res, 404, { error: 'not found' });
    const body = await readBody(req);
    if (body.method === 'initialize') {
      return json(res, 200, mcpResult(body.id, { protocolVersion: '2025-03-26', serverInfo: { name: 'secondbrain-mcp', version: '0.3.0' }, capabilities: { tools: {} } }));
    }
    if (body.method === 'tools/list') return json(res, 200, mcpResult(body.id, { tools: listTools() }));
    if (body.method === 'tools/call') {
      const name = body.params?.name;
      const args = body.params?.arguments || {};
      try {
        const result = await callTool(name, args);
        return json(res, 200, mcpResult(body.id, { content: [{ type: 'text', text: JSON.stringify(result, null, 2) }] }));
      } catch (err) {
        return json(res, 200, mcpError(body.id, -32000, err.message, err.body));
      }
    }
    return json(res, 200, mcpError(body.id ?? null, -32601, 'method not found'));
  } catch (err) {
    return json(res, 500, { error: err.message });
  }
});

if (require.main === module) {
  server.listen(PORT, '0.0.0.0', () => console.log(`secondbrain-mcp listening on ${PORT}`));
}

module.exports = {
  createCallTool,
  buildSessionIngest,
  decodeStoredText,
  encodeStoredText,
  encodeScopedContent,
  filterScopedSearchResults,
  listTools,
  scopeMarker,
  stringifyUpstreamJson,
  stripScopeMarkers,
};
