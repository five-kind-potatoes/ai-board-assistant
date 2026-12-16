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
  assert.deepEqual(labels(env.root), ["전송", "DB", "네트워크", "Page Flags 없음"]); // 40, 50, 50.5 / Page Flags 없음은 별도 범주로 마지막
  const net = tagNode(env.root, "네트워크");
  assert.equal(net.tag, "button");
  assert.equal(net.type, "button");
  const { scoreColor } = env.module("guide.js");
  assert.equal(net.style.vars["--guide-temp"], scoreColor(50.5)); // (40+61)/2
  assert.equal(byClass(net, "guide-node-score")[0].textContent, "51점");
  assert.equal(net.getAttribute("aria-label"), "네트워크 Page Flag, Notebook 2개, 평균 학습 점수 51점");
  assert.equal(tagNode(env.root, "Page Flags 없음").getAttribute("aria-label"), "Page Flags 없음, Notebook 1개, 평균 학습 점수 50점");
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
  assert.equal(tagNode(env.root, "DB").getAttribute("aria-label"), "DB Page Flag, Notebook 2개, 평균 학습 점수 50점"); // 같은 태그 두 번은 한 번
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
  assert.match(all(graphSection(env.root), (n) => n.tag === "h2")[0].textContent, /네트워크 · Notebook 2개/);
  const back = backButton(env.root);
  assert.equal(back.hidden, false);
  assert.equal(back.tag, "button");
  assert.equal(back.focused, true); // 바뀐 그래프의 시작점으로 키보드 포커스
  back.listeners.click();
  assert.deepEqual(labels(env.root), ["전송", "DB", "네트워크", "Page Flags 없음"]);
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
  tagNode(env.root, "Page Flags 없음").listeners.click();
  assert.deepEqual(labels(env.root), ["태그 없는 노트"]);
  assert.equal(lines(env.root).length, 0);
  backButton(env.root).listeners.click();
  tagNode(env.root, "큰 태그").listeners.click();
  assert.equal(nodes(env.root).length, 12); // 상위 N개로 자르지 않는다
  assert.equal(byClass(env.root, "guide-more-notes").length, 0);
});

test("태그 없는 노트만 있으면 '태그 없음' 노드 하나, 단독 태그는 선 없이 노드 하나다", async () => {
  const none = await guide({ notes: notes.map((n) => ({ ...n, tags: [] })) });
  assert.deepEqual(labels(none.root), ["Page Flags 없음"]);
  assert.equal(lines(none.root).length, 0);
  const solo = await guide({ notes: [notes[3]] });
  assert.deepEqual(labels(solo.root), ["DB"]);
  assert.equal(lines(solo.root).length, 0);
});

// 그래프 배치 개편(2026-12-16): 이전에는 숨은 레이블까지 전부 비중첩이어야 해서 이 경우 칸 배치(관계 없음)로 바꿨다.
// 이제 노트 그래프는 칸 배치 없이 한 배율 힘 배치이고, 필요하면 높이만 늘린다(규칙은 assertNoteView).
test("범주 노트가 많아도(긴 제목 12개, 모바일) 칸 배치 없이 한 배율 힘 배치로 누름 영역·첫 제목·영역 규칙을 지킨다", async () => {
  const many = Array.from({ length: 12 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `아주 긴 노트 제목 ${i}`, status: "unchecked",
    updated_after_check: false, score: 50, tags: ["큰 태그"] }));
  assertNoteView(await noteView(many, [], { width: 358, height: 290 }, "큰 태그"), many, []);
});
test("태그 그래프는 모든 태그 이름을 늘 보이고, 노트 그래프는 기존처럼 첫 제목만 늘 보인다(CSS)", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.match(css, /\.guide-focus-map\.is-tags li:not\(:first-child\) \.guide-map-node \.label\s*\{[^}]*display:\s*-webkit-box/);
  // 전역 button { display } 규칙이 hidden 속성을 이기지 않게(실제 브라우저에서 숨긴 뒤로가기가 보였다)
  assert.match(css, /\.guide-graph-back\[hidden\]\s*\{[^}]*display:\s*none/);
  assert.doesNotMatch(css, /\.guide-tag-list|\.guide-tag \{/); // 태그 버튼 목록 스타일 제거
});

