// 홈 그래프 화면 테스트: 실제 app.js를 최소 DOM과 지연 fetch로 실행한다.
// 실행: node --experimental-vm-modules --test tests/home_graph.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { loadApp } = require("./helpers/load-app.cjs");

class Element {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.textContent = "";
    this.attrs = {};
    const vars = {};
    this.style = { setProperty: (k, v) => { vars[k] = v; }, vars };
    this.dataset = {};
    this.rect = { left: 0, top: 0, width: 600, height: 400 }; // 그래프 영역 크기로도 쓴다
    this.listeners = {};
  }
  get firstElementChild() { return this.children.find((n) => n instanceof Element) ?? null; }
  getBoundingClientRect() { return this.rect; }
  append(...c) { this.children.push(...c); }
  prepend(...c) { this.children.unshift(...c); }
  replaceChildren(...c) { this.children = c; }
  addEventListener(type, fn, options) { this.listeners[type] = Object.assign(fn, { options }); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return k === "href" && this.href !== undefined ? this.href : this.attrs[k] ?? null; }
  removeAttribute(k) { delete this.attrs[k]; }
  // 사용자 데이터를 HTML로 해석하는 경로가 생기면 바로 드러나게 한다.
  set innerHTML(_) { throw new Error("innerHTML used"); }
}

function all(node, pred, out = []) {
  if (!(node instanceof Element)) return out;
  if (pred(node)) out.push(node);
  node.children.forEach((c) => all(c, pred, out));
  return out;
}
const byClass = (root, cls) => all(root, (n) => (n.className || "").split(" ").includes(cls));
const text = (root) => all(root, () => true).map((n) => n.textContent).join(" ");
const tick = () => new Promise((r) => setImmediate(r));

async function setup(hash = "#/") {
  const root = new Element("main");
  const navLinks = ["#/", "#/list", "#/new", "#/assistant"].map((href) => Object.assign(new Element("a"), { href }));
  const pending = [];
  const observers = [];
  const location = { hash };
  const { module } = await loadApp({
    document: {
      getElementById: () => root,
      createElement: (t) => new Element(t),
      createElementNS: (ns, t) => Object.assign(new Element(t), { ns }),
      querySelectorAll: () => navLinks,
    },
    location,
    window: { addEventListener() {}, innerWidth: 1000, innerHeight: 800 },
    requestAnimationFrame: (callback) => callback(),
    fetch: (url) => new Promise((resolve) => pending.push({ url, resolve })),
    FormData: class {}, // 브라우저 전역. api.js가 본문 종류를 구분할 때 쓴다.
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; observers.push(this); }
      observe(target) { (this.targets ??= []).push(target); }
      disconnect() { this.disconnected = true; }
    },
    console, Date, encodeURIComponent, decodeURIComponent,
  });
  return { root, navLinks, pending, observers, location, module, route: module("main.js").route };
}
const ok = (data) => ({ ok: true, status: 200, json: async () => data });
const post = (i, extra = {}) => ({
  id: String(i).padStart(24, "0"), title: `노트 ${i}`, author: "a", tags: [], comment_count: 0,
  created_at: "2026-12-11T00:00:00.000Z", ...extra,
});

// 글 목록·연결·학습 점수(점 온도)를 함께 요청하고, 모두 받은 뒤 한 번만 배치한다.
async function renderHome(posts, links = ok({ links: [], min_score: 0.8 }), status = ok({ notes: [] })) {
  const env = await setup("#/");
  assert.equal(env.pending[0].url, "/api/posts");
  assert.equal(env.pending[1].url, "/api/graph/links");
  assert.equal(env.pending[2].url, "/api/study/status");
  env.pending[0].resolve(ok({ posts }));
  env.pending[1].resolve(links);
  env.pending[2].resolve(status);
  await tick(); await tick();
  return env;
}
const px = (v) => { assert.match(String(v), /^-?\d+(\.\d+)?(px)?$/); return Number(String(v).replace("px", "")); };
const place = (li) => [px(li.style.left), px(li.style.top)];
const SVG_NS = "http://www.w3.org/2000/svg";
const lines = (root) => all(root, (n) => n.tag === "line");
const itemOf = (root, id) => all(root, (n) => n.tag === "li" && n.children[0].href === `#/posts/${id}`)[0];
const ends = (line) => ["x1", "y1", "x2", "y2"].map((k) => px(line.attrs[k]));
const linksOk = (links) => ok({ min_score: 0.8, links });
// 가짜 그래프 영역(600×400, 왼쪽 위 0,0)의 가운데(300, 200)에서 뷰포트(1000×800)의 10%만큼 위·왼쪽.
const CENTER = [200, 120];
const offsets = (root) => all(root, (n) => n.tag === "li").map((li) => place(li).map((v, i) => v - CENTER[i]));

