// #/ask(노트 질문) 탭 제거(2026-12-16 요청 5). 이전 tests/ask.test.cjs를 대체한다.
// 근거 답변 API(/api/study/ask, /api/rag/ask)는 남기고(파이썬 테스트가 맡음) 화면 탭·경로만 없앤다. 학습 가이드 통합은 계획(docs/PLAN.md).
// 실행: node --experimental-vm-modules --test tests/ask_removed.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { setup } = require("./helpers/fake-dom.cjs");

test("헤더 메뉴에 #/ask 링크가 없고 나머지 메뉴(홈·목록·작성·학습 가이드)는 남는다", () => {
  const html = fs.readFileSync("board/static/index.html", "utf8");
  assert.doesNotMatch(html, /href="#\/ask"/);
  for (const href of ["#/", "#/list", "#/new", "#/assistant"]) assert.match(html, new RegExp(`href="${href}"`));
});

test("#/ask 주소는 별도 화면 없이 홈 그래프로 처리된다", async () => {
  const env = await setup("#/ask");
  assert.equal(env.root.dataset.view, "graph");
  assert.ok(!fs.existsSync("board/static/js/ask.js"));
});
