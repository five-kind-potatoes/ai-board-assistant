// 학습 가이드 온도 표현(2026-12-15 사용자 요청): '현재 확인 상태'는 노트 학습 점수(score) 산술 평균을 온도로,
// 추천 노드는 각 노트 점수의 행성 온도로 보인다. 낮을수록 붉음, 50은 중간색, 높을수록 푸름. 숫자·읽기 이름을 함께 둔다.
// 실제 물리 온도가 아니라 학습 점수다. 노트 0개면 평균을 만들지 않는다.
// 실행: node --experimental-vm-modules --test tests/temperature.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const id = (c) => c.repeat(24);
const row = (c, title, status, score) => ({ id: id(c), title, status, score, last_checked_at: null, updated_after_check: false, quiz_available: true });

async function guide(notes, interests = [{ name: "네트워크", keywords: [] }]) {
  const env = await setup("#/assistant");
  env.pending[0].resolve(ok({ goal: "interview", notes }));
  env.pending[1].resolve(ok({ links: [], min_score: 0.8 }));
  env.pending[2].resolve(ok({ goal: "interview", interests }));
  await tick(); await tick();
  return env;
}

const mix = (toMid, toHigh) =>
  `color-mix(in srgb, color-mix(in srgb, var(--color-score-low), var(--color-score-mid) ${toMid}%), var(--color-score-high) ${toHigh}%)`;

test("점수 → 온도 색: 0 붉음, 50 중간색, 100 푸름으로 이어지고 범위 밖은 끝 색에 묶인다", async () => {
  const env = await guide([]);
  const { scoreColor } = env.module("guide.js");
  assert.equal(scoreColor(0), mix(0, 0));
  assert.equal(scoreColor(25), mix(50, 0));
  assert.equal(scoreColor(50), mix(100, 0));
  assert.equal(scoreColor(75), mix(100, 50));
  assert.equal(scoreColor(100), mix(100, 100));
  assert.equal(scoreColor(-5), mix(0, 0));
  assert.equal(scoreColor(130), mix(100, 100));
  const css = fs.readFileSync("board/static/style.css", "utf8");
  const root = css.match(/:root\s*\{([\s\S]*?)\}/)[1];
  for (const name of ["--color-score-low", "--color-score-mid", "--color-score-high"]) assert.match(root, new RegExp(`${name}:`));
});

test("현재 확인 상태: 노트 점수 정밀 평균을 정수 반올림한 온도 링과 0·50·100 눈금 범례, 학습 점수라는 설명", async () => {
  const env = await guide([row("a", "A", "review", 0), row("b", "B", "unchecked", 50), row("c", "C", "checked", 100), row("d", "D", "checked", 52)]);
  const [overview] = byClass(env.root, "guide-status-overview");
  const [ring] = byClass(overview, "guide-share-ring");
  const { scoreColor } = env.module("guide.js");
  assert.equal(all(ring, (n) => n.tag === "strong")[0].textContent, "51점"); // (0+50+100+52)/4 = 50.5 → 51
  assert.equal(ring.style.vars["--guide-share"], "50.5%");
  assert.equal(ring.style.vars["--guide-temp"], scoreColor(50.5));
  assert.match(ring.getAttribute("aria-label"), /노트 4개.*학습 점수 평균 51점/);
  assert.equal(byClass(overview, "guide-status-key").length, 0); // 상태 3분류 범례 대신
  assert.doesNotMatch(overview.textContent, /다시 볼 것|미확인|최근 퀴즈 이해함/);
  const [scale] = byClass(overview, "guide-temp-scale");
  assert.deepEqual(byClass(scale, "guide-temp-tick").map((t) => t.textContent), ["0", "50", "100"]);
  assert.match(scale.textContent, /낮음[\s\S]*붉음[\s\S]*높음[\s\S]*푸름/);
  assert.equal(byClass(scale, "guide-temp-marker")[0].style.vars["--guide-share"], "50.5%");
  assert.match(overview.textContent, /학습 점수[\s\S]*실제 온도가 아닙니다/);
  for (const [scores, text] of [[[0], "0점"], [[100], "100점"], [[50], "50점"], [[52.5], "53점"]]) {
    const one = await guide(scores.map((s, i) => row(String(i), `N${i}`, "review", s)));
    const [r] = byClass(one.root, "guide-share-ring");
    assert.equal(all(r, (n) => n.tag === "strong")[0].textContent, text);
  }
});

