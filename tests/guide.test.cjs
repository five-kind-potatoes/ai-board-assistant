// 학습 가이드 단일 모드(2026-12-16 사용자 확정): 학습 목적·관심사 설정 없이, 노트의 저장된 태그로 분류·탐색한다.
// 2026-12-16 사용자 확정: 첫 그래프는 모든 태그(+태그 없음)를 노드로, 선은 같은 노트에 함께 붙은 두 태그만.
// 태그 노드를 누르면 같은 그래프 영역이 그 태그의 노트 그래프(노트 사이 선은 기존 내용 유사도, 범주 안끼리만)로 바뀌고 뒤로가기로 돌아온다.
// 이전 관심사별 방향 카드(G29)·학습 설정(G31·목적) 화면 테스트는 그 화면을 없앤 이 계약으로 대체했다.
// 퀴즈는 개념 상세(tests/concept.test.cjs), 노트 질문은 #/ask(tests/ask.test.cjs)에서 한다.
// 실행: node --experimental-vm-modules --test tests/guide.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const id = (c) => c.repeat(24);
const notes = [
  { id: id("a"), title: "TCP", status: "review", updated_after_check: false, score: 40, tags: ["네트워크", "전송"] },
  { id: id("b"), title: "태그 없는 노트", status: "unchecked", updated_after_check: false, score: 50, tags: [] },
  { id: id("c"), title: "UDP", status: "checked", updated_after_check: false, score: 61, tags: ["네트워크"] },
  { id: id("d"), title: "B+ 트리", status: "unchecked", updated_after_check: false, score: 50, tags: ["DB"] },
];

async function guide(data = { notes }, links = [], opts) {
  const env = await setup("#/assistant", opts);
  assert.deepEqual(env.pending.map((p) => p.url), ["/api/study/status", "/api/graph/links"]); // 목적·관심사 요청 없음
  env.pending[0].resolve(ok(data));
  env.pending[1].resolve(ok({ links, min_score: 0.8 }));
  await tick(); await tick();
  return env;
}
const graphSection = (root) => byClass(root, "guide-notes")[0];
const canvasOf = (root) => byClass(root, "guide-map-canvas")[0];
const nodes = (root) => byClass(root, "guide-map-node");
const labels = (root) => nodes(root).map((n) => byClass(n, "label")[0].textContent);
const lines = (root) => all(canvasOf(root), (n) => n.tag === "line");
const backButton = (root) => byClass(root, "guide-graph-back")[0];
const tagNode = (root, name) => nodes(root).find((n) => byClass(n, "label")[0].textContent === name);
const endpoints = (root) => {
  const items = byClass(root, "guide-focus-map")[0].children;
  const at = new Map(items.map((li) => [`${parseFloat(li.style.left)},${parseFloat(li.style.top)}`, byClass(li, "label")[0].textContent]));
  return lines(root).map((l) => [at.get(`${Number(l.getAttribute("x1"))},${Number(l.getAttribute("y1"))}`),
    at.get(`${Number(l.getAttribute("x2"))},${Number(l.getAttribute("y2"))}`)].sort().join("–")).sort();
};

test("가이드는 목적·관심사 설정 없이 그리고, 설정 링크·관심사 방향 요청이 없다", async () => {
  const env = await guide();
  assert.equal(env.pending.length, 2);
  assert.equal(all(env.root, (n) => n.tag === "a" && n.href === "#/settings").length, 0);
  assert.doesNotMatch(env.root.textContent, /학습 목적|관심사/);
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "학습 가이드");
});

