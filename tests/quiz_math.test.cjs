// AI 퀴즈 질문의 수식: 서버가 만든 question_html(escape된 Markdown + .math 요소)을 기존 로컬 KaTeX(renderMath)로 조판한다.
// question_html이 없는 이전 응답은 글자 그대로 보인다.
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const MATH_HTML = '<span class="math inline">x^2</span>';
const button = (root, label) => all(root, (n) => n.tag === "button" && n.textContent.includes(label))[0];

async function concept(questions = []) {
  const calls = [];
  const env = await setup(`#/assistant/concepts/${A}`, { katex: { render: (...args) => calls.push(args) } });
  env.pending[0].resolve(ok({ goal: "interview", concept: { id: A, title: "TCP", tags: [], status: "unchecked",
    updated_after_check: false, quiz_available: true, score: 50 }, checks: questions, questions, related: [], neighbors: [],
  sections: [{ index: 0, title: "연결", verdict: null, heading: null, score: 50 }], score: { value: 50, checked: 0, total: 1 },
  links_available: true }));
  await tick(); await tick();
  byClass(env.root, "concept-section-block")[0].listeners.click();
  return { env, calls };
}

test("새 퀴즈 질문은 question_html을 Markdown 블록으로 넣고 수식을 KaTeX로 조판한다", async () => {
  const { env, calls } = await concept();
  const asking = button(env.root, "이 구간 새 퀴즈").listeners.click();
  env.pending[1].resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question: "$x^2$?", question_html: MATH_HTML,
    quiz_token: "t", section: { index: 0, total: 1, title: "연결" } }] }));
  await asking; await tick(); await tick();
  const [q] = byClass(env.root, "guide-question");
  assert.ok(byClass(q, "markdown").length || q.className.includes("markdown"));
  assert.deepEqual(calls.map((c) => c[0]), ["x^2"]);
  assert.equal(calls[0][2].trust, false);
});

test("기록 카드 질문도 수식을 조판하고, question_html이 없으면 원문 글자 그대로 보인다", async () => {
  const card = (id, extra) => ({ id, question: "$x^2$?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    created_at: "2026-12-10T00:00:00.000Z", same_version: true, section: { index: 0, total: 1, title: "연결" }, ...extra });
  const { env, calls } = await concept([card("k1", { question_html: MATH_HTML }), card("k2", { question: "옛 질문 $y$" })]);
  await tick();
  assert.deepEqual(calls.map((c) => c[0]), ["x^2"]);
  const texts = byClass(env.root, "guide-question").map((n) => n.textContent);
  assert.ok(texts.includes("옛 질문 $y$"));
});
