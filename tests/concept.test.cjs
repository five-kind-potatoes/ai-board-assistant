// 개념 상세 화면(#/assistant/concepts/{id}). 2026-12-15 사용자 시안(.agent/refs/concept-detail-mockup.png) 기준 재구성:
// 위 타이틀·태그, 왼쪽 구간 리스트(구간마다 블록 → 오른쪽 열을 덮는 구간 상세창: 질문별 기록·재답변·노트 위치·이 구간 새 퀴즈),
// 오른쪽 이해도 점수(이전 '퀴즈 상태', 전역 새 퀴즈 버튼 없음, Notebook 보기) → 관련 Notebook 그래프. 함께 알면 좋은 개념은 제거(향후 노트 내부).
// 실행: node --experimental-vm-modules --test tests/concept.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { Element, all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const B = "b".repeat(24);
const C = "c".repeat(24);
const submitEvent = { preventDefault() {} };
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const buttons = (root, text) => all(root, (n) => n.tag === "button" && n.textContent === text);
const links = (root) => all(root, (n) => n.tag === "a");
const cls = (n, c) => (n.className || "").split(" ").includes(c);

// 서버가 질문별 카드(questions)·구간 판단(sections)·점수(score)·직접 연결 노트(neighbors)를 준다.
// 따로 주지 않으면 checks를 카드 하나씩(이전 시도 없음)으로 쓴다. 기본 기록 둘은 구간 정보가 없는 이전 방식 기록이다.
const S0 = { index: 0, total: 2, title: "연결" };
const S1 = { index: 1, total: 2, title: "흐름" };
const detail = (over = {}) => { const d = {
  concept: { id: A, title: "TCP", tags: ["네트워크", "RAG"], status: "review", last_checked_at: "2026-12-10T00:00:00.000Z",
    updated_after_check: true, quiz_available: true, score: 30 },
  checks: [
    { id: "k1", question: "연결 순서는?", answer: "SYN", verdict: "partial", feedback_html: "<p>ACK가 빠졌다</p>\n",
      created_at: "2026-12-10T00:00:00.000Z", same_version: false },
    { id: "k2", question: "옛 질문", answer: "옛 답", verdict: "understood", feedback_html: "<p>좋다</p>\n",
      created_at: "2026-12-01T00:00:00.000Z", same_version: null },
  ],
  related: [
    { id: B, title: "소켓", status: "review", updated_after_check: false, shared_tags: ["네트워크"], linked: true },
    { id: C, title: "UDP", status: "unchecked", updated_after_check: false, shared_tags: [], linked: true },
  ],
  neighbors: [
    { id: B, title: "소켓", status: "review", updated_after_check: false, score: 0.9, learning_score: 20 },
    { id: C, title: "UDP", status: "unchecked", updated_after_check: false, score: 0.8, learning_score: 80 },
  ],
  sections: [{ index: 0, title: "연결", level: "partial", answered: 1, heading: 0, score: 50 }, { index: 1, title: "흐름", level: "incomplete", answered: 0, heading: 1, score: 50 }],
  score: { value: 50, checked: 1, total: 2 },
  links_available: true,
  ...over,
}; if (!over.questions) d.questions = d.checks.map((c) => ({ ...c })); return d; };

async function concept(data = detail(), opts) {
  const env = await setup(`#/assistant/concepts/${A}`, opts);
  assert.equal(env.pending.length, 1); // AI 추천은 자동으로 요청하지 않는다
  assert.equal(env.pending[0].url, `/api/study/concepts/${A}`);
  env.pending[0].resolve(ok(data));
  await tick(); await tick();
  return env;
}

const blocks = (env) => byClass(env.root, "concept-section-block");
const panelOf = (env) => byClass(env.root, "concept-section-panel")[0];
const cardsIn = (env) => byClass(panelOf(env), "concept-check");
function openSection(env, which = 0) {
  const block = typeof which === "number" ? blocks(env).find((b) => b.dataset.section === String(which))
    : blocks(env).find((b) => cls(b, "is-legacy"));
  block.listeners.click();
  return panelOf(env);
}

// --- 시안 구조 ---

test("관련 Notebook 유사도 점수가 높을수록 중심과 가까운 반경이다", async () => {
  const neighbors = [
    { id: B, title: "MCP", status: "review", updated_after_check: false, score: 0.8682, learning_score: 20 },
    { id: C, title: "RAG", status: "review", updated_after_check: false, score: 0.8294, learning_score: 40 },
    { id: "d".repeat(24), title: "약한 연결", status: "review", updated_after_check: false, score: 0.7752, learning_score: 60 },
  ];
  const env = await concept(detail({ neighbors, link_min_score: 0.77 }));
  const box = byClass(env.root, "concept-related")[0];
  const items = byClass(box, "concept-graph-list")[0].children;
  const r = items.map((li) => Math.hypot(parseFloat(li.style.left) - 50, (parseFloat(li.style.top) - 50) * 36 / 34));
  assert.ok(r[0] < r[1] && r[1] < r[2], r.join(" "));
  const lines = all(box, (n) => n.tag === "line");
  items.forEach((li, i) => {
    assert.equal(lines[i].getAttribute("x2"), parseFloat(li.style.left).toFixed(1));
    assert.equal(lines[i].getAttribute("y2"), parseFloat(li.style.top).toFixed(1));
  });
});

// 개념 그래프 좌표(%)는 가로 36·세로 34 비율의 영역이라 화면 비율에 가깝게 세로를 36/34배 해 각도를 잰다.
const graphPoint = (li) => ({ x: parseFloat(li.style.left), y: (parseFloat(li.style.top) - 50) * 36 / 34 + 50 });
function triangleMinAngle(P) {
  return Math.min(...P.map((A, i) => {
    const B = P[(i + 1) % 3], C = P[(i + 2) % 3];
    const u = [B.x - A.x, B.y - A.y], v = [C.x - A.x, C.y - A.y];
    return Math.acos(Math.max(-1, Math.min(1, (u[0] * v[0] + u[1] * v[1]) / Math.hypot(...u) / Math.hypot(...v)))) * 180 / Math.PI;
  }));
}

test("이웃이 둘이면 중심과 두 이웃이 일직선(반대 방향)이 아닌 삼각형이고 선은 중심에서만 나간다", async () => {
  const neighbors = [
    { id: B, title: "LLM", status: "review", updated_after_check: false, score: 0.8682, learning_score: 20 },
    { id: C, title: "RAG", status: "review", updated_after_check: false, score: 0.7752, learning_score: 40 },
  ];
  const env = await concept(detail({ neighbors, link_min_score: 0.77 }));
  const box = byClass(env.root, "concept-related")[0];
  const items = byClass(box, "concept-graph-list")[0].children;
  const [a, b] = items.map(graphPoint);
  assert.ok(triangleMinAngle([{ x: 50, y: 50 }, a, b]) >= 30, triangleMinAngle([{ x: 50, y: 50 }, a, b]).toFixed(1));
  const r = items.map((li) => Math.hypot(parseFloat(li.style.left) - 50, (parseFloat(li.style.top) - 50) * 36 / 34));
  assert.ok(r[0] < r[1]); // 점수 높은 이웃이 더 가깝다
  const lines = all(box, (n) => n.tag === "line");
  assert.equal(lines.length, 2);
  assert.ok(lines.every((l) => l.getAttribute("x1") === "50.0" && l.getAttribute("y1") === "50.0")); // 이웃끼리 선 없음
});