test("첫 그래프는 모든 태그와 '태그 없음'을 노드로 그리고, 태그 온도는 속한 노트 점수 평균, 점수 낮은 순·태그 없음은 끝이다", async () => {
  const env = await guide();
  assert.deepEqual(labels(env.root), ["전송", "DB", "네트워크", "태그 없음"]); // 40, 50, 50.5 / 태그 없음은 별도 범주로 마지막
  const net = tagNode(env.root, "네트워크");
  assert.equal(net.tag, "button");
  assert.equal(net.type, "button");
  const { scoreColor } = env.module("guide.js");
  assert.equal(net.style.vars["--guide-temp"], scoreColor(50.5)); // (40+61)/2
  assert.equal(byClass(net, "guide-node-score")[0].textContent, "51점");
  assert.equal(net.getAttribute("aria-label"), "네트워크 태그, 노트 2개, 평균 학습 점수 51점");
  assert.equal(tagNode(env.root, "태그 없음").getAttribute("aria-label"), "태그 없음, 노트 1개, 평균 학습 점수 50점");
  assert.ok(byClass(env.root, "guide-focus-map")[0].className.includes("is-tags"));
  // 아래의 태그 버튼 목록 UI는 없앴다
  assert.equal(byClass(env.root, "guide-tags").length, 0);
  assert.equal(byClass(env.root, "guide-tag").length, 0);
  assert.equal(backButton(env.root).hidden, true);
});

test("태그 사이 선은 같은 노트에 함께 붙은 두 태그만, 쌍마다 한 번 그리고 내용 유사도 연결은 쓰지 않는다", async () => {
  const more = [...notes, { id: id("e"), title: "QUIC", status: "unchecked", updated_after_check: false, score: 50, tags: ["전송", "네트워크"] },
    { id: id("f"), title: "인덱스", status: "unchecked", updated_after_check: false, score: 50, tags: ["DB", "DB"] }];
  const env = await guide({ notes: more }, [{ source: id("a"), target: id("d"), score: 0.95 }]); // 유사도는 태그 선이 아니다
  assert.deepEqual(endpoints(env.root), ["네트워크–전송"]);
  assert.equal(tagNode(env.root, "DB").getAttribute("aria-label"), "DB 태그, 노트 2개, 평균 학습 점수 50점"); // 같은 태그 두 번은 한 번
});

test("태그를 누르면 같은 그래프 영역이 그 태그의 모든 노트로 바뀌고, 노트 사이 선은 범주 안 내용 유사도만, 뒤로가기로 돌아온다", async () => {
  const links = [{ source: id("a"), target: id("c"), score: 0.9 }, { source: id("a"), target: id("d"), score: 0.95 }];
  const env = await guide({ notes }, links);
  const canvas = canvasOf(env.root);
  tagNode(env.root, "네트워크").listeners.click();
  assert.equal(canvasOf(env.root), canvas); // 같은 영역을 바꾼다
  assert.deepEqual(nodes(env.root).map((n) => [n.tag, n.href]),
    [["a", `#/assistant/concepts/${id("a")}`], ["a", `#/assistant/concepts/${id("c")}`]]); // 서버 학습 우선순위 순
  assert.deepEqual(endpoints(env.root), ["TCP–UDP"]); // TCP–B+트리(DB)는 범주 밖이라 그리지 않는다
  assert.ok(!byClass(env.root, "guide-focus-map")[0].className.includes("is-tags"));
  assert.match(all(graphSection(env.root), (n) => n.tag === "h2")[0].textContent, /네트워크 · 노트 2개/);
  const back = backButton(env.root);
  assert.equal(back.hidden, false);
  assert.equal(back.tag, "button");
  assert.equal(back.focused, true); // 바뀐 그래프의 시작점으로 키보드 포커스
  back.listeners.click();
  assert.deepEqual(labels(env.root), ["전송", "DB", "네트워크", "태그 없음"]);
  assert.equal(back.hidden, true);
  assert.equal(tagNode(env.root, "네트워크").focused, true); // 연 태그로 포커스를 돌린다
});

test("범주 안 노트의 읽기 이름은 추천 순위가 아니라 노트와 점수·상태를 설명한다", async () => {
  const env = await guide();
  tagNode(env.root, "네트워크").listeners.click();
  assert.equal(nodes(env.root)[0].getAttribute("aria-label"), "TCP, 다시 볼 것, 학습 점수 40점");
  assert.equal(nodes(env.root)[1].getAttribute("aria-label"), "UDP, 최근 퀴즈 이해함, 학습 점수 61점");
});