test("글 0개: 점 없이 빈 상태와 작성 링크를 보여 준다", async () => {
  const { root } = await renderHome([]);
  assert.equal(byClass(root, "node").length, 0);
  assert.equal(byClass(root, "home-title")[0].textContent, "Note it. Own it.");
  assert.equal(byClass(root, "home-note")[0].textContent, "임시 화면입니다.");
  assert.equal(byClass(root, "graph-meta")[0].className, "graph-meta");
  assert.equal(byClass(root, "graph-count")[0].textContent, "Notebook 0개");
  assert.match(text(root), /아직 Notebook이 없습니다/);
  assert.ok(all(root, (n) => n.href === "#/new").length === 1);
});

test("글 1개: 점 하나가 상세 링크이고 레이블이 제목이다", async () => {
  const { root } = await renderHome([post(1)]);
  const stage = byClass(root, "home-stage")[0];
  assert.deepEqual(stage.children.map((n) => n.className), ["graph-canvas", "home-left", "home-visual"]);
  assert.equal(stage.children[2].children[0].className, "graph-meta");
  assert.equal(byClass(root, "home-create")[0].href, "#/new");
  const nodes = byClass(root, "node");
  assert.equal(nodes.length, 1);
  assert.equal(nodes[0].tag, "a");
  assert.equal(nodes[0].href, `#/posts/${post(1).id}`);
  assert.equal(byClass(nodes[0], "label")[0].textContent, "노트 1");
  assert.equal(all(root, (n) => n.attrs["aria-label"] === "Notebook 1개").length, 1);
  assert.equal(byClass(root, "graph-count")[0].textContent, "Notebook 1개");
  assert.match(byClass(root, "graph-help")[0].textContent, /Tab → Enter/);
});

test("글 여러 개: 목록 순서대로 모든 글이 점이 되고(Tab 순서 유지) 위치는 결정적이고 처음 크기는 오른쪽 영역에 맞는다", async () => {
  const posts = Array.from({ length: 30 }, (_, i) => post(i));
  const { root } = await renderHome(posts);
  const nodes = byClass(root, "node");
  assert.deepEqual(nodes.map((n) => n.href), posts.map((p) => `#/posts/${p.id}`));
  const places = all(root, (n) => n.tag === "li").map(place);
  const xs = places.map(([x]) => x), ys = places.map(([, y]) => y);
  assert.ok(Math.max(...xs) - Math.min(...xs) + 112 <= 600.1, "점·레이블 전체 폭이 오른쪽 영역 폭 이내");
  assert.ok(Math.max(...ys) - Math.min(...ys) + 66 <= 400.1, "점·레이블 전체 높이가 오른쪽 영역 높이 이내");
  const again = all((await renderHome(posts)).root, (n) => n.tag === "li").map(place);
  assert.deepEqual(again, places);
  assert.equal(new Set(places.map(String)).size, 30);
});

const glowMatchesScreen = (root, width = 600) => {
  for (const li of all(root, (n) => n.tag === "li")) {
    assert.equal(li.children[0].style.vars["--node-position"], `${Math.round(Math.max(0, Math.min(1, place(li)[0] / width)) * 100)}%`);
  }
};

