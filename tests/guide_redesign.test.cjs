const test = require('node:test');
const assert = require('node:assert/strict');
const { all, byClass, tick, ok, setup } = require('./helpers/fake-dom.cjs');

const notes = [
  { id: 'a'.repeat(24), title: 'TCP', status: 'review', updated_after_check: true, score: 45 },
  { id: 'b'.repeat(24), title: '소켓', status: 'unchecked', updated_after_check: false, score: 50 },
  { id: 'c'.repeat(24), title: '긴 노트', status: 'checked', updated_after_check: false, score: 60 },
];
const noLinks = ok({ links: [], min_score: 0.8 });
const oneInterest = ok({ goal: 'interview', interests: [{ name: '네트워크', keywords: [] }] });
async function render(env, data, linkReply = noLinks, profileReply = oneInterest) {
  assert.equal(env.pending[0].url, '/api/study/status');
  assert.equal(env.pending[1].url, '/api/graph/links');
  assert.equal(env.pending[2].url, '/api/study/profile');
  env.pending[0].resolve(ok(data));
  env.pending[1].resolve(linkReply);
  env.pending[2].resolve(profileReply);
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
  assert.equal(env.pending[3].url, '/api/study/direction');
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

test('관심사별 상태는 평균 온도와 추천 노트로 요약하고 다음 노트를 바로 연다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  env.pending.at(-1).resolve(ok({ goal: 'interview', unmatched_count: 0, new_topics: [], interests: [
    { name: '네트워크', terms: ['네트워크', 'QUIC'], uncovered_terms: ['QUIC'], status_counts: { review: 1, unchecked: 1, checked: 0 },
      notes: notes.slice(0, 2).map((n) => ({ ...n, match: [{ by: 'tag', term: '네트워크' }] })),
      review: [{ ...notes[0], match: [{ by: 'tag', term: '네트워크' }] }] },
  ] }));
  await tick();
  // 관심사 카드: 헤더는 매칭 노트 학습 점수 평균(온도), 노트 없는 용어는 ○ 칩
  const interest = byClass(env.root, 'interest-card')[0];
  assert.equal(byClass(interest, 'guide-status-orbit').length, 0);
  assert.equal(byClass(interest, 'interest-card-status')[0].getAttribute('aria-label'), '노트 2개 학습 점수 평균 48점'); // (45+50)/2 = 47.5 → 48
  assert.equal(all(byClass(interest, 'interest-next')[0], (n) => n.tag === 'a' && n.href === `#/assistant/concepts/${notes[0].id}`).length, 1);
  const quic = byClass(interest, 'guide-term').find((c) => c.children.some((n) => n._text === 'QUIC'));
  assert.match(quic.className, /is-none/);
  assert.match(quic.textContent, /노트 없음/);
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
  // 2026-12-16: 점 크기를 절반으로(홈 8px과 같은 기본 크기, 순위 강조 비율은 유지). 30/24/18/16/14 → 15/12/9/8/7
  assert.deepEqual(byClass(map, 'guide-map-node').map((n) => n.style.vars['--guide-dot-size']), ['15px', '12px', '9px']);
});

test('추천 점이 작아져도 클릭·터치 영역은 이전 크기(점 지름의 두 배, 가운데 정렬)를 유지한다', () => {
  const css = require('node:fs').readFileSync('board/static/style.css', 'utf8');
  const rule = css.match(/\.guide-focus-map \.node::before\s*\{([^}]*)\}/);
  assert.ok(rule, '보이지 않는 넓은 누름 영역');
  assert.match(rule[1], /inset:\s*calc\(var\(--guide-dot-size,\s*8px\)\s*\/\s*-2\)/);
  assert.match(rule[1], /content:\s*""/);
  assert.match(rule[1], /border-radius:\s*50%/);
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

test('상태 요약은 노트 학습 점수 평균 온도를 보이고 이해함 비율·상태 범례는 쓰지 않는다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const overview = byClass(env.root, 'guide-status-overview')[0];
  assert.match(overview.textContent, /52점[\s\S]*평균 학습 온도/); // (45+50+60)/3, 자세한 계약은 tests/temperature.test.cjs
  assert.doesNotMatch(overview.textContent, /%|최근 퀴즈 이해함/);
  assert.equal(byClass(overview, 'guide-evidence-note').length, 0);
  assert.match(byClass(overview, 'guide-share-ring')[0].getAttribute('aria-label'), /노트 3개의 학습 점수 평균 52점/);
});