test("이웃이 하나면 위쪽 한 점, 셋 이상이면 고르게 둘러싸며 각 점은 영역 안에 있다", async () => {
  const make = (n) => Array.from({ length: n }, (_, i) => ({ id: String(i + 1).repeat(24), title: `N${i}`, status: "review",
    updated_after_check: false, score: 0.9 - i * 0.03, learning_score: 50 }));
  for (const n of [1, 3, 5]) {
    const env = await concept(detail({ neighbors: make(n), link_min_score: 0.77 }));
    const items = byClass(byClass(env.root, "concept-related")[0], "concept-graph-list")[0].children;
    assert.equal(items.length, n);
    const pts = items.map((li) => ({ x: parseFloat(li.style.left), y: parseFloat(li.style.top) }));
    assert.ok(pts.every((p) => p.x >= 14 && p.x <= 86 && p.y >= 14 && p.y <= 86), JSON.stringify(pts));
    if (n === 1) assert.ok(Math.abs(pts[0].x - 50) < 0.05 && pts[0].y < 50);
    if (n >= 3) { // 이웃 간 각도 간격이 같다(360/n)
      const angles = pts.map((p) => Math.atan2((p.y - 50) * 36 / 34, p.x - 50)).map((t) => (t * 180 / Math.PI + 360) % 360).sort((x, y) => x - y);
      angles.forEach((t, i) => assert.ok(Math.abs(((angles[(i + 1) % n] - t + 360) % 360) - 360 / n) < 0.5, angles.join(" ")));
    }
  }
});

test("데스크톱은 제목·태그(왼쪽 위)와 오른쪽 열을 고정하고 왼쪽 구간 리스트만 세로 스크롤, 모바일은 한 열 페이지 흐름", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  const desktop = css.match(/@media \(min-width: 901px\) \{([\s\S]*?)\n\}/)[1];
  const rule = (src, sel) => (src.match(new RegExp(`(?:^|\\n)\\s*${sel.replace(/[.*]/g, "\\$&")}\\s*\\{([^}]*)\\}`)) || [])[1] ?? "";
  // 시안: 오른쪽 열이 제목 높이부터 시작하고, 레이아웃이 화면 높이에 맞아 페이지가 스크롤되지 않는다
  assert.match(rule(desktop, ".concept-layout"), /grid-template-areas:\s*"title side" "list side"/);
  assert.match(rule(desktop, ".concept-layout"), /grid-template-rows:\s*auto minmax\(0, 1fr\)/);
  assert.match(rule(desktop, ".concept-layout"), /height:\s*max\(\d+px, calc\(100svh - var\(--header-height\)/);
  assert.match(rule(desktop, ".concept-section-list"), /overflow-y:\s*auto/); // 스크롤 경계는 구간 목록
  assert.match(rule(desktop, ".concept-sections"), /min-height:\s*0/);
  assert.doesNotMatch(rule(desktop, ".concept-title"), /overflow/); // 제목·태그는 스크롤 영역 밖
  // 모바일(기본 규칙): 한 열, 높이 고정·안쪽 스크롤 없음(페이지 스크롤로 읽기 흐름 유지)
  const base = css.replace(/@media[^{]*\{[\s\S]*?\n\}/g, "");
  assert.match(rule(base, ".concept-layout"), /grid-template-columns:\s*minmax\(0, 1fr\)/);
  assert.doesNotMatch(rule(base, ".concept-layout"), /height/);
  assert.doesNotMatch(rule(base, ".concept-section-list"), /overflow/);
});

test("데스크톱 오른쪽 열은 자체 스크롤·잘림 없이 관련 Notebook 그래프가 남은 높이에 맞춰 늘고 줄며, 읽을 수 있는 최소 높이 아래로는 페이지가 스크롤된다", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  const desktop = css.match(/@media \(min-width: 901px\) \{([\s\S]*?)\n\}/)[1].replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = (sel) => [...desktop.matchAll(/(?:^|\n)\s*([^{}]+)\{([^}]*)\}/g)]
    .filter(([, s]) => s.split(",").map((x) => x.trim()).includes(sel)).map(([, , body]) => body).join(";");
  assert.doesNotMatch(rules(".concept-side"), /overflow/); // 오른쪽 기본 영역은 스크롤도 숨김(잘림)도 없다
  assert.match(rules(".concept-side"), /display:\s*flex/);
  assert.match(rules(".concept-side"), /flex-direction:\s*column/);
  assert.match(rules(".concept-related"), /flex:\s*1 1 auto/);
  assert.match(rules(".concept-graph"), /flex:\s*1 1 auto/);
  const min = Number(rules(".concept-graph").match(/min-height:\s*(\d+)px/)?.[1]);
  assert.ok(min >= 200, `그래프 최소 높이 ${min}`); // 실측: 191px에서 가운데 두 줄 레이블과 아래 노드 상자가 맞닿음
  // 낮은 화면은 이해도 점수 상자만 조금 촘촘히 해 그래프 몫을 늘린다(글자 크기 하한 유지)
  const short = css.match(/@media \(min-width: 901px\) and \(max-height: (\d+)px\) \{([\s\S]*?)\n\}/);
  assert.ok(short && Number(short[1]) >= 600, "낮은 데스크톱 높이 규칙");
  for (const [, size] of short[2].matchAll(/font[^;]*?(\d+)px/g)) assert.ok(Number(size) >= 12);
  // 이 최소치를 담을 수 없는 낮은 화면은 레이아웃 높이 하한 → 오른쪽 대신 페이지가 스크롤
  assert.match(rules(".concept-layout"), /height:\s*max\(\d+px, calc\(100svh - var\(--header-height\) - 64px\)\)/);
  assert.match(rules(".concept-section-panel"), /min-height:\s*0/); // 구간 상세창은 별도 콘텐츠: 본문만 내부 스크롤
});

test("구간 목록 fade: 위에 더 있으면 위, 아래에 더 있으면 아래, 끝에서는 그쪽을 숨기고 넘침이 없으면 둘 다 없다", async () => {
  const observers = [];
  const ResizeObserver = class { constructor(cb) { this.cb = cb; observers.push(this); } observe(n) { this.target = n; } disconnect() { this.off = true; } };
  const env = await concept(detail(), { ResizeObserver });
  const [list] = byClass(env.root, "concept-section-list");
  const at = (top, height = 1000, view = 300) => { Object.assign(list, { scrollTop: top, scrollHeight: height, clientHeight: view }); list.listeners.scroll(); return list.dataset.fade; };
  assert.equal(at(0), "bottom"); // 맨 위: 아래만
  assert.equal(at(350), "top bottom"); // 중간: 양쪽
  assert.equal(at(700), "top"); // 맨 아래: 위만
  assert.equal(at(699.5), "top"); // 소수 픽셀 반올림 오차는 끝으로 본다
  assert.equal(at(0, 300, 300), ""); // 넘침 없음
  // 화면 크기가 바뀌면(스크롤 없이도) 다시 계산한다
  const ro = observers.find((o) => o.target === list);
  assert.ok(ro, "구간 목록 크기 관찰");
  Object.assign(list, { scrollTop: 0, scrollHeight: 900, clientHeight: 300 });
  ro.cb();
  assert.equal(list.dataset.fade, "bottom");
});

test("구간 목록 fade는 데스크톱 스크롤 목록의 마스크뿐이라 입력을 막지 않고, 포커스로 스크롤된 블록은 fade 밖에 온다", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const desktop = css.match(/@media \(min-width: 901px\) \{([\s\S]*?)\n\}/)[1];
  const list = desktop.match(/\n\s*\.concept-section-list\s*\{([^}]*)\}/)[1];
  assert.match(list, /scroll-padding-block:\s*\d+px/);
  assert.doesNotMatch(list, /mask/); // 기본(넘침 없음)은 흐림 없음
  const state = (v) => desktop.match(new RegExp(`\\.concept-section-list\\[data-fade="${v}"\\]\\s*\\{([^}]*)\\}`))?.[1] ?? "";
  for (const v of ["top", "bottom", "top bottom"]) assert.match(state(v), /(^|[^-])mask-image:\s*linear-gradient\(/, v);
  assert.match(state("top"), /to bottom, transparent 0/); // 위만 투명
  assert.match(state("bottom"), /to top, transparent 0/); // 아래만 투명
  assert.match(state("top bottom"), /transparent 0[\s\S]*transparent 100%/);
  const base = css.replace(/@media[^{]*\{[\s\S]*?\n\}/g, "");
  assert.doesNotMatch(base, /concept-section-list[^{]*\{[^}]*mask/); // 모바일(한 열 페이지 흐름)에는 fade 없음
  assert.doesNotMatch(css, /concept-section-list[^{]*::(before|after)/); // 덮개 요소 없음(클릭·포커스 가로막지 않음)
});

test("태그는 제목 오른쪽이 아니라 제목 바로 아래 줄에 쌓인다", async () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  const head = css.match(/\n\.concept-head\s*\{([^}]*)\}/)[1];
  assert.doesNotMatch(head, /space-between|display:\s*flex/); // 한 줄 좌우 배치 아님
  assert.match(head, /display:\s*grid/);
  const env = await concept();
  const [h] = byClass(env.root, "concept-head");
  assert.deepEqual(h.children.map((n) => n.tag === "h1" ? "h1" : n.className), ["h1", "concept-tags"]);
});