// 수정 Task 2(2026-12-16): 원점(피봇)에는 경계 상자 가운데 대신 중요도(표시된 노트 사이 유효한 연결 수)가 가장 큰 노트가 온다.
// 연결이 없거나 동점이면 id 오름차순 첫 노트다. 목록(Tab) 순서는 그대로다.
test("원점(피봇)은 그래프 영역 가운데에서 뷰포트 10%만큼 위·왼쪽이고, 연결이 없으면 id가 가장 작은 노트가 그 자리에 온다", async () => {
  const posts = [post(3), post(5), post(1), post(4), post(2)];
  const { root } = await renderHome(posts);
  assert.deepEqual(byClass(root, "node").map((n) => n.href), posts.map((p) => `#/posts/${p.id}`));
  assert.deepEqual(place(itemOf(root, post(1).id)), CENTER);
  glowMatchesScreen(root, 1000);
});

test("홈은 표시된 노트 사이 유효한 연결이 가장 많은 노트를 피봇에 두고, 목록 밖·자기 연결은 세지 않는다", async () => {
  const posts = [post(1), post(2), post(3), post(4), post(5)];
  const ghost = (i) => ({ source: posts[4].id, target: post(90 + i).id, score: 0.95 });
  const { root } = await renderHome(posts, linksOk([
    { source: posts[2].id, target: posts[0].id, score: 0.82 }, { source: posts[2].id, target: posts[1].id, score: 0.81 },
    { source: posts[3].id, target: posts[2].id, score: 0.83 }, { source: posts[0].id, target: posts[1].id, score: 0.9 },
    { source: posts[4].id, target: posts[4].id, score: 1 }, ghost(1), ghost(2), ghost(3), ghost(4)]));
  assert.deepEqual(place(itemOf(root, posts[2].id)), CENTER);
  assert.deepEqual(byClass(root, "node").map((n) => n.href), posts.map((p) => `#/posts/${p.id}`));
});

test("홈 중심 노트는 모바일 크기로 바뀌어도 새 피봇에 있다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const env = await renderHome(posts, linksOk([{ source: posts[1].id, target: posts[3].id, score: 0.9 },
    { source: posts[1].id, target: posts[2].id, score: 0.85 }]));
  byClass(env.root, "graph-fit")[0].rect = { left: 16, top: 300, width: 358, height: 380 };
  env.observers.forEach((o) => o.callback());
  // 뷰포트(1000×800) 10%: (16 + 179 - 100, 300 + 190 - 80)
  assert.deepEqual(place(itemOf(env.root, posts[1].id)), [95, 410]);
});

test("그래프 층은 오른쪽 영역 밖 전체 화면에 놓이고, 왼쪽 콘텐츠·안내가 그 위에 온다", async () => {
  const { root } = await renderHome([post(1), post(2)]);
  const canvas = byClass(root, "graph-canvas")[0];
  const area = byClass(root, "graph")[0];
  assert.equal(byClass(area, "graph-canvas").length, 0, "그래프 층은 오른쪽 영역 안에 갇히지 않는다");
  assert.equal(byClass(area, "graph-fit").length, 1, "오른쪽 영역에는 맞춤 배율 기준 상자만 남는다");
  const stage = byClass(root, "home-stage")[0];
  assert.equal(stage.children[0], canvas, "그래프 층을 먼저 두어 왼쪽 콘텐츠·안내가 위에 그려진다");
  assert.deepEqual(stage.children.slice(1).map((n) => n.className), ["home-left", "home-visual"]);
});