// --- 가이드 개선(6건): 노드 캡션·레이블 겹침·히어로 제목 ---

test('그래프 노드 캡션 제목 줄에는 제목만 있고 상태 글자는 없다. 상태는 점 클래스와 aria-label, 전체 제목은 title로 남는다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes });
  const nodes = byClass(env.root, 'guide-map-node');
  assert.equal(byClass(env.root, 'guide-map-status').length, 0);
  assert.deepEqual(nodes.map((n) => byClass(n, 'label')[0].textContent), ['TCP', '소켓', '긴 노트']); // 점수 줄은 tests/score.test.cjs
  assert.deepEqual(nodes.map((n) => n.className.split(' ').find((c) => c.startsWith('status-'))), ['status-review', 'status-unchecked', 'status-checked']);
  assert.match(nodes[0].getAttribute('aria-label'), /TCP, 다시 볼 것, 확인 후 수정됨/);
  assert.match(nodes[1].getAttribute('aria-label'), /소켓, 미확인/);
  assert.match(nodes[2].getAttribute('aria-label'), /긴 노트, 최근 퀴즈 이해함/);
  assert.deepEqual(nodes.map((n) => n.title), ['TCP', '소켓', '긴 노트']);
});

const LABEL = { width: 112, height: 36, gap: 6 };
const overlaps = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
function assertClear(points, placed, area, labelBox, label = LABEL) {
  const boxes = placed.map((p, i) => labelBox(points[i], points[i].r, p.side, label));
  boxes.forEach((box, i) => {
    assert.ok(box.left >= 0 && box.top >= 0 && box.right <= area.width && box.bottom <= area.height, `레이블 ${i} 영역 밖`);
    boxes.forEach((other, j) => { if (j > i) assert.ok(!overlaps(box, other), `레이블 ${i}·${j} 겹침`); });
    points.forEach((p, j) => {
      const r = p.r * 1.25; // 호버·포커스에서 점이 1.25배 커진다
      assert.ok(!overlaps(box, { left: p.x - r, top: p.y - r, right: p.x + r, bottom: p.y + r }), `레이블 ${i}이 점 ${j}을 가림`);
    });
  });
}

test('레이블 배치: 아래 자리가 다른 점과 겹치면 다른 쪽을 고르고, 놓을 수 없으면 null을 돌려준다', async () => {
  const env = await setup('#/assistant');
  const { placeLabels, labelBox } = env.module('graph_layout.js');
  const area = { width: 540, height: 270 };
  const points = [{ x: 200, y: 80, r: 15 }, { x: 200, y: 140, r: 12 }, { x: 330, y: 120, r: 9 }, { x: 90, y: 200, r: 8 }, { x: 440, y: 60, r: 7 }];
  const placed = placeLabels(points, LABEL, area);
  assert.ok(placed);
  assert.notEqual(placed[0].side, 'below');
  assertClear(points, placed, area, labelBox);
  // 장애물(복습 추천 순 표시)도 피한다
  const corner = { left: 0, top: 230, right: 120, bottom: 270 };
  const withObstacle = placeLabels([{ x: 60, y: 200, r: 8 }], LABEL, area, [corner]);
  assert.ok(!overlaps(labelBox({ x: 60, y: 200 }, 8, withObstacle[0].side, LABEL), corner));
  assert.equal(placeLabels([{ x: 50, y: 30, r: 8 }, { x: 55, y: 32, r: 8 }], LABEL, { width: 120, height: 60 }), null);
});