test("노트 0개면 평균 온도를 0이나 50으로 만들지 않고 빈 상태를 보인다", async () => {
  const env = await guide([]);
  const [overview] = byClass(env.root, "guide-status-overview");
  const [ring] = byClass(overview, "guide-share-ring");
  assert.equal(all(ring, (n) => n.tag === "strong")[0].textContent, "—");
  assert.equal(ring.style.vars["--guide-temp"], undefined);
  assert.match(ring.getAttribute("aria-label"), /노트 0개.*평균 없음/);
  assert.doesNotMatch(overview.textContent, /\d+점/);
  assert.equal(byClass(overview, "guide-temp-marker").length, 0);
});

test("추천 행성 노드는 각 노트 점수의 온도 색과 점수 숫자(호버·포커스 때 표시), 읽기 이름에 점수를 가진다", async () => {
  const env = await guide([row("a", "A", "review", 10), row("b", "B", "unchecked", 50), row("c", "C", "checked", 90)]);
  const { scoreColor } = env.module("guide.js");
  const nodes = byClass(env.root, "guide-map-node");
  assert.deepEqual(nodes.map((n) => n.style.vars["--guide-temp"]), [scoreColor(10), scoreColor(50), scoreColor(90)]);
  assert.deepEqual(nodes.map((n) => byClass(n, "guide-node-score")[0].textContent), ["10점", "50점", "90점"]);
  assert.match(nodes[2].getAttribute("aria-label"), /C, .*학습 점수 90점/);
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /\.guide-focus-map \.guide-map-node \.dot\s*[,{][^}]*var\(--guide-temp\)/);
  assert.doesNotMatch(css, /\.guide-map-node\.status-(review|checked|unchecked) \.dot/); // 상태별 점 모양·색 없음
});

test("같은 가이드의 다음 학습·나머지 목록·관심사 카드 점도 점수 온도이고, 관심사 머리는 평균 온도, 각주는 학습 점수 온도를 설명한다", async () => {
  const notes = [row("a", "A", "review", 20), ...["b", "c", "d", "e", "f"].map((c, i) => row(c, c, "unchecked", 50 + i))];
  const env = await guide(notes);
  const { scoreColor } = env.module("guide.js");
  const [next] = byClass(env.root, "guide-next");
  assert.equal(byClass(next, "guide-temp-mark")[0].style.vars["--guide-temp"], scoreColor(20));
  assert.equal(byClass(next, "guide-status-mark").length, 0);
  const [rest] = byClass(env.root, "guide-note-list");
  assert.equal(byClass(rest, "guide-temp-mark")[0].style.vars["--guide-temp"], scoreColor(54));
  const direction = env.pending.at(-1);
  const matched = notes.slice(0, 2).map((n) => ({ ...n, match: [{ term: "네트워크", by: "tag" }] }));
  direction.resolve(ok({ goal: "interview", unmatched_count: 4, new_topics: [], interests: [{ name: "네트워크", terms: ["네트워크"],
    uncovered_terms: [], status_counts: { review: 1, unchecked: 1, checked: 0 }, notes: matched, review: matched }] }));
  await tick();
  const [card] = byClass(env.root, "interest-card");
  assert.deepEqual(byClass(card, "interest-note-list")[0].children.map((li) => byClass(li, "guide-temp-mark")[0].style.vars["--guide-temp"]),
    [scoreColor(20), scoreColor(50)]);
  const [head] = byClass(card, "interest-card-status");
  assert.equal(head.textContent, "평균 35점"); // (20+50)/2
  assert.match(head.getAttribute("aria-label"), /노트 2개 학습 점수 평균 35점/);
  assert.equal(byClass(card, "guide-status-mark").length, 0);
  assert.match(byClass(env.root, "guide-direction-note")[0].textContent, /점 색은 학습 점수 온도/);
});