test("휠은 페이지 대신 그래프를 원점 기준으로 확대·축소하고 0.5~3배에 갇힌다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const env = await renderHome(posts, linksOk([{ source: posts[0].id, target: posts[1].id, score: 0.9 }]));
  const wheel = byClass(env.root, "home-stage")[0].listeners.wheel; // 홈 화면 어디서 굴려도
  assert.equal(wheel.options?.passive, false, "기본 스크롤을 막으려면 passive가 아니어야 한다");
  const before = offsets(env.root);
  const ratio = (after) => after.flatMap((o, i) => o.map((v, k) => (before[i][k] ? v / before[i][k] : null))).filter((r) => r !== null);
  const send = (deltaY, ctrlKey = false) => { let prevented = false; wheel({ deltaY, ctrlKey, preventDefault() { prevented = true; } }); return prevented; };

  assert.equal(send(-200), true);
  const zoomed = ratio(offsets(env.root));
  assert.ok(zoomed[0] > 1 && zoomed.every((r) => Math.abs(r - zoomed[0]) < 0.02), `가운데 기준 같은 비율 ${zoomed}`);
  const [line] = all(env.root, (n) => n.tag === "line");
  const [a, b] = [itemOf(env.root, posts[0].id), itemOf(env.root, posts[1].id)].map(place);
  assert.deepEqual(["x1", "y1", "x2", "y2"].map((k) => px(line.attrs[k])), [...a, ...b], "선도 같은 변환을 따른다");
  glowMatchesScreen(env.root, 1000);

  for (let i = 0; i < 50; i++) send(-500);
  assert.ok(ratio(offsets(env.root)).every((r) => Math.abs(r - 3) < 0.02), "최대 3배");
  const outside = all(env.root, (n) => n.tag === "li").map(place).filter(([x, y]) => x < 0 || x > 600 || y < 0 || y > 400);
  assert.ok(outside.length > 0, "확대하면 원래 오른쪽 영역 밖 좌표에도 점을 그린다");
  for (let i = 0; i < 80; i++) send(500, true); // 트랙패드 핀치도 같은 경로
  assert.ok(ratio(offsets(env.root)).every((r) => Math.abs(r - 0.5) < 0.02), "최소 0.5배");
});

test("창 크기가 바뀌면 배치는 그대로 두고 맞춤 배율만 다시 계산한다", async () => {
  const env = await renderHome([post(1), post(2), post(3), post(4), post(5)]);
  const before = offsets(env.root);
  const area = byClass(env.root, "graph-fit")[0];
  assert.equal(env.observers.length, 1);
  assert.ok(env.observers[0].targets.includes(area), "맞춤 배율 기준인 오른쪽 영역 크기를 지켜본다");
  area.rect = { left: 0, top: 0, width: 300, height: 200 };
  env.observers[0].callback();
  const after = all(env.root, (n) => n.tag === "li").map((li) => place(li).map((v, i) => v - [50, 20][i]));
  const ratios = after.flatMap((o, i) => o.map((v, k) => (before[i][k] ? v / before[i][k] : null))).filter((r) => r !== null);
  assert.ok(ratios.every((r) => Math.abs(r - ratios[0]) < 0.02), `같은 배치를 같은 비율로 ${ratios}`);
  glowMatchesScreen(env.root, 1000);
  env.location.hash = "#/new";
  await env.route();
  env.observers[0].callback(); // 다른 화면으로 간 뒤에는 관찰을 멈춘다
  assert.equal(env.observers[0].disconnected, true);
});

test("제목의 HTML은 해석하지 않고 글자로 넣는다", async () => {
  const title = '<img src=x onerror="alert(1)">';
  const { root } = await renderHome([post(1, { title })]); // innerHTML을 쓰면 Element가 예외를 던짐
  assert.equal(byClass(root, "label")[0].textContent, title);
});

test("연결 응답 전에는 그리지 않고, 연결이 0개면 선과 안내 없이 점만 보여 준다", async () => {
  const env = await setup("#/");
  env.pending[0].resolve(ok({ posts: [post(1), post(2)] }));
  await tick(); await tick();
  assert.equal(byClass(env.root, "node").length, 0);
  const { root } = await renderHome([post(1), post(2)]);
  assert.equal(byClass(root, "node").length, 2);
  assert.equal(all(root, (n) => ["svg", "line", "path"].includes(n.tag)).length, 0);
  assert.equal(byClass(root, "graph-link-note").length, 0);
  assert.equal(all(root, (n) => n.tag === "h1")[0].textContent, "Note it. Own it.");
  assert.doesNotMatch(text(root), /선이 없습니다/);
  assert.equal(byClass(root, "graph").length, 1);
});