test("이전 서버가 tags 없는 상태 응답을 주면 태그 그래프 대신 서버 업데이트 안내와 전체 Notebook 그래프를 보인다", async () => {
  const env = await guide({ notes: notes.map(({ tags, ...n }) => n) });
  const [notice] = all(graphSection(env.root), (n) => n.role === "status");
  assert.match(notice.textContent, /서버[\s\S]*(다시 시작|업데이트)/);
  assert.doesNotMatch(graphSection(env.root).textContent, /Page Flags 없음/);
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
  assert.match(env.root.textContent, /아직 Notebook이 없습니다/);
});

// --- 2026-12-16 사용자 요청: 상태 요약·다음 학습은 지금 열린 그래프 범위를 따른다 ---
const overviewOf = (root) => byClass(root, "guide-status-overview")[0];
const ringLabel = (root) => byClass(overviewOf(root), "guide-share-ring")[0].getAttribute("aria-label");
const nextOf = (root) => byClass(root, "guide-next")[0];

test("상태 요약과 다음 학습은 열린 범위를 따른다: 전체 → 태그 → 뒤로(전체) → 태그 없음, 범위 이름을 화면·읽기 이름에 쓴다", async () => {
  const env = await guide();
  // 전체: (40+50+61+50)/4 = 50.25 → 50점, 다음 학습 = 서버 순서 첫 노트(TCP)
  assert.match(overviewOf(env.root).textContent, /전체 Notebook · Notebook 4개/);
  assert.match(ringLabel(env.root), /^전체 Notebook 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 Notebook[\s\S]*TCP/);
  tagNode(env.root, "네트워크").listeners.click();
  assert.match(overviewOf(env.root).textContent, /네트워크 Page Flag · Notebook 2개/);
  assert.match(ringLabel(env.root), /^네트워크 Page Flag Notebook 2개의 학습 점수 평균 51점/); // (40+61)/2
  assert.match(nextOf(env.root).textContent, /다음 학습 · 네트워크 Page Flag[\s\S]*TCP/);
  backButton(env.root).listeners.click();
  assert.match(ringLabel(env.root), /^전체 Notebook 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 Notebook[\s\S]*TCP/);
  tagNode(env.root, "DB").listeners.click(); // 한 노트 범주의 다음 학습은 그 노트
  assert.match(nextOf(env.root).textContent, /다음 학습 · DB Page Flag[\s\S]*B\+ 트리/);
  backButton(env.root).listeners.click();
  tagNode(env.root, "Page Flags 없음").listeners.click();
  assert.match(overviewOf(env.root).textContent, /Page Flags 없음 · Notebook 1개/);
  assert.match(ringLabel(env.root), /^Page Flags 없는 Notebook 1개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · Page Flags 없음[\s\S]*태그 없는 노트/);
  assert.doesNotMatch(nextOf(env.root).textContent, /TCP/);
  // 상태 요약·다음 학습은 같은 자리(그래프 앞·뒤)에서 바뀐다
  assert.deepEqual(byClass(env.root, "guide-overview")[0].children.map((c) => c.className),
    ["guide-hero", "guide-status-overview", "guide-notes", "guide-next is-compact"]);
});

test("이전 서버(tags 없음) 전체 Notebook 그래프에서도 상태 요약은 전체 범위다", async () => {
  const env = await guide({ notes: notes.map(({ tags, ...n }) => n) });
  assert.match(ringLabel(env.root), /^전체 Notebook 4개의 학습 점수 평균 50점/);
  assert.match(nextOf(env.root).textContent, /다음 학습 · 전체 Notebook/);
});

// 2026-12-16 칸 배치 지터(균일 격자 완화)는 배치 개편으로 노트 그래프에서 칸 배치 자체가 없어져 함께 지웠다.
// 그 테스트가 지키던 결정성·영역·점 비중첩·선 끝 = 노드 중심은 아래에서 그대로 확인한다.
const llm = Array.from({ length: 11 }, (_, i) => ({ id: `llm${i}`.padEnd(24, "x"), title: `LLM 노트 제목 ${i + 1}`,
  status: "unchecked", updated_after_check: false, score: 40 + i, tags: ["LLM"] }));
