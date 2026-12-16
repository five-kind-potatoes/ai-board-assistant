// 세 그래프(홈·가이드·개념 상세)가 SVG 생성 도구를 graph.js 한 곳에서 쓴다(중복 구현 금지). 동작은 각 화면 테스트가 확인한다.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const src = (name) => fs.readFileSync(path.join(__dirname, "..", "board", "static", "js", name), "utf8");

test("SVG 요소 생성은 graph.js의 svgEl 하나로만 한다", () => {
  assert.match(src("graph.js"), /export function svgEl\(/);
  for (const name of ["guide.js", "concept.js"]) {
    const code = src(name);
    assert.doesNotMatch(code, /function svgEl\(|createElementNS\(|SVG_NS =/, name);
    assert.match(code, /import \{[^}]*\bsvgEl\b[^}]*\} from "\.\/graph\.js"/, name);
  }
});