test("시안 배치: 타이틀·태그 위, 왼쪽 구간 리스트, 오른쪽 이해도 점수→관련 Notebook(함께 알면 좋은 개념 없음), 구간 상세창은 따로", async () => {
  const env = await concept();
  assert.equal(env.root.dataset.view, "concept");
  const [layout] = byClass(env.root, "concept-layout");
  assert.deepEqual(layout.children.map((n) => n.className.split(" ").find((c) => ["concept-title", "concept-sections",
    "concept-side", "concept-section-panel"].includes(c))), ["concept-title", "concept-sections", "concept-side", "concept-section-panel"]);
  const [title] = byClass(layout, "concept-title");
  assert.equal(all(title, (n) => n.tag === "h1")[0].textContent, "TCP");
  assert.deepEqual(byClass(byClass(title, "concept-tags")[0], "tag").map((t) => t.textContent), ["네트워크", "RAG"]);
  assert.equal(links(title).find((a) => a.textContent === "학습 가이드로").href, "#/assistant");
  assert.deepEqual(byClass(layout, "concept-side")[0].children.map((n) => n.className.split(" ").at(-1)),
    ["concept-summary", "concept-related"]);
  const [summary] = byClass(env.root, "concept-summary");
  assert.equal(all(summary, (n) => n.tag === "h2")[0].textContent, "이해도 점수"); // 이전 '퀴즈 상태'
  assert.match(summary.textContent, /다시 볼 것[\s\S]*확인 후 수정됨/);
  assert.equal(links(summary).find((a) => a.textContent === "Notebook 보기").href, `#/posts/${A}`);
  assert.equal(buttons(env.root, "새 퀴즈 받기").length, 0); // 전역 새 퀴즈 버튼 없음(구간 상세창에서)
  assert.equal(byClass(env.root, "concept-understanding").length, 0); // 칸 띠는 구간 리스트로 대체
  assert.equal(all(byClass(env.root, "concept-sections")[0], (n) => n.tag === "h2")[0].textContent, "구간 리스트");
  assert.equal(byClass(env.root, "concept-sections-hint").length, 0); // 목록 위 사용 안내 문구 삭제
  assert.doesNotMatch(texts(env.root), /구간을 누르면/);
  assert.doesNotMatch(texts(env.root), /노트 하나를 개념 하나로|학습 목적:|설정에서 변경|숙달 판정|AI 추론|노트 내용 아님|%/);
  assert.equal(panelOf(env).hidden, true);
});

test("구간 블록은 구간마다 번호·제목·점수 기준 이해도(기록 없으면 미완료)·구간 점수·질문 수를 보이고, 구간 없는 이전 기록은 따로 묶는다", async () => {
  const q = (id, section, verdict) => ({ id, question: `${id}?`, answer: "a", verdict, feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section });
  const env = await concept(detail({
    // 구간 이해도는 서버 level(점수 기준)만 쓴다. 0번 구간 최신 질문 판단(부분 이해)과 달라도 level을 따른다.
    sections: [{ index: 0, title: "연결", heading: 0, score: 55, answered: 2, level: "understood" },
      { index: 1, title: "흐름", heading: 1, score: 50, answered: 0, level: "incomplete" },
      { index: 2, title: "종료", heading: 2, score: 20, answered: 1, level: "not_yet" }],
    questions: [q("q1", { ...S0, total: 3 }, "understood"), q("q2", { ...S0, total: 3 }, "partial"), q("q3", { index: 2, total: 3, title: "종료" }, "not_yet"),
      { ...q("old", undefined, "understood"), same_version: null }] }));
  const list = blocks(env);
  assert.equal(list.length, 4);
  assert.ok(list.every((b) => b.tag === "button" && b.attrs["aria-expanded"] === "false" && b.attrs["aria-controls"] === panelOf(env).id));
  assert.deepEqual(list.slice(0, 3).map((b) => b.className.split(" ").find((k) => k.startsWith("level-"))),
    ["level-understood", "level-incomplete", "level-not_yet"]);
  assert.match(list[0].textContent, /1[\s\S]*연결[\s\S]*✓이해 완료[\s\S]*55점[\s\S]*질문 2개/);
  assert.match(list[1].textContent, /2[\s\S]*흐름[\s\S]*미완료[\s\S]*50점[\s\S]*기록 없음/);
  assert.match(list[2].textContent, /3[\s\S]*종료[\s\S]*✕아직 아님[\s\S]*20점[\s\S]*질문 1개/);
  assert.doesNotMatch(list[0].textContent, /부분 이해|미확인/); // 질문 판단·노트 상태 용어와 섞지 않는다
  const panel = openSection(env, 0); // 상세창 상태 줄도 구간 이해도, 질문 카드는 AI 판단 그대로
  assert.match(byClass(panel, "concept-section-state")[0].textContent, /이해 완료/);
  assert.deepEqual(byClass(panel, "concept-check").map((c) => byClass(c, "concept-verdict")[0].textContent), ["✓이해함", "◐부분 이해"]);
  assert.ok(cls(list[3], "is-legacy"));
  assert.match(list[3].textContent, /구간 정보 없는 이전 기록[\s\S]*1개/);
  assert.equal(all(byClass(env.root, "concept-sections")[0], (n) => n.tag === "form").length, 0); // 목록은 요약만
  const none = await concept(detail({ checks: [] }));
  assert.equal(blocks(none).length, 2); // 이전 기록이 없으면 묶음도 없다
});

test("구간 블록을 누르면 오른쪽 열을 덮는 라벨 붙은 비모달 상세창이 열리고 그 구간 기록만 보이며, 닫기·Esc는 블록으로 포커스를 돌린다", async () => {
  const s0 = { id: "k0", question: "연결?", answer: "SYN", verdict: "partial", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: S0 };
  const s1 = { ...s0, id: "k1", question: "흐름?", section: S1 };
  for (const how of ["button", "escape"]) {
    const env = await concept(detail({ checks: [s0, s1] }));
    const panel = openSection(env, 0);
    assert.equal(panel.hidden, false);
    assert.equal(panel.attrs.role, "dialog");
    assert.equal(panel.attrs["aria-modal"], undefined);
    assert.equal(all(panel, (n) => n.id === panel.attrs["aria-labelledby"])[0].textContent, "구간 1 · 연결");
    assert.equal(blocks(env)[0].attrs["aria-expanded"], "true");
    assert.equal(panel.focused, true);
    assert.deepEqual(cardsIn(env).map((c) => byClass(c, "guide-question")[0].textContent), ["연결?"]);
    assert.equal(buttons(panel, "이 구간 새 퀴즈 받기").length, 1);
    assert.equal(links(panel).find((a) => a.textContent === "Notebook에서 이 구간 보기").href, `#/posts/${A}`);
    openSection(env, 1); // 다른 블록을 누르면 그 구간으로 바뀐다
    assert.equal(all(panel, (n) => n.id === panel.attrs["aria-labelledby"])[0].textContent, "구간 2 · 흐름");
    assert.deepEqual(cardsIn(env).map((c) => byClass(c, "guide-question")[0].textContent), ["흐름?"]);
    assert.deepEqual(blocks(env).map((b) => b.attrs["aria-expanded"]), ["false", "true"]);
    if (how === "button") {
      all(panel, (n) => n.tag === "button" && n.attrs["aria-label"] === "구간 상세 닫기")[0].listeners.click();
    } else {
      panel.listeners.keydown({ key: "Enter", preventDefault() {} });
      assert.equal(panel.hidden, false); // 다른 키는 닫지 않는다
      panel.listeners.keydown({ key: "Escape", preventDefault() {} });
    }
    assert.equal(panel.hidden, true);
    assert.equal(blocks(env)[1].focused, true);
    assert.equal(blocks(env)[1].attrs["aria-expanded"], "false");
  }
});

