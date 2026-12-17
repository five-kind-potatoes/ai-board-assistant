// 그래프 노드의 마우스 반응 영역(2026-12-17 사용자 요청): 호버·클릭은 보이는 점 원 안에서만 일어나고
// 레이블·노드 상자 여백·보이지 않는 확장 영역은 반응하지 않는다. 링크/버튼 자체는 포커스·Enter를 그대로 받는다.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");

const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const plain = css.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
const rules = (src) => [...src.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, sel, body]) => ({ sels: sel.split(",").map((x) => x.trim()), body }));
// 미디어 규칙 밖에서 그 선택자에 마지막으로 적용된 값
const decl = (sel, prop) => {
  let value;
  for (const r of rules(plain)) if (r.sels.includes(sel)) { const m = r.body.match(new RegExp(`(?:^|;)\\s*${prop}:\\s*([^;]+)`)); if (m) value = m[1].trim(); }
  return value;
};
// 미디어 규칙 안을 포함해 이 선택자 묶음에 반응 영역을 다시 켜는 규칙이 없어야 한다
const reenables = (prefix) => rules(css.replace(/@media[^{]*\{/g, "")).some((r) =>
  r.sels.some((s) => s.startsWith(prefix) && !/\.dot$|\.guide-temp-mark$/.test(s)) && /pointer-events:\s*auto/.test(r.body));

test("홈 그래프: 노드 링크 상자·레이블은 마우스에 반응하지 않고 보이는 점만 반응한다", () => {
  assert.equal(decl(".graph-canvas .node", "pointer-events"), "none");
  assert.equal(decl(".graph-canvas .node .dot", "pointer-events"), "auto");
  assert.equal(decl(".node .dot", "border-radius"), "50%"); // 둥근 모서리 밖은 반응하지 않는다(원 모양 반응 영역)
  assert.ok(!reenables(".graph-canvas .node"), "레이블 등에서 반응 영역을 다시 켜지 않는다");
});

test("학습 가이드(태그·노트) 그래프: 점 밖 확장 영역 없이 보이는 점만 반응한다", () => {
  assert.equal(decl(".guide-focus-map .node", "pointer-events"), "none");
  assert.equal(decl(".guide-focus-map .node .dot", "pointer-events"), "auto");
  assert.ok(!rules(plain).some((r) => r.sels.some((s) => /^\.guide-focus-map \.node::(before|after)$/.test(s))), "보이지 않는 넓은 누름 영역 없음");
  assert.equal(decl(".guide-node-caption", "pointer-events"), "none");
  assert.ok(!reenables(".guide-focus-map .node"), "캡션 등에서 반응 영역을 다시 켜지 않는다");
});

test("개념 상세 관련 Notebook 그래프: 점+레이블 링크 상자 대신 보이는 점만 반응한다", () => {
  assert.equal(decl(".concept-graph-list .concept-graph-node", "pointer-events"), "none");
  assert.equal(decl(".concept-graph-list .concept-graph-node .guide-temp-mark", "pointer-events"), "auto");
  assert.equal(decl(".guide-temp-mark", "border-radius"), "50%");
  assert.ok(!reenables(".concept-graph-list .concept-graph-node"), "레이블에서 반응 영역을 다시 켜지 않는다");
});