test("행성 제목 기본 표시는 상태가 아니라 추천 순서로만 정한다: 1순위(점수 가장 낮은 첫 노드)만 늘, 나머지는 호버·포커스", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^}]*)\}/g)].filter(([, sel]) => /guide-map-node/.test(sel) && /\.label/.test(sel));
  assert.ok(rules.length, "행성 제목 규칙");
  assert.ok(rules.every(([, sel]) => !/status-/.test(sel)), rules.map(([, sel]) => sel.trim()).join(" | ")); // 상태 클래스에 기대지 않는다
  const hide = rules.find(([, , body]) => /display:\s*none/.test(body));
  assert.match(hide[1], /li:not\(:first-child\)\s+\.guide-map-node\s+\.label/);
  const show = rules.find(([, sel, body]) => /:hover/.test(sel) && /:focus-visible/.test(sel) && !/display:\s*none/.test(body));
  assert.match(show[1], /li:not\(:first-child\)\s+\.guide-map-node:hover\s+\.label/);
  assert.match(show[1], /li:not\(:first-child\)\s+\.guide-map-node:focus-visible\s+\.label/);
});

// 2026-12-15 사용자 확정(그래프 노드·레이블 통일): 그래프의 점수 숫자는 학습 가이드에서만, 호버·키보드 포커스 때만 보인다.
// 노트 제목이 점수보다 글꼴이 크다(데스크톱·모바일 모두).
const cssRules = (css) => [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(([, sel, body]) => ({ sels: sel.split(",").map((x) => x.trim()), body }));
// @media 블록을 중괄호 짝으로 나눈다: 바깥(기본) 규칙과 지정한 미디어 블록 안 규칙.
function mediaSplit(css, query) {
  let base = "", inside = "";
  for (let i = 0; i < css.length;) {
    const at = css.indexOf("@media", i);
    if (at < 0) { base += css.slice(i); break; }
    base += css.slice(i, at);
    const open = css.indexOf("{", at);
    let depth = 1, j = open + 1;
    for (; depth; j++) depth += css[j] === "{" ? 1 : css[j] === "}" ? -1 : 0;
    if (css.slice(at, open).trim() === `@media ${query}`) inside += css.slice(open + 1, j - 1);
    i = j;
  }
  return { base, inside };
}
const pxOf = (css) => (body) => {
  const value = body.match(/font(?:-size)?:\s*(?:\d{3}\s+)?([^\s;/]+)/)?.[1] ?? "";
  const ref = value.match(/^var\((--[\w-]+)\)$/)?.[1];
  return Number((ref ? css.match(new RegExp(`${ref}:\\s*([\\d.]+)px`))[1] : value).replace("px", ""));
};
test("추천 노드 점수 숫자는 평소 숨고 그 노드 호버·키보드 포커스 때만 보이며, 제목보다 작은 글꼴이다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8");
  const rules = cssRules(css);
  const hide = rules.find((r) => r.sels.includes(".guide-focus-map .guide-node-score") && /display:\s*none/.test(r.body));
  assert.ok(hide, "점수 기본 숨김");
  const show = rules.find((r) => r.sels.some((x) => /\.guide-map-node:hover\s+\.guide-node-score$/.test(x))
    && r.sels.some((x) => /\.guide-map-node:focus-visible\s+\.guide-node-score$/.test(x)) && /display:\s*block/.test(r.body));
  assert.ok(show, "호버·포커스 때 표시");
  const px = pxOf(css);
  const size = (list, sel) => px(list.filter((r) => r.sels.includes(sel) && /font/.test(r.body)).at(-1)?.body ?? "");
  const { base, inside } = mediaSplit(css, "(max-width: 720px)");
  const desktop = cssRules(base);
  assert.ok(size(desktop, ".guide-focus-map .guide-node-score") < size(desktop, ".guide-focus-map .node .label"), "데스크톱 제목 > 점수");
  const mobile = [...desktop, ...cssRules(inside)]; // 모바일은 기본 규칙 위에 덮는다
  assert.ok(size(mobile, ".guide-focus-map .guide-node-score") < size(mobile, ".guide-focus-map .node .label"), "모바일 제목 > 점수");
});
