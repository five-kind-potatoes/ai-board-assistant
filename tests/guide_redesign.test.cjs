const test = require('node:test');
const assert = require('node:assert/strict');
const { all, byClass, tick, ok, setup } = require('./helpers/fake-dom.cjs');

const notes = [
  { id: 'a'.repeat(24), title: 'TCP', status: 'review', updated_after_check: true },
  { id: 'b'.repeat(24), title: '소켓', status: 'unchecked', updated_after_check: false },
  { id: 'c'.repeat(24), title: '긴 노트', status: 'checked', updated_after_check: false },
];
const noLinks = ok({ links: [], min_score: 0.8 });
async function render(env, data, linkReply = noLinks) {
  assert.equal(env.pending[0].url, '/api/study/status');
  assert.equal(env.pending[1].url, '/api/graph/links');
  env.pending[0].resolve(ok(data));
  env.pending[1].resolve(linkReply);
  await tick(); await tick();
}

test('학습 가이드는 상태 요약과 다음 학습, 홈 그래프형 추천 노드를 보여 준다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const stage = byClass(env.root, 'guide-stage')[0];
  assert.ok(stage);
  assert.equal(byClass(stage, 'guide-next')[0].textContent.includes('TCP'), true);
  assert.equal(byClass(stage, 'guide-status-overview').length, 1);
  assert.equal(byClass(stage, 'guide-status-strip').length, 0);
  const nodes = byClass(stage, 'guide-map-node');
  assert.deepEqual(nodes.map((n) => n.href), notes.map((n) => `#/assistant/concepts/${n.id}`));
  assert.equal(byClass(stage, 'guide-more-notes').length, 0);
  assert.equal(byClass(stage, 'guide-evidence-note').length, 0);
  assert.doesNotMatch(stage.textContent, /숙달률|이해도 점수|언제든 선택 가능/);
  assert.equal(env.pending[2].url, '/api/study/direction');
});

test('첫 화면은 상태 요약을 다음 학습보다 먼저 읽고 목적 설정을 하나의 버튼으로 연다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const overview = byClass(env.root, 'guide-overview')[0];
  assert.deepEqual(overview.children.map((child) => child.className),
    ['guide-hero', 'guide-status-overview', 'guide-notes', 'guide-next is-compact']);
  assert.doesNotMatch(overview.textContent, /작성한 노트를 바탕으로 다음 학습을 정리했습니다|설정에서 변경/);
  const [control] = byClass(overview, 'guide-goal-control');
  assert.equal(control.tag, 'a');
  assert.equal(control.href, '#/settings');
  assert.match(control.textContent, /학습 목적.*기술 면접/);
});

test('노트가 없으면 다음 학습과 상태 분포가 빈 상태를 설명한다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: null, notes: [] });
  assert.match(byClass(env.root, 'guide-next')[0].textContent, /노트를 작성/);
  assert.equal(all(byClass(env.root, 'guide-next')[0], (n) => n.tag === 'a')[0].href, '#/new');
  assert.equal(byClass(env.root, 'guide-note-row').length, 0);
  assert.match(byClass(env.root, 'guide-status-overview')[0].textContent, /0개/);
});

test('관심사별 상태는 개수와 추천 노트로 요약하고 다음 노트를 바로 연다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  env.pending.at(-1).resolve(ok({ goal: 'interview', unmatched_count: 0, new_topics: [], interests: [
    { name: '네트워크', uncovered_terms: ['QUIC'], status_counts: { review: 1, unchecked: 1, checked: 0 },
      notes: notes.slice(0, 2).map((n) => ({ ...n, match: [{ by: 'tag', term: '네트워크' }] })),
      review: [{ ...notes[0], match: [{ by: 'tag', term: '네트워크' }] }] },
  ] }));
  await tick();
  const interest = byClass(env.root, 'interest-group')[0];
  assert.equal(byClass(interest, 'guide-status-orbit').length, 0);
  assert.match(byClass(interest, 'interest-status')[0].textContent, /다시 볼 것 1 · 미확인 1 · 최근 퀴즈 이해함 0/);
  assert.equal(all(interest, (n) => n.tag === 'a' && n.href === `#/assistant/concepts/${notes[0].id}`).length > 0, true);
  assert.match(interest.textContent, /노트 없는 용어.*QUIC/);
});