function resizeObserver() {
  const observers = [];
  return { observers, ResizeObserver: class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} } };
}
const longNotes = Array.from({ length: 5 }, (_, i) => ({ id: String(i).repeat(24), status: ['review', 'unchecked', 'checked'][i % 3],
  title: i === 0 ? '아주 긴 제목 '.repeat(12) : i === 3 ? 'Supercalifragilisticexpialidocious_NoSpaceTitle_' + i : `노트 ${i}`,
  updated_after_check: false }));
const tightLinks = ok({ min_score: 0.8, links: [[0, 1], [0, 2], [1, 2], [2, 3], [3, 4], [0, 4]].map(([a, b]) =>
  ({ source: longNotes[a].id, target: longNotes[b].id, score: 0.99 })) });

for (const area of [{ width: 560, height: 270 }, { width: 470, height: 230 }, { width: 760, height: 270 }, { width: 358, height: 290 }, { width: 300, height: 290 }]) {
  test(`그래프 레이블(호버로 드러나는 것 포함)은 ${area.width}×${area.height}에서 서로·다른 점과 겹치지 않고 영역 안에 있다`, async () => {
    const { observers, ResizeObserver } = resizeObserver();
    const env = await setup('#/assistant', { ResizeObserver });
    await render(env, { goal: 'interview', notes: longNotes }, tightLinks);
    const canvas = byClass(env.root, 'guide-map-canvas')[0];
    canvas.rect = { left: 0, top: 0, ...area };
    observers.forEach((o) => o.cb());
    const { labelBox } = env.module('graph_layout.js');
    const items = byClass(env.root, 'guide-focus-map')[0].children;
    const points = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top),
      r: parseFloat(li.children[0].style.vars['--guide-dot-size']) / 2 }));
    const captions = items.map((li) => byClass(li, 'guide-node-caption')[0]);
    const width = parseFloat(captions[0].style.width);
    assert.equal(width, area.width < 450 ? 100 : 112);
    assertClear(points, captions.map((c) => ({ side: c.dataset.side })), area, labelBox, { ...LABEL, width });
    assert.equal(items[0].children[0].title, longNotes[0].title); // 말줄임된 긴 제목의 전체 글자
  });
}

async function hero(profileReply) {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes }, noLinks, profileReply);
  return byClass(env.root, 'guide-hero')[0];
}
const h1 = (box) => all(box, (n) => n.tag === 'h1')[0];
const named = (...names) => ok({ goal: 'interview', interests: names.map((name) => ({ name, keywords: [] })) });

test('히어로 제목은 관심사 이름을 · 로 잇고, 4개 이상이면 앞 3개와 "외 N"을 보인다(전체는 title)', async () => {
  assert.equal(h1(await hero(named('네트워크', '운영체제'))).textContent, '네트워크 · 운영체제');
  const many = h1(await hero(named('네트워크', '운영체제', 'AI', '보안', '데이터베이스')));
  assert.equal(many.textContent, '네트워크 · 운영체제 · AI 외 2');
  assert.equal(many.title, '네트워크 · 운영체제 · AI · 보안 · 데이터베이스');
  assert.doesNotMatch((await hero(named('네트워크'))).textContent, /어디부터 다시 볼까요/);
});

test('실제 다섯 노트의 가이드 부분 그래프도 관련성 순서로 배치한다', async () => {
  const ids = ['llm', 'mcp', 'rag', 'tcp', 'btree'];
  const list = ids.map((name, i) => ({ id: name.padEnd(24, 'x'), title: name, status: 'review', updated_after_check: false, score: i * 10 }));
  const links = [['mcp', 'llm', 0.8682], ['rag', 'llm', 0.8294], ['rag', 'mcp', 0.7752]]
    .map(([source, target, score]) => ({ source: source.padEnd(24, 'x'), target: target.padEnd(24, 'x'), score }));
  const { observers, ResizeObserver } = resizeObserver();
  const env = await setup('#/assistant', { ResizeObserver });
  await render(env, { goal: 'interview', notes: list }, ok({ links, min_score: 0.77 }));
  byClass(env.root, 'guide-map-canvas')[0].rect = { left: 0, top: 0, width: 560, height: 270 };
  observers.forEach((o) => o.cb());
  const p = new Map(byClass(env.root, 'guide-focus-map')[0].children.map((li, i) => [ids[i],
    { x: parseFloat(li.style.left), y: parseFloat(li.style.top) }]));
  const d = (a, b) => Math.hypot(p.get(a).x - p.get(b).x, p.get(a).y - p.get(b).y);
  assert.ok(d('mcp', 'llm') < d('rag', 'llm') && d('rag', 'llm') < d('rag', 'mcp'));
  assert.equal(byClass(env.root, 'guide-map-node').length, 5);
  assert.equal(all(env.root, (n) => n.tag === 'line').length, 3);
});