test("목록 항목 전체가 상세 링크이고 작성자·날짜·note 수를 나누어 보여 준다", async () => {
  const { root, navLinks, pending } = await setup("#/list");
  pending[0].resolve(ok({ posts: [post(1)] }));
  await tick();
  assert.match(text(root), /Notebook 목록/);
  assert.equal(byClass(root, "node").length, 0);
  const row = byClass(root, "post-row")[0];
  assert.equal(byClass(root, "card")[0].firstElementChild, row);
  assert.equal(row.href, `#/posts/${post(1).id}`);
  assert.equal(byClass(row, "post-title")[0].textContent, "노트 1");
  const details = byClass(row, "post-row-meta")[0].children;
  assert.equal(details.length, 3);
  assert.deepEqual(details.map((item) => item.tag), ["span", "time", "span"]);
  assert.equal(details[0].textContent, "a");
  assert.equal(details[2].textContent, "Sticky Memo 0");
  assert.deepEqual(navLinks.map((a) => a.attrs["aria-current"] ?? null), [null, "page", null, null]);
});

test("늦게 도착한 홈 그래프 응답이 이후 화면을 덮어쓰지 않는다", async () => {
  const env = await setup("#/");
  const { root, pending, navLinks } = env;
  env.location.hash = "#/new";
  await env.route();
  pending[0].resolve(ok({ posts: [post(1)] }));
  await tick();
  assert.equal(root.children[0].textContent, "글 작성");
  assert.equal(byClass(root, "node").length, 0);
  assert.equal(navLinks[2].attrs["aria-current"], "page");
});

// --- AI 추천 연결(시험 적용) ---


test("연결된 점 중심끼리 같은 화면 좌표로 선을 그리고, 점수가 높을수록 밝다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const { root } = await renderHome(posts, linksOk([
    { source: posts[0].id, target: posts[1].id, score: 0.95 },
    { source: posts[2].id, target: posts[3].id, score: 0.8 }]));
  const canvas = byClass(root, "graph-canvas")[0];
  const svg = canvas.children[0];
  assert.equal(svg.tag, "svg");
  assert.equal(svg.ns, SVG_NS);
  assert.equal(svg.attrs.class, "graph-links");
  assert.equal(svg.attrs["aria-hidden"], "true");
  assert.equal(canvas.children[1].className, "graph-area"); // 점 목록이 선 위에 온다
  const [strong, weak] = lines(svg);
  assert.equal(lines(svg).length, 2);
  assert.deepEqual(ends(strong), [...place(itemOf(root, posts[0].id)), ...place(itemOf(root, posts[1].id))]);
  assert.deepEqual(ends(weak), [...place(itemOf(root, posts[2].id)), ...place(itemOf(root, posts[3].id))]);
  const [hi, lo] = [strong, weak].map((l) => Number(l.attrs["stroke-opacity"]));
  assert.ok(hi > lo && hi <= 0.6 && lo >= 0.3, `${hi} ${lo}`); // 기준값 바로 위 연결도 보이되 노드보다 약하게
  assert.equal(byClass(root, "node")[0].href, `#/posts/${posts[0].id}`);
  assert.equal(byClass(byClass(root, "graph-meta")[0], "graph-link-note")[0].textContent, "선: AI 추천 연결 (내용 유사도)");
});

test("연결된 점이 연결 안 된 점보다 가깝게 놓인다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const { root } = await renderHome(posts, linksOk([{ source: posts[0].id, target: posts[2].id, score: 0.83 }]));
  const at = (p) => place(itemOf(root, p.id));
  const d = (a, b) => Math.hypot(at(a)[0] - at(b)[0], at(a)[1] - at(b)[1]);
  const linked = d(posts[0], posts[2]);
  for (const [a, b] of [[0, 1], [0, 3], [1, 2], [1, 3], [2, 3]]) assert.ok(linked < d(posts[a], posts[b]), `${a}-${b}`);
});