test("상세창은 오른쪽만 inert로 가리고 왼쪽은 계속 사용하며 화면 범위 Esc로 닫는다", async () => {
  const env = await concept();
  const side = byClass(env.root, "concept-side")[0];
  const left = byClass(env.root, "concept-sections")[0];
  const panel = openSection(env, 0);
  assert.equal(side.inert, true);
  assert.notEqual(left.inert, true);
  assert.equal(panel.attrs["aria-modal"], undefined);
  byClass(env.root, "concept-layout")[0].listeners.keydown({ key: "Escape", preventDefault() {} });
  assert.equal(panel.hidden, true);
  assert.equal(side.inert, false);
  assert.equal(blocks(env)[0].focused, true);
});

test("현재 노트에서 사라진 이전 구간 기록은 번호별 묶음에서 읽되 새 퀴즈·노트 위치를 만들지 않는다", async () => {
  const old = { id: "old", question: "옛 구간 질문?", answer: "기존 답", verdict: "partial", feedback_html: "<p>기존 피드백</p>",
    same_version: false, section: { index: 4, total: 5, title: "삭제된 장" } };
  const env = await concept(detail({ questions: [old, { ...old, id: "other", question: "다른 질문?", section: { index: 5, total: 6, title: "뒤 장" } }] }));
  const previous = blocks(env).filter((b) => cls(b, "is-previous"));
  assert.equal(previous.length, 2);
  assert.match(previous[0].textContent, /5[\s\S]*현재 Notebook에 없는 이전 구간[\s\S]*삭제된 장/);
  previous[0].listeners.click();
  assert.match(all(panelOf(env), (n) => n.id === "concept-section-title")[0].textContent, /현재 Notebook에 없는 이전 구간/);
  assert.match(panelOf(env).textContent, /옛 구간 질문\?[\s\S]*기존 답[\s\S]*기존 피드백/);
  assert.doesNotMatch(panelOf(env).textContent, /다른 질문\?/);
  assert.equal(links(panelOf(env)).length, 0);
  assert.equal(buttons(panelOf(env), "이 구간 새 퀴즈 받기").length, 0);
});

test("구간 정보 없는 이전 기록 묶음은 그 기록만 보이고 새 퀴즈·노트 위치 이동은 없다", async () => {
  const env = await concept();
  const panel = openSection(env, "legacy");
  assert.equal(all(panel, (n) => n.id === panel.attrs["aria-labelledby"])[0].textContent, "구간 정보 없는 이전 기록");
  const items = cardsIn(env);
  assert.equal(items.length, 2);
  assert.match(items[0].textContent, /부분 이해[\s\S]*연결 순서는\?[\s\S]*Notebook이 바뀌어/);
  assert.match(items[1].textContent, /이해함[\s\S]*옛 질문[\s\S]*버전 정보가 없는/);
  const [mine] = all(items[0], (n) => n.tag === "details");
  assert.deepEqual(byClass(mine, "markdown").map((n) => n._text), ["<p>ACK가 빠졌다</p>\n"]); // 내 답·피드백은 접어 둔다
  assert.equal(buttons(panel, "이 구간 새 퀴즈 받기").length, 0);
  assert.equal(links(panel).length, 0);
  assert.doesNotMatch(items[1].textContent, /구간 \d/); // 없는 구간을 꾸미지 않는다
});

test("학습 목적 없이(응답에 goal 없음) 이 구간 새 퀴즈를 받을 수 있고 설정 링크가 없으며, 기록 없는 구간은 빈 상태 문구를 보인다", async () => {
  const env = await concept(detail({ checks: [] }));
  assert.equal(links(env.root).filter((a) => a.href === "#/settings").length, 0);
  assert.doesNotMatch(env.root.textContent, /학습 목적/);
  const panel = openSection(env, 1);
  assert.notEqual(buttons(panel, "이 구간 새 퀴즈 받기")[0].disabled, true);
  assert.match(panel.textContent, /이 구간의 확인 기록이 없습니다/);
  const long = await concept(detail({ concept: { ...detail().concept, quiz_available: false } }));
  assert.equal(buttons(openSection(long, 0), "이 구간 새 퀴즈 받기")[0].disabled, true);
});

test("이해도 점수는 노트 점수 x / 100(정수 반올림)과 구간 a/b 확인·점수 기준 구간 이해도별 개수 한 줄을 보이고 백분율을 만들지 않는다", async () => {
  const env = await concept(detail({ sections: [{ index: 0, title: "a", level: "understood", answered: 1, score: 60 },
    { index: 1, title: "b", level: "partial", answered: 2, score: 50 }, { index: 2, title: "c", level: "partial", answered: 1, score: 35 },
    { index: 3, title: "d", level: "incomplete", answered: 0, score: 50 }], score: { value: 48.75, checked: 3, total: 4 } }));
  const [summary] = byClass(env.root, "concept-summary");
  assert.equal(byClass(summary, "concept-score")[0].textContent, "점수 49 / 100");
  assert.equal(byClass(summary, "concept-score-line")[0].textContent, "구간 3/4 확인 · ✓이해 완료 1 · ◐부분 완료 2 · ✕아직 아님 0 · ○미완료 1");
  assert.doesNotMatch(summary.textContent, /%/);
  const none = await concept(detail({ sections: [{ index: 0, title: "a", level: "incomplete", answered: 0, score: 50 }], score: { value: 50, checked: 0, total: 1 } }));
  const [s2] = byClass(none.root, "concept-summary");
  assert.equal(byClass(s2, "concept-score")[0].textContent, "점수 50 / 100"); // 확인 전 구간도 50점에서 시작
  assert.match(s2.textContent, /구간 0\/1 확인/);
});

test("관련 Notebook SVG 연결선은 점과 제목 묶음이 아닌 상태 점 중심에 고정된다", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  // 2026-12-16: 점 지름 이웃 16→8px, 중앙 22→11px. 중심 = 노드 위 패딩 4px + 반지름(4px / 5.5px)
  assert.match(css, /\.concept-graph-list li\s*\{[^}]*transform:\s*translate\(-50%,\s*-8px\)/);
  assert.match(css, /\.concept-graph-center\s*\{[^}]*transform:\s*translate\(-50%,\s*-9\.5px\)/);
  assert.match(css, /\.concept-graph-node \.guide-temp-mark\s*\{[^}]*width:\s*8px;\s*height:\s*8px/);
  assert.match(css, /\.concept-graph-center \.guide-temp-mark\s*\{[^}]*width:\s*11px;\s*height:\s*11px/);
  // 좁은 화면의 44px 터치 높이는 유지하되 점이 위 패딩 4px에 붙어 있어야 위 오프셋이 맞는다(가운데 정렬이면 점이 내려간다).
  assert.match(css, /\.concept-graph-node \{ flex-direction: column; justify-content: flex-start; \}/);
  // 좁은 화면의 inline-flex 이웃 노드가 li 줄 기준선에 붙으면 4px 내려간다(390px 실측): 위에 붙인다.
  assert.match(css, /\.concept-graph-list \.concept-graph-node \{ vertical-align: top; \}/);
});