test("여러 태그 노트는 각 범주에 한 번씩, 태그 없는 노트는 '태그 없음'에서 열리며 범주 안 노트 수 제한이 없다", async () => {
  const many = Array.from({ length: 12 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `노트 ${i}`, status: "unchecked",
    updated_after_check: false, score: 50 + i, tags: ["큰 태그"] }));
  const env = await guide({ notes: [...notes, ...many] });
  tagNode(env.root, "전송").listeners.click();
  assert.deepEqual(labels(env.root), ["TCP"]);
  backButton(env.root).listeners.click();
  tagNode(env.root, "태그 없음").listeners.click();
  assert.deepEqual(labels(env.root), ["태그 없는 노트"]);
  assert.equal(lines(env.root).length, 0);
  backButton(env.root).listeners.click();
  tagNode(env.root, "큰 태그").listeners.click();
  assert.equal(nodes(env.root).length, 12); // 상위 N개로 자르지 않는다
  assert.equal(byClass(env.root, "guide-more-notes").length, 0);
});

test("태그 없는 노트만 있으면 '태그 없음' 노드 하나, 단독 태그는 선 없이 노드 하나다", async () => {
  const none = await guide({ notes: notes.map((n) => ({ ...n, tags: [] })) });
  assert.deepEqual(labels(none.root), ["태그 없음"]);
  assert.equal(lines(none.root).length, 0);
  const solo = await guide({ notes: [notes[3]] });
  assert.deepEqual(labels(solo.root), ["DB"]);
  assert.equal(lines(solo.root).length, 0);
});

test("범주 노트가 많아 좁은 영역에 레이블을 놓을 수 없으면 그래프 높이를 늘려 칸 배치하고 레이블이 겹치지 않는다(모바일)", async () => {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const many = Array.from({ length: 12 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `아주 긴 노트 제목 ${i}`, status: "unchecked",
    updated_after_check: false, score: 50, tags: ["큰 태그"] }));
  const env = await guide({ notes: many }, [], { ResizeObserver });
  tagNode(env.root, "큰 태그").listeners.click();
  const canvas = canvasOf(env.root);
  canvas.rect = { left: 0, top: 0, width: 358, height: 290 };
  observers.forEach((o) => o.cb());
  const grown = parseFloat(canvas.style.minHeight);
  assert.ok(grown > 290, `min-height ${canvas.style.minHeight}`);
  canvas.rect = { left: 0, top: 0, width: 358, height: grown };
  observers.forEach((o) => o.cb());
  const { labelBox } = env.module("graph_layout.js");
  const items = byClass(env.root, "guide-focus-map")[0].children;
  const width = parseFloat(byClass(items[0], "guide-node-caption")[0].style.width);
  const boxes = items.map((li) => labelBox({ x: parseFloat(li.style.left), y: parseFloat(li.style.top) },
    parseFloat(li.children[0].style.vars["--guide-dot-size"]) / 2, byClass(li, "guide-node-caption")[0].dataset.side, { width, height: 36, gap: 6 }));
  boxes.forEach((a, i) => {
    assert.ok(a.left >= 0 && a.right <= 358 && a.top >= 0 && a.bottom <= grown, `레이블 ${i} 영역 밖`);
    boxes.forEach((b, j) => { if (j > i) assert.ok(!(a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom), `${i}·${j} 겹침`); });
  });
});

test("태그 그래프는 모든 태그 이름을 늘 보이고, 노트 그래프는 기존처럼 첫 제목만 늘 보인다(CSS)", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.match(css, /\.guide-focus-map\.is-tags li:not\(:first-child\) \.guide-map-node \.label\s*\{[^}]*display:\s*-webkit-box/);
  // 전역 button { display } 규칙이 hidden 속성을 이기지 않게(실제 브라우저에서 숨긴 뒤로가기가 보였다)
  assert.match(css, /\.guide-graph-back\[hidden\]\s*\{[^}]*display:\s*none/);
  assert.doesNotMatch(css, /\.guide-tag-list|\.guide-tag \{/); // 태그 버튼 목록 스타일 제거
});

test("이전 서버가 tags 없는 상태 응답을 주면 태그 그래프 대신 서버 업데이트 안내와 전체 노트 그래프를 보인다", async () => {
  const env = await guide({ notes: notes.map(({ tags, ...n }) => n) });
  const [notice] = all(graphSection(env.root), (n) => n.role === "status");
  assert.match(notice.textContent, /서버[\s\S]*(다시 시작|업데이트)/);
  assert.doesNotMatch(graphSection(env.root).textContent, /태그 없음/);
  assert.equal(nodes(env.root).length, 4); // 노트는 사라지지 않는다
  assert.ok(nodes(env.root).every((n) => n.tag === "a"));
  assert.equal(backButton(env.root).hidden, true);
});