test("연결 API가 실패하거나 형식이 틀려도 점은 겹치지 않게 펼쳐 보이고 선만 생략한다", async () => {
  const posts = [post(1), post(2), post(3)];
  for (const response of [{ ok: false, status: 503, json: async () => ({ error: { message: "꺼짐" } }) }, ok({}), ok({ links: null })]) {
    const { root } = await renderHome(posts, response);
    assert.equal(byClass(root, "node").length, 3);
    assert.equal(new Set(all(root, (n) => n.tag === "li").map((li) => String(place(li)))).size, 3);
    assert.equal(all(root, (n) => n.tag === "svg").length, 0);
    assert.equal(byClass(root, "graph-link-note").length, 0);
    assert.equal(byClass(root, "error").length, 0);
    assert.doesNotMatch(text(root), /꺼짐/);
  }
});

test("현재 점에 없는 글을 가리키는 연결은 그리지 않는다", async () => {
  const posts = [post(1), post(2)];
  const { root } = await renderHome(posts, linksOk([
    { source: posts[0].id, target: post(9).id, score: 0.9 }, { source: posts[0].id, target: posts[1].id, score: 0.85 }]));
  assert.equal(lines(root).length, 1);
});

test("응답이 늦게 오면 이후 화면에 그래프를 그리지 않는다", async () => {
  const posts = [post(1), post(2)];
  const env = await setup("#/");
  env.location.hash = "#/new";
  await env.route();
  env.pending[0].resolve(ok({ posts }));
  env.pending[1].resolve(linksOk([{ source: posts[0].id, target: posts[1].id, score: 0.9 }]));
  env.pending.find((p) => p.url === "/api/study/status").resolve(ok({ notes: [] }));
  await tick(); await tick();
  assert.equal(all(env.root, (n) => n.tag === "svg").length, 0);
  assert.equal(byClass(env.root, "node").length, 0);
  assert.equal(env.root.children[0].textContent, "글 작성");
});

// --- 학습 점수 온도(2026-12-15 사용자 확정: 학습 가이드 노드·레이블 방식 통일) ---
const fs = require("node:fs");
const studyRow = (p, score) => ({ id: p.id, title: p.title, status: "unchecked", score, last_checked_at: null, updated_after_check: false, quiz_available: true });

test("홈 점 색은 학습 가이드와 같은 학습 점수 온도이고, 점수 숫자는 글자·읽기 이름·툴팁 어디에도 없다", async () => {
  const posts = [post(1), post(2), post(3)];
  const env = await renderHome(posts, undefined, ok({ notes: [studyRow(posts[1], 90), studyRow(posts[0], 10)] }));
  const { scoreColor } = env.module("guide.js");
  const nodes = byClass(env.root, "node");
  assert.deepEqual(nodes.map((n) => n.style.vars["--guide-temp"] ?? null), [scoreColor(10), scoreColor(90), null]); // 점수 없는 글은 온도 없음
  assert.deepEqual(nodes.map((n) => n.className.split(" ").includes("has-temp")), [true, true, false]);
  assert.doesNotMatch(text(env.root), /\d+\s*점/);
  for (const n of nodes) {
    assert.doesNotMatch(`${n.title} ${n.attrs["aria-label"] ?? ""}`, /점수|\d+\s*점/);
  }
});

test("학습 점수 요청이 실패해도 홈 그래프는 그대로 그리고 점만 온도 없이 둔다", async () => {
  const posts = [post(1), post(2)];
  const env = await renderHome(posts, undefined, { ok: false, status: 503, json: async () => ({ error: { message: "꺼짐" } }) });
  const nodes = byClass(env.root, "node");
  assert.equal(nodes.length, 2);
  assert.ok(nodes.every((n) => !n.className.split(" ").includes("has-temp") && !n.style.vars["--guide-temp"]));
  assert.doesNotMatch(text(env.root), /꺼짐/);
});

test("홈 레이블은 간선 SVG 뒤(위 레이어)에 그려지고, 휠 확대·축소는 그대로다", async () => {
  const posts = [post(1), post(2)];
  const env = await renderHome(posts, linksOk([{ source: posts[0].id, target: posts[1].id, score: 0.9 }]), ok({ notes: posts.map((p) => studyRow(p, 50)) }));
  const [canvas] = byClass(env.root, "graph-canvas");
  assert.deepEqual(canvas.children.map((n) => n.tag), ["svg", "ul"]);
  const [stage] = byClass(env.root, "home-stage");
  assert.equal(stage.listeners.wheel.options.passive, false);
});