test('노트 50개는 홈 그래프 스타일의 상위 5개 노드만 먼저 보이고 나머지는 접힌 목록에 둔다', async () => {
  const many = Array.from({ length: 50 }, (_, i) => ({
    id: String(i).padStart(24, '0'), title: `노트 ${i + 1}`,
    status: i < 10 ? 'review' : i < 30 ? 'unchecked' : 'checked', updated_after_check: false,
  }));
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes: many });
  const nodes = byClass(env.root, 'guide-map-node');
  assert.equal(nodes.length, 5);
  assert.ok(nodes.every((n) => byClass(n, 'dot').length === 1 && byClass(n, 'label').length === 1));
  assert.ok(nodes.every((n) => (n.className || '').split(' ').includes('node')));
  assert.deepEqual(nodes.map((n) => n.href), many.slice(0, 5).map((n) => `#/assistant/concepts/${n.id}`));
  const more = byClass(env.root, 'guide-more-notes')[0];
  assert.equal(more.tag, 'details');
  assert.match(more.textContent, /나머지 45개/);
  assert.equal(byClass(more, 'guide-note-row').length, 45);
  assert.match(byClass(env.root, 'guide-next')[0].className, /is-compact/);
});

test('추천 연결은 상위 노드 사이에서만 그리며 첫 노드가 가장 크게 강조된다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes }, ok({ min_score: 0.8,
    links: [{ source: notes[0].id, target: notes[1].id, score: 0.9 },
      { source: notes[0].id, target: 'z'.repeat(24), score: 0.95 }] }));
  const map = byClass(env.root, 'guide-map-canvas')[0];
  assert.equal(all(map, (n) => n.tag === 'line').length, 1);
  assert.deepEqual(byClass(map, 'guide-map-node').map((n) => n.style.vars['--guide-dot-size']), ['30px', '24px', '18px']);
});

test('복습 추천 순 표시는 그래프 왼쪽 아래에 있고 제목 줄에서는 빠진다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const section = byClass(env.root, 'guide-notes')[0];
  assert.equal(byClass(section, 'guide-map-order').length, 1);
  assert.equal(byClass(byClass(section, 'guide-map-canvas')[0], 'guide-map-order').length, 1);
  assert.doesNotMatch(byClass(section, 'guide-section-heading')[0].textContent, /복습 추천 순/);
});

test('연결선 끝점과 노드의 배치 좌표는 같은 중심을 사용한다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes }, ok({ min_score: 0.8,
    links: [{ source: notes[0].id, target: notes[1].id, score: 0.9 }] }));
  const map = byClass(env.root, 'guide-map-canvas')[0];
  const line = all(map, (n) => n.tag === 'line')[0];
  const [source, target] = byClass(map, 'guide-focus-map')[0].children;
  assert.equal(parseFloat(source.style.left), Number(line.getAttribute('x1')));
  assert.equal(parseFloat(source.style.top), Number(line.getAttribute('y1')));
  assert.equal(parseFloat(target.style.left), Number(line.getAttribute('x2')));
  assert.equal(parseFloat(target.style.top), Number(line.getAttribute('y2')));
});

test('상태 요약은 마지막 퀴즈 이해함 비율을 보이고 평가 범위를 이름에 명시한다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const overview = byClass(env.root, 'guide-status-overview')[0];
  assert.match(overview.textContent, /33%/);
  assert.match(overview.textContent, /최근 퀴즈 이해함/);
  assert.equal(byClass(overview, 'guide-evidence-note').length, 0);
  assert.match(byClass(overview, 'guide-share-ring')[0].getAttribute('aria-label'), /마지막 퀴즈.*1\/3.*33%/);
});