const llmLinks = [[0, 1, 0.9], [1, 2, 0.85], [3, 7, 0.8]].map(([a, b, score]) => ({ source: llm[a].id, target: llm[b].id, score }));
for (const area of [{ width: 470, height: 270 }, { width: 358, height: 290 }]) {
  test(`노트 11개(${area.width}×${area.height})는 다시 그리거나 다시 열어도 같은 자리이고, 규칙을 지키며 선 끝은 노드 중심이다`, async () => {
    const a = await noteView(llm, llmLinks, area, "LLM");
    assertNoteView(a, llm, llmLinks);
    const before = byClass(a.env.root, "guide-focus-map")[0].children.map((li) => [li.style.left, li.style.top]);
    a.observers.forEach((o) => o.cb()); // 같은 크기로 다시 그려도 그대로
    const b = await noteView(llm, llmLinks, area, "LLM");
    assert.deepEqual(b.points, a.points);
    assert.deepEqual(byClass(a.env.root, "guide-focus-map")[0].children.map((li) => [li.style.left, li.style.top]), before);
    const centers = new Set(a.points.map((p) => `${p.x},${p.y}`));
    assert.equal(lines(a.env.root).length, 3);
    for (const l of lines(a.env.root)) {
      assert.ok(centers.has(`${Number(l.getAttribute("x1"))},${Number(l.getAttribute("y1"))}`));
      assert.ok(centers.has(`${Number(l.getAttribute("x2"))},${Number(l.getAttribute("y2"))}`));
    }
  });
}

// 수정 Task 2(2026-12-16): 가이드 그래프도 중요도가 가장 큰 노드를 영역 가운데(회전·맞춤 뒤에도)에 둔다. 동점은 id 오름차순.
// 태그 그래프의 중요도는 태그 선 수가 아니라 그 태그를 가진 실제 노트 수(members.length)다. DOM(Tab) 순서는 그대로다.
const centerOf = (root) => {
  const items = byClass(root, "guide-focus-map")[0].children;
  return items.filter((li) => Math.abs(parseFloat(li.style.left) - 300) < 0.11 && Math.abs(parseFloat(li.style.top) - 200) < 0.11)
    .map((li) => byClass(li, "label")[0].textContent);
};
const note = (c, tags, score = 50) => ({ id: id(c), title: `노트 ${c}`, status: "unchecked", updated_after_check: false, score, tags });

test("태그 그래프는 공유 노트 수가 가장 많은 태그를 가운데에 두고, 태그 선이 더 많은 태그와 혼동하지 않는다", async () => {
  const list = [note("a", ["많음"], 70), note("b", ["많음"], 70), note("c", ["많음"], 70),
    note("d", ["허브", "x", "y"], 40), note("e", ["허브", "z"], 40)];
  const env = await guide({ notes: list });
  assert.deepEqual(centerOf(env.root), ["많음"]); // 허브: 노트 2개·태그 선 3개, 많음: 노트 3개·태그 선 0개
  assert.equal(labels(env.root)[0], "허브"); // DOM 순서는 점수 낮은 순 그대로
});

test("태그 그래프 동점(공유 노트 수 같음)은 태그 id 오름차순으로 고른다", async () => {
  const env = await guide({ notes: [note("a", ["나"], 40), note("b", ["가"], 60), note("c", ["다"], 50)] });
  assert.deepEqual(centerOf(env.root), ["가"]);
});

test("노트 그래프는 범주 안 유효한 연결이 가장 많은 노트를 가운데에 두고, 범주 밖 연결은 세지 않는다", async () => {
  const list = [note("a", ["T"], 40), note("b", ["T"], 45), note("c", ["T"], 50), note("d", ["T"], 55), note("e", ["U"], 60)];
  const links = [{ source: id("c"), target: id("a"), score: 0.9 }, { source: id("c"), target: id("d"), score: 0.85 },
    { source: id("b"), target: id("e"), score: 0.95 }, { source: id("b"), target: id("e"), score: 0.95 }];
  const env = await guide({ notes: list }, links);
  tagNode(env.root, "T").listeners.click();
  assert.deepEqual(centerOf(env.root), ["노트 c"]);
  assert.deepEqual(labels(env.root), ["노트 a", "노트 b", "노트 c", "노트 d"]); // DOM(Tab) 순서 유지
});

test("노트 그래프 연결이 없으면 id가 가장 작은 노트가 가운데이고, 모바일 크기로 바뀌어도 가운데다", async () => {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const list = [note("c", ["T"], 40), note("b", ["T"], 50), note("d", ["T"], 60)];
  const env = await guide({ notes: list }, [], { ResizeObserver });
  tagNode(env.root, "T").listeners.click();
  assert.deepEqual(centerOf(env.root), ["노트 b"]);
  canvasOf(env.root).rect = { left: 0, top: 0, width: 358, height: 290 };
  observers.forEach((o) => o.cb());
  const at = byClass(env.root, "guide-focus-map")[0].children[1].style;
  assert.deepEqual([parseFloat(at.left), parseFloat(at.top)], [179, 145]);
});

