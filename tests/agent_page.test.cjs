const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { setup, all, byClass, ok } = require('./helpers/fake-dom.cjs');

test('Agent submission renders sources, tool log and later failure without stale success', async () => {
  const env = await setup('#/agent');
  const form = all(env.root, (n) => n.tag === 'form')[0];
  all(form, (n) => n.id === 'agent-question')[0].value = 'TCP 질문';
  all(form, (n) => n.id === 'agent-notebook')[0].value = '';
  const button = all(form, (n) => n.tag === 'button')[0];
  const request = form.listeners.submit({ preventDefault() {} });
  form.listeners.submit({ preventDefault() {} });
  assert.equal(env.pending.length, 1);
  assert.equal(button.disabled, undefined);
  assert.equal(button.getAttribute('aria-disabled'), 'true');
  env.pending.shift().resolve(ok({ answer: '근거 있음', sources: [{ id: 'a', title: 'TCP' }], tools: ['rag_ask'], log: [{ tool: 'rag_ask', status: 'ok' }] }));
  await request;
  assert.match(env.root.textContent, /근거 있음/);
  assert.equal(all(env.root, (n) => n.href === '#/posts/a').length, 1);
  const next = form.listeners.submit({ preventDefault() {} });
  env.pending.shift().resolve(ok({ error: { message: 'AI 장애' } }, 503));
  await next;
  assert.match(byClass(env.root, 'agent-result')[0].textContent, /AI 장애/);
  assert.doesNotMatch(byClass(env.root, 'agent-result')[0].textContent, /근거 있음|TCP: ok/);
  assert.equal(button.getAttribute('aria-disabled'), null);
});

test('Agent has independent navigation and route', async () => {
  const html = fs.readFileSync('board/static/index.html', 'utf8');
  assert.match(html, /href="#\/agent" aria-label="AI Agent"/);
  const env = await setup('#/agent');
  assert.equal(env.root.dataset.view, 'agent');
  assert.match(env.root.textContent, /AI Agent/);
});