test("관련 Notebook은 현재 노드를 가운데 둔 그래프로 직접 연결된 노트만 학습 점수 온도 점과 함께 보이고 AI 추천과 섞이지 않는다", async () => {
  const env = await concept();
  const [related] = byClass(env.root, "concept-related");
  assert.deepEqual(links(related).map((a) => a.href), [B, C].map((id) => `#/assistant/concepts/${id}`));
  const [center] = byClass(related, "concept-graph-center");
  assert.equal(center.tag, "span");
  assert.match(center.textContent, /TCP/);
  const nodes = byClass(related, "concept-graph-node").filter((n) => n.tag === "a");
  // 2026-12-15 사용자 확정: 점 색은 학습 가이드와 같은 학습 점수 온도(상태 점 모양 대신), 그래프에 점수 숫자는 없다.
  const { scoreColor } = env.module("guide.js");
  assert.deepEqual(nodes.map((n) => byClass(n, "guide-temp-mark")[0].style.vars["--guide-temp"]), [scoreColor(20), scoreColor(80)]);
  assert.equal(byClass(center, "guide-temp-mark")[0].style.vars["--guide-temp"], scoreColor(30));
  assert.equal(byClass(related, "guide-status-mark").length, 0);
  assert.doesNotMatch(related.textContent, /\d+\s*점/);
  // 레이블이 간선보다 위 레이어: SVG가 먼저, 노드가 뒤에 그려진다.
  assert.deepEqual(byClass(related, "concept-graph")[0].children.map((n) => n.tag), ["svg", "span", "ol"]);
  assert.deepEqual(nodes.map((n) => n.attrs["aria-label"]), ["소켓, 다시 볼 것", "UDP, 미확인"]);
  assert.equal(all(related, (n) => n.tag === "line").length, 2);
  assert.doesNotMatch(related.textContent, /AI 추론|같은 태그/);
  for (const over of [{ neighbors: [] }, { neighbors: [], links_available: false }]) {
    const lone = await concept(detail(over));
    const [box] = byClass(lone.root, "concept-related");
    assert.match(byClass(box, "concept-graph-center")[0].textContent, /TCP/);
    assert.equal(links(box).length, 0);
    assert.equal(all(box, (n) => n.tag === "line").length, 0);
    assert.match(box.textContent, over.links_available === false ? /내용 유사도 연결을 계산할 수 없습니다/ : /직접 연결된 Notebook이 없습니다/);
  }
});

test("기록 카드는 구간·판단(글자+서로 다른 모양)·질문과 질문별 최신 답 하나만 보이고 판단 시각을 보이지 않는다", async () => {
  const verdicts = ["understood", "partial", "not_yet"];
  const card = { id: "n1", question: "흐름?", answer: "새 답", verdict: "understood", feedback_html: "<p>좋다</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: S1 };
  const others = verdicts.map((verdict, i) => ({ id: `v${i}`, question: `질문 ${i}`, answer: "a", verdict, feedback_html: "<p>f</p>",
    created_at: "2026-12-10T00:00:00.000Z", same_version: true, section: S1 }));
  const env = await concept(detail({ questions: [card, ...others] }));
  openSection(env, 1);
  const items = cardsIn(env);
  assert.deepEqual(items.map((n) => byClass(n, "guide-question")[0].textContent), ["흐름?", "질문 0", "질문 1", "질문 2"]); // 서버 순서
  assert.match(items[0].textContent, /구간 2\/2 · 흐름/);
  const [mine] = all(items[0], (n) => n.tag === "details");
  assert.equal(all(mine, (n) => n.tag === "summary")[0].textContent, "내 답·피드백");
  assert.match(mine.textContent, /새 답[\s\S]*좋다/);
  assert.equal(byClass(items[0], "concept-attempts").length, 0);
  assert.equal(buttons(items[0], "이 질문에 다시 답하기").length, 1);
  assert.doesNotMatch(byClass(panelOf(env), "concept-evidence")[0].textContent, /2026|AI 판단 ·/);
  const rest = items.slice(1);
  assert.deepEqual(rest.map((n) => verdicts.find((v) => cls(n, `verdict-${v}`))), verdicts);
  const badges = rest.map((n) => byClass(n, "concept-verdict")[0]);
  const marks = badges.map((b) => byClass(b, "concept-verdict-mark")[0]);
  assert.deepEqual(badges.map((b, i) => b.textContent.replace(marks[i].textContent, "").trim()), ["이해함", "부분 이해", "아직 아님"]);
  assert.equal(new Set(marks.map((m) => m.textContent)).size, 3);
  assert.ok(marks.every((m) => m.attrs["aria-hidden"] === "true"));
});

// --- 이 구간 새 퀴즈(상세창 안) ---

async function openQuiz(env, index = 0, question = "새 질문?") {
  const panel = openSection(env, index);
  const opened = buttons(panel, "이 구간 새 퀴즈 받기")[0].listeners.click();
  assert.equal(env.pending.at(-1).url, "/api/study/quiz");
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { post_id: A, section_index: index });
  const section = [S0, S1][index];
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question, quiz_token: "tok", section }],
    question, quiz_token: "tok" }));
  await opened;
  return all(panel, (n) => n.tag === "form" && n.className.includes("guide-answer"))[0];
}
const judged = (verdict) => ok({ post: { id: A, title: "TCP" }, verdict, feedback: "좋다", feedback_html: "<p>좋다</p>\n",
  created_at: "2026-12-14T00:00:00.000Z" }, 201);
// 판단 한 건 뒤 서버가 다시 준 구간: 질문 하나뿐이면 점수(50+순증감)의 이해도는 그 판단과 같은 단계다.
const AFTER_ONE = { understood: [60, "understood"], partial: [35, "partial"], not_yet: [20, "not_yet"] };
const afterCheck = (question, verdict, status) => detail({
  concept: { ...detail().concept, status, updated_after_check: false, last_checked_at: "2026-12-14T00:00:00.000Z" },
  sections: [{ index: 0, title: "연결", score: AFTER_ONE[verdict][0], answered: 1, level: AFTER_ONE[verdict][1], heading: 0 },
    { index: 1, title: "흐름", score: 50, answered: 0, level: "incomplete", heading: 1 }],
  checks: [{ id: `n-${question}`, question, answer: "a", verdict, feedback_html: "<p>f</p>", created_at: "2026-12-14T00:00:00.000Z",
    same_version: true, section: S0 }, ...detail().checks] });

test("이 구간 새 퀴즈는 그 구간 한 문항을 상세창 안에 열고 첫 답 입력으로 포커스를 옮기며, 구간 머리 형식은 'AI 퀴즈' + 구간이다", async () => {
  const env = await concept();
  const form = await openQuiz(env, 1);
  assert.equal(byName(form, "answer").focused, true);
  const panel = panelOf(env);
  const [head] = byClass(panel, "guide-quiz-head");
  assert.equal(byClass(head, "guide-quiz-title")[0].textContent, "AI 퀴즈");
  assert.equal(byClass(head, "guide-quiz-section")[0].textContent, "구간 2/2 · 흐름");
  assert.doesNotMatch(texts(panel), /이 질문에 대한 판단만 기록됩니다|AI가 이 노트에서 만든 질문/);
  assert.equal(all(byClass(env.root, "concept-summary")[0], (n) => n.tag === "form").length, 0);
});

test("재조회는 같은 구간 블록과 상세 동작 버튼 객체를 유지해 이동한 포커스를 끊지 않는다", async () => {
  const env = await concept();
  const panel = openSection(env, 0);
  const second = blocks(env)[1];
  const action = buttons(panel, "이 구간 새 퀴즈 받기")[0];
  const form = await openQuiz(env);
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("partial"));
  await tick();
  env.pending.at(-1).resolve(ok(afterCheck("새 질문?", "partial", "review")));
  await sent;
  assert.equal(blocks(env)[1], second);
  assert.equal(buttons(panel, "이 구간 새 퀴즈 받기")[0], action);
});

