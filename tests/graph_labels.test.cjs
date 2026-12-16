// 그래프 레이블 배경(2026-12-15 사용자 확정): 홈·학습 가이드·개념 상세의 노드 레이블은 간선 위 레이어에 그리고,
// 위치를 간선 회피용으로 옮기지 않는 대신 글자 뒤 흐릿한 검은 배경(반투명 검정 + 4px 흐림 + 가장자리 번짐)으로 분리한다.
// 세로 여백은 0이라 레이블 배치 높이(겹침 계산)는 그대로다.
// 실행: node --experimental-vm-modules --test tests/graph_labels.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");

const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
// 기본(미디어 밖) 규칙에서 그 셀렉터가 받는 선언을 순서대로 합친다.
function declared(selector) {
  let base = "";
  for (let i = 0; i < css.length;) {
    const at = css.indexOf("@media", i);
    if (at < 0) { base += css.slice(i); break; }
    base += css.slice(i, at);
    let depth = 1, j = css.indexOf("{", at) + 1;
    for (; depth; j++) depth += css[j] === "{" ? 1 : css[j] === "}" ? -1 : 0;
    i = j;
  }
  const out = {};
  for (const [, sel, body] of base.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (!sel.split(",").map((x) => x.trim()).includes(selector)) continue;
    for (const decl of body.split(";")) {
      const k = decl.indexOf(":");
      if (k > 0) out[decl.slice(0, k).trim()] = decl.slice(k + 1).trim();
    }
  }
  return out;
}

for (const [where, selector] of [["홈", ".graph-canvas .node .label"], ["학습 가이드 제목", ".guide-focus-map .node .label"],
  ["학습 가이드 점수", ".guide-focus-map .guide-node-score"], ["개념 상세", ".concept-graph-label"]]) {
  test(`${where} 레이블은 글자 폭만 흐릿한 검은 배경을 두고 세로 여백은 0이다`, () => {
    const d = declared(selector);
    assert.equal(d.background, "var(--surface-translucent-overlay)", selector);
    assert.match(d["backdrop-filter"] ?? "", /blur\(4px\)/, selector);
    assert.match(d["box-shadow"] ?? "", /var\(--surface-translucent-overlay\)/, selector); // 가장자리를 번지게
    assert.match(d.padding ?? "", /^0 \d+px$/, selector);
    assert.equal(d.width, "fit-content", selector);
  });

  // 2026-12-16 요청: 바탕 모양은 직사각형보다 타원에 가깝고 경계가 부드럽게(넓게 번지는 같은 색 그림자).
  test(`${where} 레이블 바탕은 타원형이고 가장자리가 넓게 번진다`, () => {
    const d = declared(selector);
    assert.equal(d["border-radius"], "50%", selector);
    const [, blur, spread] = (d["box-shadow"] ?? "").match(/^0 0 (\d+)px (\d+)px var\(--surface-translucent-overlay\)$/) ?? [];
    assert.ok(Number(blur) >= 10 && Number(spread) >= 4, d["box-shadow"]);
  });

  // 2026-12-16 요청 6: 줄 수 제한용 overflow:hidden이 border-radius 50%(타원)로 글자 모서리를 잘랐다.
  // 가로는 잘라내지 않고(줄바꿈으로 폭 안에 든다) 세로만 clip해 줄 수 제한은 유지한다. 둥근 바탕·그림자는 그대로.
  test(`${where} 레이블 글자는 타원 바탕 모양으로 잘리지 않는다(가로 visible, 세로 clip)`, () => {
    const d = declared(selector);
    assert.equal(d["overflow-x"], "visible", selector);
    assert.equal(d["overflow-y"], "clip", selector);
    assert.notEqual(d.overflow, "hidden", selector);
  });
}

// 제목 기본 표시(2026-12-15 검토 후속): 개념 상세는 학습 가이드처럼 가운데(현재 노트) 제목만 늘, 이웃은 호버·키보드 포커스 때.
// 숨김은 visibility라 노드 상자·클릭·터치 영역과 점 위치(선 끝)가 그대로다. 홈은 사용자 요청으로 모든 제목을 늘 보인다(아래).
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({ sels: sel.split(",").map((x) => x.trim()), body }));
for (const [where, hidden, shown] of [
  ["개념 상세 이웃", ".concept-graph-list .concept-graph-label",
    [".concept-graph-list .concept-graph-node:hover .concept-graph-label", ".concept-graph-list .concept-graph-node:focus-visible .concept-graph-label"]],
]) {
  test(`${where} 제목은 대표 노드만 늘 보이고 나머지는 호버·키보드 포커스 때 보인다(상자 크기 유지)`, () => {
    assert.ok(rules.some((r) => r.sels.includes(hidden) && /visibility:\s*hidden/.test(r.body)), hidden);
    assert.ok(rules.some((r) => shown.every((s) => r.sels.includes(s)) && /visibility:\s*visible/.test(r.body)), shown.join(", "));
    assert.ok(!rules.some((r) => r.sels.some((s) => /\.concept-graph-center|li:first-child/.test(s)) && /visibility:\s*hidden|display:\s*none/.test(r.body)));
  });
}

// 2026-12-16 사용자 요청: 홈 제목 '늘 보임'(2026-12-15)을 대체해 기본 숨김, 그 노드 마우스 호버·키보드 포커스 때만 보인다.
// 숨김은 visibility라 노드 상자·클릭 영역과 배치가 그대로이고, 읽기 이름은 링크의 aria-label이 맡는다(home_graph.test.cjs).
test("홈 그래프 제목은 기본 숨김이고 그 노드 호버·키보드 포커스 때만 보인다(다른 그래프 규칙은 그대로)", () => {
  assert.equal(declared(".graph-canvas .node .label").visibility, "hidden");
  assert.ok(rules.some((r) => [".graph-canvas .node:hover .label", ".graph-canvas .node:focus-visible .label"].every((s) => r.sels.includes(s))
    && /visibility:\s*visible/.test(r.body)));
  // 숨김 규칙은 홈(.graph-canvas)에만: 가이드·개념 상세의 레이블 선택자는 숨김 규칙에 섞이지 않는다.
  const homeHide = rules.filter((r) => r.sels.includes(".graph-canvas .node .label") && /visibility:\s*hidden/.test(r.body));
  assert.ok(homeHide.length && homeHide.every((r) => r.sels.every((s) => s.startsWith(".graph-canvas"))));
  assert.notEqual(declared(".guide-focus-map .node .label").visibility, "hidden");
});