// 2번 보완(2026-12-16): 레이블을 놓을 수 없어 칸 배치로 넘어가도 중요도 중심 노드는 (늘어난) 그래프 영역 정가운데다.
// 나머지 노드는 가운데 자리를 비운 칸에 기존 순서대로 놓이고, 점·호버 확대·레이블은 서로 겹치지 않고 영역 안이다.
async function narrowGrid(list, links) {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const env = await guide({ notes: list }, links, { ResizeObserver });
  return { env, observers };
}
function gridSnapshot(env, observers, open) {
  if (open) tagNode(env.root, open).listeners.click();
  const canvas = canvasOf(env.root);
  canvas.rect = { left: 0, top: 0, width: 358, height: 290 };
  observers.forEach((o) => o.cb());
  const grown = parseFloat(canvas.style.minHeight);
  assert.ok(grown > 290, `칸 배치로 높이를 늘린다: min-height ${canvas.style.minHeight}`);
  canvas.rect = { left: 0, top: 0, width: 358, height: grown };
  observers.forEach((o) => o.cb());
  const items = byClass(env.root, "guide-focus-map")[0].children;
  return { grown, items, points: items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top),
    r: parseFloat(li.children[0].style.vars["--guide-dot-size"]) / 2, name: byClass(li, "label")[0].textContent,
    side: byClass(li, "guide-node-caption")[0].dataset.side })), width: parseFloat(byClass(items[0], "guide-node-caption")[0].style.width) };
}
function assertGridClear(env, { grown, points, width }) {
  const { labelBox } = env.module("graph_layout.js");
  const hover = (p) => ({ left: p.x - 1.25 * p.r, top: p.y - 1.25 * p.r, right: p.x + 1.25 * p.r, bottom: p.y + 1.25 * p.r });
  const lap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const boxes = points.map((p) => labelBox(p, p.r, p.side, { width, height: 36, gap: 6 }));
  const corner = { left: 0, top: grown - 30, right: 100, bottom: grown };
  boxes.forEach((a, i) => {
    assert.ok(a.left >= 0 && a.right <= 358 && a.top >= 0 && a.bottom <= grown, `레이블 ${i} 영역 밖`);
    assert.ok(!lap(a, corner), `레이블 ${i}이 순서 표시를 덮음`);
    points.forEach((p, j) => assert.ok(!lap(a, hover(p)), `레이블 ${i}이 점 ${j}을 가림`));
    boxes.forEach((b, j) => { if (j > i) assert.ok(!lap(a, b), `레이블 ${i}·${j} 겹침`); });
  });
  points.forEach((p, i) => points.forEach((q, j) => { if (j > i) assert.ok(!lap(hover(p), hover(q)), `점 ${i}·${j} 겹침`); }));
}

// 배치 개편 뒤 노트 그래프는 칸 배치가 없다: 같은 좁은 화면에서 중심 노트가 (필요하면 늘린) 영역 정가운데인지 본다.
test("좁은 가이드 노트 그래프에서도 유효 연결이 가장 많은 노트가 영역 정가운데이고 누름 영역·첫 제목 규칙을 지킨다", async () => {
  const list = Array.from({ length: 12 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `아주 긴 노트 제목 ${i}`,
    status: "unchecked", updated_after_check: false, score: 40 + i, tags: ["큰 태그"] }));
  const hub = list[10].id; // 점수 순서로는 가운데가 아닌 노트
  const links = [0, 2, 9, 11].map((i) => ({ source: hub, target: list[i].id, score: 0.85 }));
  const view = await noteView(list, links, { width: 358, height: 290 }, "큰 태그");
  const center = view.points.find((p) => p.id === hub);
  assert.deepEqual([center.x, center.y], [179, view.height / 2]);
  assertNoteView(view, list, links);
});