test("G30 퀴즈 판단 뒤 이 화면 데이터를 다시 불러 구간·점수·상태를 갱신하고 답은 남긴다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "SYN, SYN-ACK, ACK";
  const submitted = form.listeners.submit(submitEvent);
  await tick();
  assert.equal(env.pending.at(-1).url, "/api/study/checks");
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body),
    { post_id: A, question: "새 질문?", answer: "SYN, SYN-ACK, ACK", quiz_token: "tok", section_index: 0 });
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}`);
  env.pending.at(-1).resolve(ok(afterCheck("새 질문?", "understood", "checked")));
  await submitted;
  assert.match(byClass(env.root, "guide-verdict")[0].textContent, /AI 판단 · 이해함/);
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
  assert.doesNotMatch(byClass(env.root, "concept-summary")[0].textContent, /확인 후 수정됨/);
  assert.ok(cls(blocks(env)[0], "level-understood")); // 구간 블록 갱신(점수 기준 이해도)
  assert.deepEqual(cardsIn(env).map((c) => byClass(c, "guide-question")[0].textContent), ["새 질문?"]); // 열린 상세창 기록 갱신
  assert.equal(byName(form, "answer").value, "SYN, SYN-ACK, ACK");
  assert.equal(panelOf(env).hidden, false);
});

test("G30 키보드로 답을 제출해도 판단 중·후에 제출 버튼이 비활성화되지 않아 포커스가 남는다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "SYN";
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  submit.focus();
  const submitted = form.listeners.submit(submitEvent);
  await tick();
  assert.notEqual(submit.disabled, true);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  env.pending.at(-1).resolve(ok(afterCheck("새 질문?", "understood", "checked")));
  await submitted;
  assert.notEqual(submit.disabled, true);
  assert.equal(submit.focused, true);
});

test("G30 판단 뒤 재조회가 제목·태그·퀴즈 가능 여부가 바뀐 응답이면 화면 문맥 전체를 맞추고 답·퀴즈 상자·초점은 남긴다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "SYN";
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  submit.focus();
  const submitted = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  env.pending.at(-1).resolve(ok(detail({ checks: [],
    concept: { ...detail().concept, title: "TCP 개정", tags: ["전송"], status: "unchecked", last_checked_at: null,
      updated_after_check: false, quiz_available: true } })));
  await submitted;
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "TCP 개정");
  assert.deepEqual(byClass(byClass(env.root, "concept-tags")[0], "tag").map((t) => t.textContent), ["전송"]);
  assert.notEqual(buttons(panelOf(env), "이 구간 새 퀴즈 받기")[0].disabled, true);
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /미확인/);
  assert.match(byClass(panelOf(env), "concept-evidence")[0].textContent, /이 구간의 확인 기록이 없습니다/);
  assert.equal(byName(form, "answer").value, "SYN");
  assert.equal(byClass(env.root, "guide-verdict").length, 1);
  assert.equal(submit.focused, true);
});

test("G30 늦게 온 옛 재조회 응답·실패는 새 근거를 덮지 않고, 마지막 재조회 실패는 저장된 판단으로 상태만 반영한다", async () => {
  const env = await concept();
  let form = await openQuiz(env);
  byName(form, "answer").value = "1";
  const first = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  const r1 = env.pending.at(-1);
  form = await openQuiz(env, 0, "둘째 질문?");
  byName(form, "answer").value = "2";
  const second = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  const r2 = env.pending.at(-1);
  assert.notEqual(r1, r2);
  r2.resolve(ok(afterCheck("둘째", "understood", "checked")));
  await second;
  r1.resolve(ok(afterCheck("첫째", "not_yet", "review")));
  await first;
  openSection(env, 0);
  assert.match(byClass(panelOf(env), "concept-evidence")[0].textContent, /둘째/);
  assert.doesNotMatch(byClass(panelOf(env), "concept-evidence")[0].textContent, /첫째/);
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);

  const env3 = await concept();
  form = await openQuiz(env3);
  byName(form, "answer").value = "1";
  const late = form.listeners.submit(submitEvent);
  env3.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  const f1 = env3.pending.at(-1);
  form = await openQuiz(env3, 0, "둘째 질문?");
  byName(form, "answer").value = "2";
  const fresh = form.listeners.submit(submitEvent);
  env3.pending.at(-1).resolve(judged("understood"));
  await tick();
  env3.pending.at(-1).resolve(ok(afterCheck("둘째", "understood", "checked")));
  await fresh;
  f1.resolve(ok({ error: { message: "DB 오류" } }, 503));
  await late;
  assert.match(byClass(env3.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
  assert.doesNotMatch(texts(env3.root), /근거를 갱신하지 못했습니다/);

  const env2 = await concept();
  form = await openQuiz(env2);
  byName(form, "answer").value = "x";
  const done = form.listeners.submit(submitEvent);
  env2.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  env2.pending.at(-1).resolve(ok({ error: { message: "DB 오류" } }, 503));
  await done;
  assert.match(texts(env2.root), /근거를 갱신하지 못했습니다/);
  assert.match(byClass(env2.root, "concept-summary")[0].textContent, /다시 볼 것/);
});

test("G30 판단 실패·409는 답을 지우지 않고 409면 그 구간 퀴즈를 다시 받게 한다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "기존 답";
  let submitted = form.listeners.submit(submitEvent);
  await form.listeners.submit(submitEvent);
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ error: { message: "AI 퀴즈·판단을 지금 만들 수 없습니다." } }, 503));
  await submitted;
  assert.equal(env.pending.length, count);
  assert.equal(byName(form, "answer").value, "기존 답");
  submitted = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(ok({ error: { message: "노트가 바뀌었습니다. 퀴즈를 다시 받아 주세요." } }, 409));
  await submitted;
  assert.equal(byName(form, "answer").value, "기존 답");
  assert.equal(buttons(panelOf(env), "퀴즈 다시 받기").length, 1);
});

test("퀴즈를 만드는 중 상세창을 닫거나 다른 구간으로 바꾸면 늦은 응답은 버리고 같은 버튼을 바로 다시 쓸 수 있다", async () => {
  const env = await concept();
  let panel = openSection(env, 0);
  const opened = buttons(panel, "이 구간 새 퀴즈 받기")[0].listeners.click();
  const late = env.pending.at(-1);
  panel.listeners.keydown({ key: "Escape", preventDefault() {} });
  late.resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question: "늦은 질문?", quiz_token: "old", section: S0 }] }));
  await opened;
  assert.equal(panel.hidden, true);
  panel = openSection(env, 0);
  assert.doesNotMatch(panel.textContent, /늦은 질문/);
  const again = buttons(panel, "이 구간 새 퀴즈 받기")[0].listeners.click();
  const switched = env.pending.at(-1);
  openSection(env, 1);
  switched.resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question: "바뀐 질문?", quiz_token: "x", section: S0 }] }));
  await again;
  assert.doesNotMatch(panel.textContent, /바뀐 질문/);
  assert.equal(all(panel, (n) => n.tag === "form").length, 0);
  const fresh = buttons(panel, "이 구간 새 퀴즈 받기")[0].listeners.click();
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { post_id: A, section_index: 1 });
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question: "흐름 질문?", quiz_token: "t", section: S1 }] }));
  await fresh;
  assert.match(panel.textContent, /흐름 질문\?/);
});

// --- 같은 질문 다시 답하기(상세창의 그 질문 카드 안) ---

test("같은 버전 기록만 같은 질문에 다시 답할 수 있고 새 확인값으로 제출하면 그 기록이 최신 답으로 바뀐다", async () => {
  const same = { id: "k0", question: "흐름 제어는?", answer: "윈도", verdict: "partial", feedback_html: "<p>더</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: S1 };
  const old = { ...detail().checks[0], section: S1 };
  const env = await concept(detail({ checks: [same, old] }));
  openSection(env, 1);
  const items = cardsIn(env);
  assert.equal(buttons(items[0], "이 질문에 다시 답하기").length, 1);
  assert.equal(buttons(items[1], "이 질문에 다시 답하기").length, 0);
  assert.match(items[1].textContent, /새 퀴즈 받기/);
  const [again] = buttons(items[0], "이 질문에 다시 답하기");
  const top = (n) => { while (n.parentElement) n = n.parentElement; return n; };
  const proto = Object.getPrototypeOf(env.root);
  const focus = proto.focus;
  proto.focus = function () { this.attachedOnFocus = top(this) === top(env.root); focus.call(this); };
  const opening = again.listeners.click();
  await again.listeners.click(); // 발급 중 중복 요청 없음
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}/checks/k0/retry`);
  assert.equal(env.pending.at(-1).opts.method, "POST");
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "흐름 제어는?", quiz_token: "retry-tok", section: S1 }));
  await opening;
  assert.equal(env.pending.length, count);
  const [box] = byClass(cardsIn(env)[0], "concept-retry-box");
  assert.match(box.textContent, /같은 질문에 다시 답합니다[\s\S]*흐름 제어는\?/);
  assert.equal(byClass(panelOf(env), "concept-section-quiz")[0].children.length, 0); // 새 퀴즈 자리가 아니라 카드 안
  const form = all(box, (n) => n.tag === "form")[0];
  assert.equal(byName(form, "answer").focused, true);
  assert.equal(byName(form, "answer").attachedOnFocus, true);
  proto.focus = focus;
  byName(form, "answer").value = "슬라이딩 윈도";
  const submitted = form.listeners.submit(submitEvent);
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body),
    { post_id: A, question: "흐름 제어는?", answer: "슬라이딩 윈도", quiz_token: "retry-tok", section_index: 1 });
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  const latest = { ...same, answer: "슬라이딩 윈도", verdict: "understood" }; // 서버가 같은 기록을 고쳐 돌려준다
  env.pending.at(-1).resolve(ok(detail({ checks: [latest, old], questions: [latest, { ...old }],
    concept: { ...detail().concept, status: "checked", updated_after_check: false } })));
  await submitted;
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
  const [card] = cardsIn(env);
  assert.match(byClass(card, "concept-verdict")[0].textContent, /이해함/);
  assert.match(card.textContent, /슬라이딩 윈도/);
  assert.doesNotMatch(card.textContent, /이전 시도/);
  assert.equal(byClass(env.root, "concept-retry-box").length, 0);
  assert.equal(buttons(card, "이 질문에 다시 답하기")[0].focused, true);
});