test("홈 온도 점 CSS: 호버·포커스 때도 온도 색을 유지하고(흰 위치 글로우로 바뀌지 않음) 상태 모양은 쓰지 않는다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rule = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].find(([, sel]) => sel.split(",").some((x) => x.trim() === ".graph-canvas .node.has-temp .dot"));
  assert.ok(rule, "홈 온도 점 규칙");
  assert.match(rule[2], /border-color:\s*var\(--guide-temp\)/);
  assert.match(rule[2], /background:[^;]*var\(--guide-temp\)/);
});

test("제목이 호버·포커스 때만 보이는 노드도 읽기 이름은 제목이다(점수·작성자 없음)", async () => {
  const posts = [post(1), post(2)];
  const { root } = await renderHome(posts);
  assert.deepEqual(byClass(root, "node").map((n) => n.attrs["aria-label"]), ["노트 1", "노트 2"]);
});

test("홈 노드 키보드 포커스는 네모 윤곽 없이 호버와 같은 점 확대·글로우·레이블 효과만 보인다(다른 포커스 윤곽은 그대로)", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({ sels: sel.split(",").map((x) => x.trim()), body }));
  assert.ok(rules.some((r) => r.sels.includes(".graph-canvas .node:focus-visible") && /outline:\s*none/.test(r.body)), "홈 노드 포커스 윤곽 없음");
  for (const part of [".dot", ".label"]) { // 호버와 포커스가 같은 규칙을 공유한다
    assert.ok(rules.some((r) => r.sels.includes(`.node:hover ${part}`) && r.sels.includes(`.node:focus-visible ${part}`)), part);
  }
  assert.ok(rules.some((r) => r.sels.includes(":focus-visible") && /outline:\s*2px solid/.test(r.body)), "전역 포커스 윤곽 유지");
  assert.ok(!rules.some((r) => r.sels.some((s) => /^(\.node|\.guide-focus-map[^,]*|\.concept-graph[^,]*):focus-visible$/.test(s)) && /outline:\s*none/.test(r.body)), "다른 그래프 포커스 윤곽 유지");
});

// 2026-12-16 사용자 요청: 홈 노드 점 지름 16px → 8px. 배치 좌표 = 점 중심이 되도록 홈 항목만 -4px 올린다.
// 마우스 반응 영역은 보이는 점뿐이다(tests/graph_hit_target.test.cjs). 가이드 그래프 점·오프셋은 그대로.
test("홈 노드 점은 8px이고 점 중심이 배치 좌표(=연결선 끝)에 온다; 가이드 점·오프셋은 그대로", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({ sels: sel.split(",").map((x) => x.trim()), body }));
  const decl = (sel, prop) => {
    let value;
    for (const r of rules) if (r.sels.includes(sel)) { const m = r.body.match(new RegExp(`(?:^|;)\\s*${prop}:\\s*([^;]+)`)); if (m) value = m[1].trim(); }
    return value;
  };
  // 수정 Task 3(2026-12-16): 점 크기는 항목(li)의 --graph-dot-size(기본 8px, 중요도로 JS가 넣음)이고 점 중심 오프셋도 그 절반이다.
  assert.equal(decl(".graph-canvas .node .dot", "width"), "var(--graph-dot-size, 8px)");
  assert.equal(decl(".graph-canvas .node .dot", "height"), "var(--graph-dot-size, 8px)");
  assert.equal(decl(".graph-canvas .graph-area li", "transform"), "translate(-50%, calc(var(--graph-dot-size, 8px) / -2))");
  // 공통 규칙(가이드가 쓰는)은 바뀌지 않는다
  assert.equal(decl(".node .dot", "width"), "16px");
  assert.equal(decl(".graph-area li", "transform"), "translate(-50%, -8px)");
  // 호버 확대·온도 색은 홈에도 그대로 적용된다(공통 규칙 유지)
  assert.ok(rules.some((r) => r.sels.includes(".node:hover .dot") && /scale\(1\.25\)/.test(r.body)));
  assert.ok(rules.some((r) => r.sels.includes(".graph-canvas .node.has-temp .dot") && /--guide-temp/.test(r.body)));
});