test("좁은 가이드 태그 그래프가 칸 배치로 넘어가도 멤버 노트가 가장 많은 태그가 영역 정가운데이고 겹치지 않는다", async () => {
  const list = Array.from({ length: 12 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `노트 ${i}`,
    status: "unchecked", updated_after_check: false, score: 40 + i, tags: [`아주 긴 태그 이름 ${i}`] }));
  list.push(...[1, 2].map((k) => ({ ...list[9], id: String(90 + k).padStart(24, "0") }))); // 태그 9: 노트 3개
  const { env, observers } = await narrowGrid(list, []);
  const snap = gridSnapshot(env, observers);
  const center = snap.points.find((p) => p.name === "아주 긴 태그 이름 9");
  assert.deepEqual([center.x, center.y], [179, snap.grown / 2]);
  assert.equal(snap.points.length, 12);
  assertGridClear(env, snap);
});

// 수정 Task 3(2026-12-16): 가이드 점 크기 = 중요도(노트: 범주 안 유효 연결 수, 태그: 노트 수). 학습 점수·순서는 온도 색만.
const dotSizes = (root) => nodes(root).map((n) => n.style.vars["--guide-dot-size"]);
test("가이드 노트 점 크기는 범주 안 연결 수를 따르고 점수 순서와 무관하다(0개·동률은 같은 최소 크기)", async () => {
  const list = [note("a", ["T"], 10), note("b", ["T"], 20), note("c", ["T"], 30), note("d", ["T"], 40), note("e", ["T"], 50), note("f", ["T"], 60)];
  const links = [["e", "a"], ["e", "b"], ["e", "c"], ["e", "d"], ["b", "c"], ["a", "z"]].map(([s, t]) => ({ source: id(s), target: id(t), score: 0.85 }));
  const env = await guide({ notes: list }, links);
  tagNode(env.root, "T").listeners.click();
  const [a, b, c, d, e, f] = dotSizes(env.root).map(parseFloat);
  assert.ok(e > b && b === c && c > a && a === d && d > f, [a, b, c, d, e, f].join(","));
  assert.equal(f, 7); // 연결 0개
  assert.ok(e <= 15);
  const none = await guide({ notes: list }, []);
  tagNode(none.root, "T").listeners.click();
  assert.deepEqual(dotSizes(none.root), Array(6).fill("7px")); // 전체 동률(연결 없음)
});

test("가이드 태그 점 크기는 태그 선 수가 아니라 그 태그의 노트 수를 따른다", async () => {
  const list = [note("a", ["많음"], 70), note("b", ["많음"], 70), note("c", ["많음"], 70),
    note("d", ["허브", "x", "y"], 40), note("e", ["허브", "z"], 40)];
  const env = await guide({ notes: list });
  const size = (name) => parseFloat(tagNode(env.root, name).style.vars["--guide-dot-size"]);
  assert.ok(size("많음") > size("허브") && size("허브") > size("x"), `${size("많음")} ${size("허브")} ${size("x")}`);
  assert.equal(size("x"), size("z"));
  assert.ok(size("많음") <= 15);
});

// 그래프 배치 개편(2026-12-16): 가이드 노트 그래프는 힘 배치(+중심 둘레 퍼뜨리기)를 한 배율로 그대로 그린다.
// 숨은 레이블 전부를 장애물로 보는 회전·축소 후보와 칸 배치·지터를 쓰지 않고, 늘 보이는 첫 제목만 점·순서 표시와 겹치지 않게 놓는다.
// 누름 영역(지름 = 점 지름 × 2)끼리는 겹치지 않으며, 맞춤 배율로 안 되면 그래프 높이를 늘린다(가로 폭은 화면 그대로).
const LLM_LINKS = [["n02","n03",0.8951],["n03","n06",0.8949],["n02","n06",0.8927],["n00","n01",0.8899],["n01","n02",0.8894],["n06","n07",0.8882],["n00","n07",0.8862],["n02","n05",0.8822],["n05","n06",0.8785],["n05","n10",0.8726],["n02","n07",0.8715],["n03","n04",0.8696],["n01","n06",0.8683],["n08","n12",0.8682],["n03","n05",0.8667],["n06","n12",0.8661],["n01","n05",0.8646],["n01","n07",0.8641],["n02","n04",0.8596],["n03","n07",0.8566],["n00","n02",0.8547],["n05","n07",0.8527],["n04","n05",0.8496],["n04","n06",0.8487],["n01","n03",0.8464],["n05","n12",0.8333],["n00","n06",0.8317],["n10","n12",0.8294],["n02","n12",0.8282],["n01","n04",0.8272],["n03","n12",0.8264],["n00","n05",0.8248],["n06","n10",0.8172],["n06","n08",0.8163],["n01","n12",0.8142],["n04","n07",0.8131],["n07","n12",0.8122],["n04","n10",0.8104],["n04","n12",0.8092],["n02","n10",0.809],["n00","n03",0.8025],["n00","n12",0.8012],["n03","n10",0.8012],["n01","n10",0.7867],["n00","n04",0.7825],["n08","n10",0.7752],["n02","n08",0.7723],["n03","n08",0.7714]]
  .map(([a, b, score]) => ({ source: a.padEnd(24, "x"), target: b.padEnd(24, "x"), score }));