test("학습 설정 화면은 없어지고 #/settings는 홈 그래프로 그린다", async () => {
  const env = await setup("#/settings");
  assert.notEqual(env.root.dataset.view, "settings");
  assert.ok(!env.pending.some((p) => p.url === "/api/study/profile"));
});

test("가이드 화면에는 노트 질문 폼이 없다(#/ask로 옮김)", async () => {
  const env = await guide();
  assert.equal(all(env.root, (n) => n.tag === "form").length, 0);
  assert.equal(byClass(env.root, "guide-ask-details").length, 0);
  assert.doesNotMatch(env.root.textContent, /내 노트에 질문하기/);
});

test("노트가 없으면 빈 노트 안내를 보인다", async () => {
  const env = await guide({ notes: [] });
  assert.equal(byClass(env.root, "guide-note-row").length, 0);
  assert.match(env.root.textContent, /아직 노트가 없습니다/);
});

// --- 2026-12-16 사용자 요청: 상태 요약·다음 학습은 지금 열린 그래프 범위를 따른다 ---
const overviewOf = (root) => byClass(root, "guide-status-overview")[0];
const ringLabel = (root) => byClass(overviewOf(root), "guide-share-ring")[0].getAttribute("aria-label");
const nextOf = (root) => byClass(root, "guide-next")[0];

test("상태 요약과 다음 학습은 열린 범위를 따른다: 전체 → 태그 → 뒤로(전체) → 태그 없음, 범위 이름을 화면·읽기 이름에 쓴다", async () => {
  const env = await guide();
  // 전체: (40+50+61+50)/4 = 50.25 → 50점, 다음 학습 = 서버 순서 첫 노트(TCP)
  assert.match(overviewOf(env.root).textContent, /전체 노트 · 노트 4개/);
  assert.match(ringLabel(env.root), /^전체 노트 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 노트[\s\S]*TCP/);
  tagNode(env.root, "네트워크").listeners.click();
  assert.match(overviewOf(env.root).textContent, /네트워크 태그 · 노트 2개/);
  assert.match(ringLabel(env.root), /^네트워크 태그 노트 2개의 학습 점수 평균 51점/); // (40+61)/2
  assert.match(nextOf(env.root).textContent, /다음 학습 · 네트워크 태그[\s\S]*TCP/);
  backButton(env.root).listeners.click();
  assert.match(ringLabel(env.root), /^전체 노트 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 노트[\s\S]*TCP/);
  tagNode(env.root, "DB").listeners.click(); // 한 노트 범주의 다음 학습은 그 노트
  assert.match(nextOf(env.root).textContent, /다음 학습 · DB 태그[\s\S]*B\+ 트리/);
  backButton(env.root).listeners.click();
  tagNode(env.root, "태그 없음").listeners.click();
  assert.match(overviewOf(env.root).textContent, /태그 없음 · 노트 1개/);
  assert.match(ringLabel(env.root), /^태그 없는 노트 1개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 태그 없음[\s\S]*태그 없는 노트/);
  assert.doesNotMatch(nextOf(env.root).textContent, /TCP/);
  // 상태 요약·다음 학습은 같은 자리(그래프 앞·뒤)에서 바뀐다
  assert.deepEqual(byClass(env.root, "guide-overview")[0].children.map((c) => c.className),
    ["guide-hero", "guide-status-overview", "guide-notes", "guide-next is-compact"]);
});

test("이전 서버(tags 없음) 전체 노트 그래프에서도 상태 요약은 전체 범위다", async () => {
  const env = await guide({ notes: notes.map(({ tags, ...n }) => n) });
  assert.match(ringLabel(env.root), /^전체 노트 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 노트/);
});

// --- 2026-12-16 사용자 요청: 노트 그래프 칸 배치는 칸 안에서 노드마다 결정적으로 조금씩 어긋나게(균일 격자 느낌 완화) ---
const llm = Array.from({ length: 11 }, (_, i) => ({ id: `llm${i}`.padEnd(24, "x"), title: `LLM 노트 제목 ${i + 1}`,
  status: "unchecked", updated_after_check: false, score: 40 + i, tags: ["LLM"] }));