test("다시 답하기 확인값 발급이 거절되면 그 카드 안에 이유를 보이고 버튼과 기록은 그대로 둔다", async () => {
  const same = { id: "k0", question: "q", answer: "a", verdict: "not_yet", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: S0 };
  const env = await concept(detail({ checks: [same] }));
  openSection(env, 0);
  const [again] = buttons(panelOf(env), "이 질문에 다시 답하기");
  again.focus();
  const opening = again.listeners.click();
  env.pending.at(-1).resolve(ok({ error: { message: "이 기록 이후 Notebook이 바뀌어 같은 질문에 다시 답할 수 없습니다. 새 퀴즈를 받아 주세요." } }, 409));
  await opening;
  const [card] = cardsIn(env);
  assert.match(byClass(card, "concept-retry-box")[0].textContent, /Notebook이 바뀌어[\s\S]*새 퀴즈를 받아 주세요/);
  assert.equal(buttons(panelOf(env), "이 질문에 다시 답하기")[0], again);
  assert.notEqual(again.disabled, true);
  assert.equal(again.focused, true);
});

test("같은 구간의 새 퀴즈와 재응답 입력은 서로 다른 id와 자기 textarea를 가리키는 label을 가진다", async () => {
  const same = { id: "k0", question: "연결?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    same_version: true, section: S0 };
  const env = await concept(detail({ checks: [same] }));
  openSection(env, 0);
  const opening = buttons(panelOf(env), "이 질문에 다시 답하기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "연결?", quiz_token: "r", section: S0 }));
  await opening;
  await openQuiz(env);
  const forms = all(panelOf(env), (n) => n.tag === "form" && cls(n, "guide-answer"));
  assert.equal(forms.length, 2);
  const ids = forms.map((f) => byName(f, "answer").id);
  assert.equal(new Set(ids).size, 2);
  forms.forEach((f, i) => assert.equal(all(f, (n) => n.tag === "label")[0].htmlFor, ids[i]));
});

test("재조회로 질문 카드가 교체돼도 사용자가 옮긴 다시 답하기 버튼 포커스를 같은 질문에 복원한다", async () => {
  const same = { id: "k0", question: "연결?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    same_version: true, section: S0 };
  const env = await concept(detail({ checks: [same] }));
  openSection(env, 0);
  const form = await openQuiz(env);
  const retryButton = buttons(panelOf(env), "이 질문에 다시 답하기")[0];
  env.globals.document.body = env.root;
  const evidence = byClass(panelOf(env), "concept-evidence")[0];
  const replace = evidence.replaceChildren.bind(evidence);
  evidence.replaceChildren = (...nodes) => { env.globals.document.activeElement = env.root; replace(...nodes); };
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  retryButton.focus();
  env.globals.document.activeElement = retryButton;
  env.pending.at(-1).resolve(ok(detail({ checks: [same] })));
  await sent;
  const nextButton = buttons(panelOf(env), "이 질문에 다시 답하기")[0];
  assert.notEqual(nextButton, retryButton);
  assert.equal(nextButton.focused, true);
});

test("재응답 입력 중 재조회는 실제 포커스와 선택 범위를 복원한다", async () => {
  const same = { id: "k0", question: "연결?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    same_version: true, section: S0 };
  const env = await concept(detail({ checks: [same] }));
  openSection(env, 0);
  const opening = buttons(panelOf(env), "이 질문에 다시 답하기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "연결?", quiz_token: "r", section: S0 }));
  await opening;
  const answer = byName(byClass(env.root, "concept-retry-box")[0], "answer");
  const form = await openQuiz(env);
  let restored = 0;
  answer.focus = () => { restored++; env.globals.document.activeElement = answer; };
  answer.value = "쓰는 중";
  answer.setSelectionRange(2, 4);
  answer.focus();
  env.globals.document.body = env.root;
  const evidence = byClass(panelOf(env), "concept-evidence")[0];
  const replace = evidence.replaceChildren.bind(evidence);
  evidence.replaceChildren = (...nodes) => { env.globals.document.activeElement = env.root; replace(...nodes); };
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("partial"));
  await tick();
  env.pending.at(-1).resolve(ok(detail({ checks: [same] })));
  await sent;
  assert.equal(restored, 2);
  assert.equal(answer.selectionStart, 2);
  assert.equal(answer.selectionEnd, 4);
  assert.equal(byName(byClass(env.root, "concept-retry-box")[0], "answer"), answer);
});

test("카드 안 재응답 상자는 같은 창의 새 퀴즈 제출로 다시 그려도 입력 중인 답과 함께 남고, 닫기로 접는다", async () => {
  const same = { id: "k0", question: "연결?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: S0 };
  const env = await concept(detail({ checks: [same] }));
  openSection(env, 0);
  const opening = buttons(panelOf(env), "이 질문에 다시 답하기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "연결?", quiz_token: "r", section: S0 }));
  await opening;
  const answer = byName(byClass(env.root, "concept-retry-box")[0], "answer");
  answer.value = "쓰는 중";
  const form = await openQuiz(env, 0); // 같은 구간 창의 새 퀴즈(구간을 다시 눌러도 같은 구간이면 창을 그대로 둔다)
  byName(form, "answer").value = "다른 답";
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("partial"));
  await tick();
  const newer = { ...same, id: "k1", created_at: "2026-12-13T00:00:00.000Z" };
  env.pending.at(-1).resolve(ok(detail({ checks: [newer], questions: [{ ...newer }] })));
  await sent;
  const [box] = byClass(cardsIn(env)[0], "concept-retry-box");
  assert.ok(box);
  assert.equal(byName(box, "answer"), answer);
  assert.equal(answer.value, "쓰는 중");
  buttons(box, "다시 답하기 닫기")[0].listeners.click();
  assert.equal(byClass(env.root, "concept-retry-box").length, 0);
  assert.equal(buttons(panelOf(env), "이 질문에 다시 답하기")[0].focused, true);
});

// --- 노트 해당 영역으로 이동(상세창 링크) ---

async function openNoteFromSection(index, sections, headings) {
  const env = await concept(detail({ sections }));
  const link = links(openSection(env, index)).find((a) => a.textContent === "Notebook에서 이 구간 보기");
  link.listeners.click({}); // 링크 기본 동작(href 이동)은 막지 않는다
  env.location.hash = link.href;
  env.window.scrollTo = (x, y) => { env.scrolledTo = [x, y]; };
  const proto = Object.getPrototypeOf(env.root);
  const original = proto.querySelectorAll;
  proto.querySelectorAll = function (sel) { return sel === "h1, h2, h3, h4, h5, h6" ? headings : original.call(this, sel); };
  try {
    const routed = env.module("main.js").route();
    env.pending.at(-1).resolve(ok({ id: A, title: "TCP", author: "나", created_at: "2026-12-01T00:00:00.000Z", updated_at: null,
      tags: [], body: "b", body_html: "<p>b</p>", comments: [] }));
    await routed;
  } finally {
    proto.querySelectorAll = original;
  }
  return env;
}

test("Notebook에서 이 구간 보기는 Notebook 보기로 가서 그 구간이 속한 헤딩으로, 헤딩 없는 구간은 노트 맨 위로 스크롤한다", async () => {
  const sections = [{ index: 0, title: "본문", level: "incomplete", answered: 0, score: 50, heading: null },
    { index: 1, title: "흐름", level: "partial", answered: 1, score: 35, heading: 1 }];
  let heads = [new Element("h1"), new Element("h2")];
  let env = await openNoteFromSection(1, sections, heads);
  assert.equal(env.root.dataset.view, "detail");
  assert.deepEqual(heads.map((h) => h.scrolledIntoView === true), [false, true]);
  assert.equal(heads[1].tabIndex, -1);
  assert.equal(heads[1].focused, true);
  heads = [new Element("h1"), new Element("h2")];
  env = await openNoteFromSection(0, sections, heads);
  assert.deepEqual(env.scrolledTo, [0, 0]);
  assert.ok(heads.every((h) => !h.scrolledIntoView));
});

test("구간 이동 값은 한 번만 쓰이고 다른 노트나 직접 연 Notebook 보기에는 영향이 없다", async () => {
  const heads = [new Element("h1"), new Element("h2")];
  const env = await openNoteFromSection(0, [{ index: 0, title: "흐름", level: "partial", answered: 1, score: 35, heading: 1 }], heads);
  assert.equal(heads[1].scrolledIntoView, true);
  heads[1].scrolledIntoView = false;
  const again = env.module("main.js").route();
  env.pending.at(-1).resolve(ok({ id: A, title: "TCP", author: "나", created_at: "2026-12-01T00:00:00.000Z", updated_at: null,
    tags: [], body: "b", body_html: "<p>b</p>", comments: [] }));
  await again;
  assert.equal(heads[1].scrolledIntoView, false);
  const view = env.module("view.js");
  view.rememberNoteHeading(B, 0);
  assert.equal(view.takeNoteHeading(A), undefined);
  assert.equal(view.takeNoteHeading(B), undefined);
});

// --- 함께 알면 좋은 개념: 개념 상세에서 제거(향후 노트 내부로, docs/CONCEPT_DETAIL_PLAN.md TODO) ---

test("개념 상세에는 함께 알면 좋은 개념 영역·AI 추천 버튼이 없고 AI 추천을 요청하지 않는다", async () => {
  const env = await concept();
  assert.equal(byClass(env.root, "concept-ai").length, 0);
  assert.equal(byClass(env.root, "concept-topic").length, 0);
  assert.equal(buttons(env.root, "AI 추천 받기").length, 0);
  assert.doesNotMatch(texts(env.root), /함께 알면 좋은 개념|AI 일반 개념 추천/);
  assert.ok(env.pending.every((r) => !r.url.endsWith("/related-topics")));
});

test("없는 개념은 오류를 보인다", async () => {
  const env = await setup(`#/assistant/concepts/${A}`);
  env.pending[0].resolve(ok({ error: { message: "게시글을 찾을 수 없습니다." } }, 404));
  await tick(); await tick();
  assert.match(texts(env.root), /게시글을 찾을 수 없습니다/);
});

// --- 공용 퀴즈 세션(guide.js showQuizSession) 계약: 개념 상세가 더 쓰지 않아도 함수 계약은 유지한다 ---

const session = { post: { id: A, title: "TCP" }, questions: [
  { question: "첫 질문?", quiz_token: "t1", section: { index: 0, total: 2, title: "연결" } },
  { question: "둘째 질문?", quiz_token: "t2", section: { index: 1, total: 2, title: "흐름" } }] };
async function submitPart(env, part, answer, reply) {
  const form = all(part, (n) => n.tag === "form")[0];
  byName(form, "answer").value = answer;
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(reply);
  await sent;
  return form;
}
async function sessionBox(compact) {
  const env = await concept();
  const box = new Element("div");
  env.root.append(box);
  env.module("guide.js").showQuizSession(box, session, async () => {}, () => {}, compact ? { compact: true } : {});
  return { env, box, parts: byClass(box, "guide-quiz-part") };
}

test("compact 세션은 판단받은 질문 블록을 숨기고 다음 질문으로, 모두 제출하면 완료 안내로 포커스를 옮긴다", async () => {
  const { env, box, parts } = await sessionBox(true);
  const progress = byClass(box, "guide-quiz-progress")[0];
  assert.equal(progress.textContent, "이번 세션 확인 0/2개");
  await submitPart(env, parts[0], "첫 답", judged("partial"));
  assert.equal(parts[0].hidden, true);
  assert.equal(byName(parts[1], "answer").focused, true);
  await submitPart(env, parts[1], "둘째 답", judged("understood"));
  const [done] = byClass(box, "guide-quiz-done");
  assert.equal(done.focused, true);
  assert.equal(progress.textContent, "이번 세션 확인 2/2개");
});

test("compact 세션 제출이 판단 실패·409면 질문 블록을 숨기지 않고 답을 남긴다", async () => {
  const { env, box, parts } = await sessionBox(true);
  let form = await submitPart(env, parts[0], "남길 답", ok({ error: { message: "AI 퀴즈·판단을 지금 만들 수 없습니다." } }, 503));
  assert.notEqual(parts[0].hidden, true);
  assert.equal(byName(form, "answer").value, "남길 답");
  form = await submitPart(env, parts[1], "충돌 답", ok({ error: { message: "노트가 바뀌었습니다. 퀴즈를 다시 받아 주세요." } }, 409));
  assert.notEqual(parts[1].hidden, true);
  assert.equal(byName(form, "answer").value, "충돌 답");
  assert.equal(byClass(box, "guide-quiz-done").length, 0);
});

test("가이드 메인 퀴즈 세션(compact 아님)은 제출한 질문을 숨기지 않는다", async () => {
  const { env, box, parts } = await sessionBox(false);
  await submitPart(env, parts[0], "x", judged("partial"));
  assert.notEqual(parts[0].hidden, true);
  assert.match(texts(box), /이번 세션 확인 1\/2개 · 나머지 구간은 아직 확인하지 않았습니다/);
});