const llmNotes = () => Array.from({ length: 13 }, (_, i) => `n${String(i).padStart(2, "0")}`).filter((n) => n !== "n09" && n !== "n11")
  .map((n, i) => ({ id: n.padEnd(24, "x"), title: `실제 LLM 노트 제목 ${n}`, status: "unchecked", updated_after_check: false, score: 40 + i, tags: ["LLM"] }));

async function noteView(list, links, area, open) {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const env = await guide({ notes: list }, links, { ResizeObserver });
  tagNode(env.root, open).listeners.click();
  const canvas = canvasOf(env.root);
  canvas.rect = { left: 0, top: 0, ...area };
  observers.forEach((o) => o.cb());
  const grown = parseFloat(canvas.style.minHeight) || area.height;
  if (grown > area.height) { canvas.rect = { left: 0, top: 0, width: area.width, height: grown }; observers.forEach((o) => o.cb()); }
  const items = byClass(env.root, "guide-focus-map")[0].children;
  const points = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top), r: parseFloat(li.children[0].style.vars["--guide-dot-size"]) / 2,
    side: byClass(li, "guide-node-caption")[0].dataset.side, id: li.children[0].href.split("/").pop() }));
  return { env, canvas, observers, points, width: area.width, height: grown, labelWidth: parseFloat(byClass(items[0], "guide-node-caption")[0].style.width) };
}
function assertNoteView({ env, points, width, height, labelWidth }, list, links) {
  const m = env.module("graph_layout.js");
  // 한 배율의 힘 배치 그대로: 화면 좌표 = 영역 가운데 + 배율 × 배치 좌표(회전·칸 배치 없음)
  const ids = list.map((n) => n.id), deg = m.linkCounts(ids, links), c = m.centerId(ids, (id) => deg.get(id));
  const layout = m.layoutGraph(ids, links, 0.6, c, { spread: true }).positions;
  const far = ids.reduce((a, b) => (Math.hypot(layout.get(b).x, layout.get(b).y) > Math.hypot(layout.get(a).x, layout.get(a).y) ? b : a));
  const k = points.find((p) => p.id === far), s = Math.hypot(k.x - width / 2, k.y - height / 2) / Math.hypot(layout.get(far).x, layout.get(far).y);
  for (const p of points) {
    const q = layout.get(p.id);
    assert.ok(Math.abs(p.x - (width / 2 + s * q.x)) < 0.2 && Math.abs(p.y - (height / 2 + s * q.y)) < 0.2, `${p.id} 한 배율 힘 배치가 아니다`);
  }
  const center = points.find((p) => p.id === c);
  assert.deepEqual([center.x, center.y], [width / 2, height / 2]);
  // 누름 영역(반지름 = 점 지름)끼리 겹치지 않고, 점은 영역 안
  points.forEach((p, i) => {
    assert.ok(p.x - p.r >= 0 && p.x + p.r <= width && p.y - p.r >= 0 && p.y + p.r <= height, `점 ${i} 영역 밖`);
    points.forEach((q, j) => { if (j > i) assert.ok(Math.hypot(p.x - q.x, p.y - q.y) >= 2 * p.r + 2 * q.r - 0.2, `누름 영역 ${i}·${j} 겹침`); });
  });
  // 늘 보이는 첫 제목만: 영역 안, 어떤 점(호버 확대)·왼쪽 아래 순서 표시와도 겹치지 않는다. 나머지 레이블은 영역 안이면 된다.
  const lap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const label = { width: labelWidth, height: 36, gap: 6 };
  const boxes = points.map((p) => m.labelBox(p, p.r, p.side, label));
  boxes.forEach((b, i) => assert.ok(b.left >= 0 && b.right <= width && b.top >= 0 && b.bottom <= height, `레이블 ${i} 영역 밖`));
  points.forEach((q, j) => { if (j) assert.ok(!lap(boxes[0], { left: q.x - 1.25 * q.r, top: q.y - 1.25 * q.r, right: q.x + 1.25 * q.r, bottom: q.y + 1.25 * q.r }), `첫 제목이 점 ${j}을 가림`); });
  assert.ok(!lap(boxes[0], { left: 0, top: height - 30, right: 100, bottom: height }), "첫 제목이 순서 표시를 덮음");
  assert.deepEqual(points.map((p) => p.id), ids); // DOM(Tab) 순서
}

