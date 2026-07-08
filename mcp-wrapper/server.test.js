const test = require('node:test');
const assert = require('node:assert/strict');

const { createCallTool, listTools } = require('./server');

test('tools/list exposes only secondbrain-prefixed tools', () => {
  const names = listTools().map(tool => tool.name);

  assert.ok(names.length > 0);
  assert.ok(names.every(name => name.startsWith('secondbrain_')));
  assert.ok(names.includes('secondbrain_save'));
  assert.ok(names.includes('secondbrain_recall'));
  assert.ok(!names.includes('save'));
  assert.ok(!names.includes('recall'));
});

test('secondbrain_save encodes scope in content without passing containerTag upstream', async () => {
  const calls = [];
  const callTool = createCallTool(async (path, options) => {
    calls.push({ path, body: JSON.parse(options.body) });
    return { id: 'doc-1', status: 'queued' };
  });

  const result = await callTool('secondbrain_save', { content: 'Remember the deployment choice.', scope: 'Project A' });

  assert.deepEqual(result, { id: 'doc-1', status: 'queued' });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/v3/documents');
  assert.equal(calls[0].body.containerTag, undefined);
  assert.match(calls[0].body.content, /Remember the deployment choice/);
  assert.match(calls[0].body.content, /\[\[memory_scope:Project%20A\]\]/);
});

test('legacy save remains callable as a hidden compatibility alias', async () => {
  const calls = [];
  const callTool = createCallTool(async (path, options) => {
    calls.push({ path, body: JSON.parse(options.body) });
    return { id: 'doc-legacy', status: 'queued' };
  });

  const result = await callTool('save', { content: 'Legacy clients still work.', scope: 'Project A' });

  assert.deepEqual(result, { id: 'doc-legacy', status: 'queued' });
  assert.equal(calls[0].path, '/v3/documents');
  assert.match(calls[0].body.content, /\[\[memory_scope:Project%20A\]\]/);
});

test('secondbrain_recall with scope searches default index then filters and cleans scoped results', async () => {
  const calls = [];
  const callTool = createCallTool(async (path, options) => {
    calls.push({ path, body: JSON.parse(options.body) });
    return {
      results: [
        {
          documentId: 'wrong',
          title: 'Other memory',
          chunks: [{ content: 'Different project memory', score: 0.99 }],
        },
        {
          documentId: 'right',
          title: 'Scoped memory [[memory_scope:Project%20A]]',
          chunks: [
            {
              content: 'Remember the deployment choice.\n\n[[memory_scope:Project%20A]]',
              score: 0.88,
            },
          ],
        },
      ],
      timing: 12,
      total: 2,
    };
  });

  const result = await callTool('secondbrain_recall', { query: 'deployment choice', scope: 'Project A' });

  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, '/v3/search');
  assert.equal(calls[0].body.containerTag, undefined);
  assert.equal(calls[0].body.q, 'deployment choice');
  assert.equal(result.total, 1);
  assert.equal(result.results.length, 1);
  assert.equal(result.results[0].documentId, 'right');
  assert.equal(result.results[0].chunks[0].content, 'Remember the deployment choice.');
  assert.equal(result.results[0].title, 'Scoped memory');
});

test('legacy recall remains callable as a hidden compatibility alias', async () => {
  const callTool = createCallTool(async () => ({
    results: [
      {
        documentId: 'right',
        title: 'Scoped memory [[memory_scope:Project%20A]]',
        chunks: [
          {
            content: 'Remember the deployment choice.\n\n[[memory_scope:Project%20A]]',
            score: 0.88,
          },
        ],
      },
    ],
    timing: 12,
    total: 1,
  }));

  const result = await callTool('recall', { query: 'deployment choice' });

  assert.equal(result.total, 1);
  assert.equal(result.results[0].chunks[0].content, 'Remember the deployment choice.');
  assert.equal(result.results[0].title, 'Scoped memory');
});

test('supermemory-prefixed legacy aliases remain callable while hidden', async () => {
  const calls = [];
  const callTool = createCallTool(async (path, options = {}) => {
    calls.push({ path, body: options.body ? JSON.parse(options.body) : undefined });
    if (path === '/v3/search') return { results: [], total: 0 };
    return { id: 'doc-supermemory-legacy', status: 'queued' };
  });

  await callTool('supermemory_save', { content: 'Legacy supermemory clients still work.', scope: 'Project A' });
  const recall = await callTool('supermemory_recall', { query: 'legacy' });

  assert.equal(calls[0].path, '/v3/documents');
  assert.match(calls[0].body.content, /Legacy supermemory clients still work/);
  assert.equal(calls[1].path, '/v3/search');
  assert.equal(calls[1].body.q, 'legacy');
  assert.deepEqual(recall, { results: [], total: 0 });
});