test('가이드 연결선은 발광하는 점 사이에서도 보이게 홈보다 진하고 굵으며, 점수 높은 연결이 더 진하다', async () => {
  const env = await setup('#/assistant');
  await render(env, { goal: 'interview', notes }, ok({ min_score: 0.77, links: [
    { source: notes[0].id, target: notes[1].id, score: 0.8682 }, { source: notes[1].id, target: notes[2].id, score: 0.7752 }] }));
  const [strong, weak] = all(byClass(env.root, 'guide-map-canvas')[0], (n) => n.tag === 'line').map((l) => Number(l.getAttribute('stroke-opacity')));
  assert.ok(weak >= 0.55 && strong > weak && strong <= 0.9, `${strong} ${weak}`);
  const css = require('node:fs').readFileSync('board/static/style.css', 'utf8');
  assert.match(css, /\.guide-map-canvas \.graph-links line\s*\{[^}]*stroke-width:\s*1\.5/);
  assert.match(css, /\n\.graph-links line\s*\{[^}]*stroke-width:\s*1;/); // 홈·개념 상세 공통 규칙은 그대로
});

// 실제 가이드 순서(점수 낮은 순 MCP·RAG·LLM·TCP·B+트리)에서 세 연결이 점 밖으로 보이는 선 길이를 가져야 삼각형으로 읽힌다.
for (const area of [{ width: 533, height: 270 }, { width: 358, height: 290 }]) {
  test(`가이드 ${area.width}×${area.height}: RAG–MCP–LLM 세 연결선이 점 밖으로 24px 이상 보이고 레이블은 겹치지 않는다`, async () => {
    const ids = ['mcp', 'rag', 'llm', 'tcp', 'btree'];
    const list = ids.map((name, i) => ({ id: name.padEnd(24, 'x'), title: name, status: 'review', updated_after_check: false, score: 40 + i }));
    const links = [['mcp', 'llm', 0.8682], ['rag', 'llm', 0.8294], ['rag', 'mcp', 0.7752]]
      .map(([source, target, score]) => ({ source: source.padEnd(24, 'x'), target: target.padEnd(24, 'x'), score }));
    const { observers, ResizeObserver } = resizeObserver();
    const env = await setup('#/assistant', { ResizeObserver });
    await render(env, { goal: 'interview', notes: list }, ok({ links, min_score: 0.77 }));
    byClass(env.root, 'guide-map-canvas')[0].rect = { left: 0, top: 0, ...area };
    observers.forEach((o) => o.cb());
    const items = byClass(env.root, 'guide-focus-map')[0].children;
    const points = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top),
      r: parseFloat(li.children[0].style.vars['--guide-dot-size']) / 2 }));
    const p = new Map(ids.map((id, i) => [id, points[i]]));
    const gap = (a, b) => Math.hypot(p.get(a).x - p.get(b).x, p.get(a).y - p.get(b).y) - p.get(a).r - p.get(b).r;
    for (const [a, b] of [['mcp', 'llm'], ['rag', 'llm'], ['rag', 'mcp']]) assert.ok(gap(a, b) >= 24, `${a}-${b} ${gap(a, b).toFixed(1)}px`);
    const d = (a, b) => Math.hypot(p.get(a).x - p.get(b).x, p.get(a).y - p.get(b).y);
    assert.ok(d('mcp', 'llm') < d('rag', 'llm') && d('rag', 'llm') < d('rag', 'mcp')); // 회전·배율은 거리 순서를 바꾸지 않는다
    const { labelBox } = env.module('graph_layout.js');
    const captions = items.map((li) => byClass(li, 'guide-node-caption')[0]);
    assertClear(points, captions.map((c) => ({ side: c.dataset.side })), area, labelBox, { ...LABEL, width: parseFloat(captions[0].style.width) });
  });
}