for (const area of [{ width: 533, height: 270 }, { width: 358, height: 290 }]) {
  test(`실제 LLM 범주(노트 11개·연결 48개) ${area.width}×${area.height}: 칸 배치 없이 한 배율 힘 배치로 그리고 첫 제목·누름 영역 규칙을 지킨다`, async () => {
    const list = llmNotes(), links = LLM_LINKS.filter((l) => list.some((n) => n.id === l.source) && list.some((n) => n.id === l.target));
    const view = await noteView(list, links, area, "LLM");
    assertNoteView(view, list, links);
  });
}

const manyNotes = () => Array.from({ length: 24 }, (_, i) => ({ id: `m${String(i).padStart(2, "0")}`.padEnd(24, "x"), title: `아주 긴 노트 제목 ${i}`,
  status: "unchecked", updated_after_check: false, score: 50, tags: ["큰 태그"] }));
test("노트가 많아 맞춤 배율로는 누름 영역이 겹치면 가로 폭은 두고 그래프 높이를 늘려 같은 규칙을 지킨다(모바일)", async () => {
  const base = manyNotes(), list = [...base.slice(1, 6), base[0], ...base.slice(6)]; // 중심(m00)은 첫 노드가 아니다
  const links = base.slice(1, 8).map((n) => ({ source: base[0].id, target: n.id, score: 0.9 }));
  const view = await noteView(list, links, { width: 358, height: 200 }, "큰 태그");
  assert.ok(view.height > 200, `높이를 늘린다: ${view.height}`);
  assertNoteView(view, list, links);
});

test("폭이 모자라 첫 제목 자리가 없으면(중심이 첫 노드, 이웃 7개가 둘러쌈) 누름 영역 규칙만 지키고 첫 제목은 뒤에 그려지는 점들 아래에 둔다", async () => {
  const list = manyNotes(), links = list.slice(1, 8).map((n) => ({ source: list[0].id, target: n.id, score: 0.9 }));
  const view = await noteView(list, links, { width: 358, height: 200 }, "큰 태그");
  assert.ok(view.height > 200);
  const { points, labelWidth, env } = view;
  points.forEach((p, i) => points.forEach((q, j) => { if (j > i) assert.ok(Math.hypot(p.x - q.x, p.y - q.y) >= 2 * p.r + 2 * q.r - 0.2, `누름 영역 ${i}·${j} 겹침`); }));
  const box = env.module("graph_layout.js").labelBox(points[0], points[0].r, points[0].side, { width: labelWidth, height: 36, gap: 6 });
  assert.ok(box.left >= 0 && box.right <= 358 && box.top >= 0 && box.bottom <= view.height, "첫 제목도 영역 안");
  assert.equal(points[0].id, list[0].id); // 첫 제목의 노드가 DOM 맨 앞이라 다른 점(뒤 형제)이 그 위에 그려진다
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.doesNotMatch(css, /\.guide-node-caption\s*\{[^}]*z-index/); // 캡션 자체를 점 위로 올리지 않는다(호버·포커스 때만 li가 올라온다)
});