// 수정 Task 3(2026-12-16): 홈 점 크기 = 표시된 노트 사이 유효 연결 수(학습 점수와 무관). 0개는 기존 8px, 완만하게 커지고 12px에서 멈춘다.
test("홈 점 크기는 연결 수를 따르고 학습 점수와 무관하며, 선 끝은 그대로 점 중심(배치 좌표)이다", async () => {
  const posts = [post(1), post(2), post(3), post(4)];
  const many = Array.from({ length: 20 }, (_, i) => post(10 + i));
  const all4 = [...posts, ...many];
  const links = [[0, 1], [0, 2], [0, 3], [1, 2]].map(([a, b]) => ({ source: posts[a].id, target: posts[b].id, score: 0.85 }))
    .concat(many.map((p) => ({ source: many[0].id, target: p.id, score: 0.85 })).slice(1));
  const scores = ok({ notes: all4.map((p, i) => ({ id: p.id, score: i % 2 ? 0 : 100 })) });
  const { root } = await renderHome(all4, linksOk(links), scores);
  const size = (p) => parseFloat(itemOf(root, p.id).style.vars["--graph-dot-size"]);
  assert.equal(size(posts[3]), size(many[1]), "연결 1개끼리는 점수가 달라도 같은 크기");
  assert.ok(size(posts[0]) > size(posts[1]) && size(posts[1]) > size(posts[3]) && size(posts[3]) > 8, [0, 1, 3].map((i) => size(posts[i])).join(","));
  assert.equal(size(many[0]), 12, "연결 19개도 12px에서 멈춘다");
  for (const line of lines(root)) {
    const [x1, y1, x2, y2] = ends(line);
    const at = all(root, (n) => n.tag === "li").map(place).map(String);
    assert.ok(at.includes(String([x1, y1])) && at.includes(String([x2, y2])));
  }
  const alone = await renderHome([post(1), post(2)]);
  assert.deepEqual(all(alone.root, (n) => n.tag === "li").map((li) => li.style.vars["--graph-dot-size"]), ["8px", "8px"]);
});

// 그래프 배치 개편(2026-12-16): 홈도 피봇(중심 노트) 둘레 방향이 반원에 쏠리지 않는다. 빈 호 ≤ 90° + 180°/m (+겹침 풀기 여유 5°).
test("홈은 연결이 사슬로 이어져도 중심 노트 둘레 360°에 퍼지고(가장 큰 빈 호가 반원보다 작다) 목록 순서·선 끝은 그대로다", async () => {
  for (const n of [4, 6, 8]) {
    const posts = Array.from({ length: n }, (_, i) => post(i + 1));
    const links = posts.slice(1).map((p, i) => ({ source: posts[i].id, target: p.id, score: 0.85 }));
    const { root } = await renderHome(posts, linksOk(links));
    const at = all(root, (x) => x.tag === "li").map(place);
    const c = at.findIndex(([x, y]) => x === CENTER[0] && y === CENTER[1]);
    assert.ok(c >= 0, "중심 노트가 피봇");
    const angles = at.filter((_, i) => i !== c).map(([x, y]) => Math.atan2(y - CENTER[1], x - CENTER[0])).sort((a, b) => a - b);
    const arc = Math.max(...angles.map((v, i) => (i + 1 < angles.length ? angles[i + 1] : angles[0] + 2 * Math.PI) - v));
    const bound = Math.PI / 2 + Math.PI / angles.length + 5 * Math.PI / 180;
    assert.ok(arc <= bound, `n=${n} 빈 호 ${(arc * 180 / Math.PI).toFixed(0)}°`);
    assert.deepEqual(byClass(root, "node").map((x) => x.href), posts.map((p) => `#/posts/${p.id}`));
    for (const line of lines(root)) assert.ok(at.map(String).includes(String(ends(line).slice(0, 2))));
  }
});