const llmLinks = [[0, 1, 0.9], [1, 2, 0.85], [3, 7, 0.8]].map(([a, b, score]) => ({ source: llm[a].id, target: llm[b].id, score }));

async function llmGraph(area) {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const env = await guide({ notes: llm }, llmLinks, { ResizeObserver });
  tagNode(env.root, "LLM").listeners.click();
  const canvas = canvasOf(env.root);
  canvas.rect = { left: 0, top: 0, ...area };
  observers.forEach((o) => o.cb());
  const grown = parseFloat(canvas.style.minHeight) || area.height;
  canvas.rect = { left: 0, top: 0, width: area.width, height: Math.max(area.height, grown) };
  observers.forEach((o) => o.cb());
  const items = byClass(env.root, "guide-focus-map")[0].children;
  const points = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top),
    r: parseFloat(li.children[0].style.vars["--guide-dot-size"]) / 2 }));
  return { env, observers, canvas, items, points, height: canvas.rect.height };
}

for (const area of [{ width: 470, height: 270 }, { width: 358, height: 290 }]) {
  test(`노트 11개 칸 배치(${area.width}×${area.height})는 균일 격자가 아니고 노드별로 결정적이며 점·레이블이 겹치거나 영역 밖으로 나가지 않는다`, async () => {
    const a = await llmGraph(area);
    const xs = new Set(a.points.map((p) => p.x.toFixed(1))), ys = new Set(a.points.map((p) => p.y.toFixed(1)));
    assert.ok(xs.size >= 6 && ys.size >= 6, `x ${[...xs]} / y ${[...ys]}`); // 세 열·네 줄 반복이 아니다
    // 같은 데이터·크기면 다시 그려도, 화면을 새로 열어도 같은 자리(난수 없음)
    a.observers.forEach((o) => o.cb());
    const again = byClass(a.env.root, "guide-focus-map")[0].children.map((li) => [li.style.left, li.style.top]);
    assert.deepEqual(again, a.items.map((li) => [li.style.left, li.style.top]));
    const b = await llmGraph(area);
    assert.deepEqual(b.points, a.points);
    const { labelBox } = a.env.module("graph_layout.js");
    const width = parseFloat(byClass(a.items[0], "guide-node-caption")[0].style.width);
    const boxes = a.items.map((li, i) => labelBox(a.points[i], a.points[i].r, byClass(li, "guide-node-caption")[0].dataset.side,
      { width, height: 36, gap: 6 }));
    const hit = (p) => ({ left: p.x - 1.25 * p.r, top: p.y - 1.25 * p.r, right: p.x + 1.25 * p.r, bottom: p.y + 1.25 * p.r });
    const over = (u, v) => u.left < v.right && v.left < u.right && u.top < v.bottom && v.top < u.bottom;
    boxes.forEach((box, i) => {
      assert.ok(box.left >= 0 && box.top >= 0 && box.right <= area.width && box.bottom <= a.height, `레이블 ${i} 영역 밖`);
      boxes.forEach((o, j) => { if (j > i) assert.ok(!over(box, o), `레이블 ${i}·${j} 겹침`); });
      a.points.forEach((p, j) => assert.ok(!over(box, hit(p)), `레이블 ${i}이 점 ${j}을 가림`));
    });
    a.points.forEach((p, i) => {
      const h = hit(p);
      assert.ok(h.left >= 0 && h.top >= 0 && h.right <= area.width && h.bottom <= a.height, `점 ${i} 영역 밖`);
      a.points.forEach((q, j) => { if (j > i) assert.ok(!over(h, hit(q)), `점 ${i}·${j} 겹침`); });
    });
    // 유사도 선 끝은 그대로 노드 중심
    const centers = new Set(a.points.map((p) => `${p.x},${p.y}`));
    assert.equal(lines(a.env.root).length, 3);
    for (const l of lines(a.env.root)) {
      assert.ok(centers.has(`${Number(l.getAttribute("x1"))},${Number(l.getAttribute("y1"))}`));
      assert.ok(centers.has(`${Number(l.getAttribute("x2"))},${Number(l.getAttribute("y2"))}`));
    }
  });
}