// 세 점이 이루는 삼각형의 가장 작은 내각(도). 0에 가까우면 일직선으로 읽힌다.
function minAngle(P) {
  return Math.min(...P.map((A, i) => {
    const B = P[(i + 1) % 3], C = P[(i + 2) % 3];
    const u = [B.x - A.x, B.y - A.y], v = [C.x - A.x, C.y - A.y];
    return Math.acos(Math.max(-1, Math.min(1, (u[0] * v[0] + u[1] * v[1]) / Math.hypot(...u) / Math.hypot(...v)))) * 180 / Math.PI;
  }));
}

// 실제 제목·순서(점수 낮은 순 MCP·RAG·LLM·TCP·B+트리). 짧은 데스크톱(190px)·기본(210~270px)·모바일(290px) 높이.
for (const area of [{ width: 533, height: 270 }, { width: 600, height: 210 }, { width: 600, height: 190 }, { width: 358, height: 290 }]) {
  test(`가이드 ${area.width}×${area.height}: 서로 연결된 MCP·RAG·LLM은 일직선이 아닌 삼각형(최소 내각 30° 이상)이고 거리·레이블 규칙을 지킨다`, async () => {
    const titles = { mcp: 'MCP 개요', rag: 'RAG 개념', llm: 'LLM 기초 + Function Calling', tcp: 'TCP', btree: '인덱스와 B+ 트리' };
    const ids = Object.keys(titles);
    const list = ids.map((name) => ({ id: name.padEnd(24, 'x'), title: titles[name], status: 'unchecked', updated_after_check: false, score: 50 }));
    const links = [['mcp', 'llm', 0.8682], ['rag', 'llm', 0.8294], ['rag', 'mcp', 0.7752]]
      .map(([source, target, score]) => ({ source: source.padEnd(24, 'x'), target: target.padEnd(24, 'x'), score }));
    const { observers, ResizeObserver } = resizeObserver();
    const env = await setup('#/assistant', { ResizeObserver });
    await render(env, { goal: 'interview', notes: list }, ok({ links, min_score: 0.77 }));
    byClass(env.root, 'guide-map-canvas')[0].rect = { left: 0, top: 0, ...area };
    observers.forEach((o) => o.cb());
    const items = byClass(env.root, 'guide-focus-map')[0].children;
    const points = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top),
      r: parseFloat(li.children[0].style.vars['--guide-dot-size']) / 2 }));
    const [mcp, rag, llm] = points;
    assert.ok(minAngle([mcp, rag, llm]) >= 30, `최소 내각 ${minAngle([mcp, rag, llm]).toFixed(1)}°`);
    const d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    assert.ok(d(mcp, llm) < d(rag, llm) && d(rag, llm) < d(rag, mcp), [d(mcp, llm), d(rag, llm), d(rag, mcp)].join(' '));
    const { labelBox } = env.module('graph_layout.js');
    const captions = items.map((li) => byClass(li, 'guide-node-caption')[0]);
    assertClear(points, captions.map((c) => ({ side: c.dataset.side })), area, labelBox, { ...LABEL, width: parseFloat(captions[0].style.width) });
  });
}

test('관심사가 없으면 "관심사를 정해 주세요"와 설정 링크, 프로필을 못 읽으면 일반 제목으로 화면을 그린다', async () => {
  const empty = await hero(named());
  assert.equal(h1(empty).textContent, '관심사를 정해 주세요');
  const link = all(empty, (n) => n.tag === 'a' && /관심사/.test(n.textContent))[0];
  assert.equal(link.href, '#/settings');
  const failed = await hero(ok({ error: { message: '서버 오류' } }, 500));
  assert.equal(h1(failed).textContent, '학습 가이드');
});