// Mavuika P2(2026-12-16): 모바일 390×844의 가이드 그래프 영역 358×290, 같은 태그 노트 19개(id 오름차순)가 이웃끼리 0.9 사슬이면
// 누름 영역을 떼는 데 필요한 배율(≈0.197)이 가로 폭으로 낼 수 있는 배율(≈0.168)보다 커서, 맞춤 배율 그대로는 누름 영역이 겹쳤다
// (마지막 두 노트 중심 거리 15.99px < 18.80px, min-height 없음). 칸 배치 없이 겹침을 풀고 높이를 늘려야 한다.
test("폭이 모자라 맞춤 배율로 누름 영역을 뗄 수 없으면(모바일 358×290, 사슬 19개) 국소 조정(필요하면 높이 증가)으로 겹침을 풀고 중심·순서·선 끝을 지킨다", async () => {
  const list = Array.from({ length: 19 }, (_, i) => ({ id: String(i).padStart(24, "0"), title: `노트 ${i}`, status: "unchecked",
    updated_after_check: false, score: 50, tags: ["T"] }));
  const links = list.slice(1).map((n, i) => ({ source: list[i].id, target: n.id, score: 0.9 }));
  const view = await noteView(list, links, { width: 358, height: 290 }, "T");
  const { points, env, width, height, labelWidth } = view;
  // 국소 조정으로 풀리면 높이는 그대로일 수 있다(늘어나면 min-height로 알린다): 점은 늘 영역 안이어야 한다.
  assert.equal(view.canvas.style.minHeight || "", height > 290 ? `${height}px` : "");
  points.forEach((p, i) => {
    assert.ok(p.x - p.r >= 0 && p.x + p.r <= width && p.y - p.r >= 0 && p.y + p.r <= height, `점 ${i} 영역 밖`);
    points.forEach((q, j) => { if (j > i) assert.ok(Math.hypot(p.x - q.x, p.y - q.y) >= 2 * p.r + 2 * q.r - 0.2, `누름 영역 ${i}·${j} 겹침 ${Math.hypot(p.x - q.x, p.y - q.y).toFixed(2)} < ${(2 * p.r + 2 * q.r).toFixed(2)}`); });
  });
  const m = env.module("graph_layout.js");
  const ids = list.map((n) => n.id), deg = m.linkCounts(ids, links), c = m.centerId(ids, (id) => deg.get(id));
  const center = points.find((p) => p.id === c);
  assert.deepEqual([center.x, center.y], [width / 2, height / 2]);
  assert.deepEqual(points.map((p) => p.id), ids); // DOM(Tab) 순서
  const label = { width: labelWidth, height: 36, gap: 6 };
  for (const p of points) { const b = m.labelBox(p, p.r, p.side, label); assert.ok(b.left >= 0 && b.right <= width && b.top >= 0 && b.bottom <= height, `레이블 ${p.id} 영역 밖`); }
  const at = new Set(points.map((p) => `${p.x},${p.y}`));
  assert.equal(lines(env.root).length, 18);
  for (const l of lines(env.root)) assert.ok(at.has(`${Number(l.getAttribute("x1"))},${Number(l.getAttribute("y1"))}`) && at.has(`${Number(l.getAttribute("x2"))},${Number(l.getAttribute("y2"))}`));
  // 결정적: 같은 크기로 다시 그려도, 다시 열어도 같은 자리
  view.observers.forEach((o) => o.cb());
  assert.deepEqual(byClass(env.root, "guide-focus-map")[0].children.map((li) => [parseFloat(li.style.left), parseFloat(li.style.top)]), points.map((p) => [p.x, p.y]));
  assert.deepEqual((await noteView(list, links, { width: 358, height: 290 }, "T")).points, points);
});

// 극단(아주 좁은 폭에 노트 60개 사슬): 같은 폴백이 세로로 밀어 높이를 늘려서라도 누름 영역을 떼고, 중심·영역 규칙을 지킨다.
test("아주 좁은 폭(300px)에 노트 60개 사슬이어도 높이를 늘려 누름 영역을 떼고 중심은 가운데다", async () => {
  const list = Array.from({ length: 60 }, (_, i) => ({ id: `z${String(i).padStart(2, "0")}`.padEnd(24, "x"), title: `노트 ${i}`, status: "unchecked",
    updated_after_check: false, score: 50, tags: ["T"] }));
  const links = list.slice(1).map((n, i) => ({ source: list[i].id, target: n.id, score: 0.9 }));
  const { points, width, height, env, canvas } = await noteView(list, links, { width: 300, height: 290 }, "T");
  assert.ok(height > 290 && canvas.style.minHeight === `${height}px`, `높이 ${height}`);
  points.forEach((p, i) => {
    assert.ok(p.x - p.r >= 0 && p.x + p.r <= width && p.y - p.r >= 0 && p.y + p.r <= height, `점 ${i} 영역 밖`);
    points.forEach((q, j) => { if (j > i) assert.ok(Math.hypot(p.x - q.x, p.y - q.y) >= 2 * p.r + 2 * q.r - 0.2, `누름 영역 ${i}·${j} 겹침`); });
  });
  const m = env.module("graph_layout.js"), ids = list.map((n) => n.id), deg = m.linkCounts(ids, links), c = m.centerId(ids, (id) => deg.get(id));
  const center = points.find((p) => p.id === c);
  assert.deepEqual([center.x, center.y], [width / 2, height / 2]);
});
