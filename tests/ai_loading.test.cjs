// AI 응답 대기: 호출한 버튼은 회전 표시(aria-busy)와 비활성(aria-disabled)을 보이고, 성공·실패 뒤 원래대로 돌아온다.
// 실행: node --experimental-vm-modules --test tests/ai_loading.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const ev = { preventDefault() {} };
const button = (root, label) => all(root, (n) => n.tag === "button" && n.textContent.includes(label))[0];
const loading = (b) => b.getAttribute("aria-busy") === "true" && b.getAttribute("aria-disabled") === "true";
const idle = (b) => b.getAttribute("aria-busy") === null && b.getAttribute("aria-disabled") === null;
const fail = ok({ error: "AI 실패" }, 503);

test("수정 화면 AI 제안 받기: 대기 중 로딩·비활성, 성공과 실패 뒤 복구", async () => {
  const env = await setup(`#/posts/${A}/edit`);
  env.pending[0].resolve(ok({ id: A, title: "t", body: "본문", tags: [] }));
  await tick();
  const ai = button(env.root, "AI 제안 받기");
  let done = ai.listeners.click();
  assert.ok(loading(ai));
  env.pending[1].resolve(fail); await done;
  assert.ok(idle(ai) && !ai.disabled);
  done = ai.listeners.click();
  assert.ok(loading(ai));
  env.pending[2].resolve(ok({ title: "t", tags: [], issues: [] })); await done;
  assert.ok(idle(ai) && !ai.disabled);
});

test("새 글 AI 점검하기: 대기 중 로딩·비활성(포커스 유지 위해 disabled 아님), 실패 뒤 복구", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  const submit = all(env.root, (n) => n.tag === "button" && n.type === "submit")[0];
  const form = all(env.root, (n) => n.tag === "form")[0];
  const done = form.listeners.submit(ev);
  assert.ok(loading(submit));
  assert.notEqual(submit.disabled, true);
  env.pending[0].resolve(fail); await done; await tick();
  assert.ok(idle(submit));
});

async function detail() {
  const env = await setup(`#/posts/${A}`);
  env.pending[0].resolve(ok({ id: A, title: "TCP", author: "u", tags: [], created_at: "2026-12-11T00:00:00.000Z",
    updated_at: null, body: "본문", body_html: "<p>본문</p>", comments: [] }));
  await tick(); await tick();
  env.pending.splice(0);
  return env;
}

test("상세 AI 질문과 note 초안 만들기: 대기 중 로딩, 끝나면 로딩 해제(실패한 초안 버튼은 다시 누를 수 있다)", async () => {
  const env = await detail();
  const form = all(env.root, (n) => n.tag === "form" && n.className.includes("assistant-form"))[0];
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  byName(form, "question").value = "SYN?";
  const done = form.listeners.submit(ev);
  await tick();
  assert.ok(loading(submit));
  env.pending[0].resolve(ok({ answer: "a", answer_html: "<p>a</p>" })); await done; await tick();
  assert.ok(idle(submit));
  const prepare = button(env.root, "AI 설명을 note로 저장");
  const drafting = prepare.listeners.click();
  assert.ok(loading(prepare));
  env.pending[1].resolve(fail); await drafting;
  assert.ok(idle(prepare) && !prepare.disabled);
});

test("노트 질문(#/ask): 대기 중 로딩, 끝나면 복구", async () => {
  const env = await setup("#/ask");
  const form = all(env.root, (n) => n.tag === "form" && n.className.includes("guide-ask"))[0];
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  byName(form, "question").value = "TCP?";
  const done = form.listeners.submit(ev);
  await tick();
  assert.ok(loading(submit));
  env.pending[0].resolve(fail); await done;
  assert.ok(idle(submit));
});

test("개념 상세 새 퀴즈 받기와 답 제출: 대기 중 로딩·비활성, 끝나면 복구", async () => {
  const env = await setup(`#/assistant/concepts/${A}`);
  env.pending[0].resolve(ok({ concept: { id: A, title: "TCP", tags: [], status: "unchecked",
    updated_after_check: false, quiz_available: true, score: 50 }, checks: [], questions: [], related: [], neighbors: [],
  sections: [{ index: 0, title: "연결", level: "incomplete", answered: 0, heading: null, score: 50 }], score: { value: 50, checked: 0, total: 1 },
  links_available: true }));
  await tick(); await tick();
  byClass(env.root, "concept-section-block")[0].listeners.click();
  const open = button(env.root, "이 구간 새 퀴즈");
  const asking = open.listeners.click();
  assert.ok(loading(open));
  env.pending[1].resolve(ok({ post: { id: A, title: "TCP" }, questions: [{ question: "Q?", quiz_token: "t",
    section: { index: 0, total: 1, title: "연결" } }] }));
  await asking; await tick();
  assert.ok(idle(open));
  const answerForm = all(env.root, (n) => n.tag === "form" && n.className.includes("guide-answer"))[0];
  const submit = all(answerForm, (n) => n.tag === "button" && n.type === "submit")[0];
  byName(answerForm, "answer").value = "답";
  const judging = answerForm.listeners.submit(ev);
  assert.ok(loading(submit));
  env.pending[2].resolve(fail); await judging;
  assert.ok(idle(submit));
});

test("로딩 표시는 CSS 토큰 색의 회전 표시이며 움직임 줄이기 설정에서는 회전하지 않는다", () => {
  const css = fs.readFileSync(path.join(__dirname, "..", "board", "static", "style.css"), "utf8");
  const rule = css.match(/button\[aria-busy="true"\]::after\s*\{([^}]*)\}/);
  assert.ok(rule, "aria-busy 버튼 회전 표시 규칙");
  assert.match(rule[1], /animation:\s*ai-spin/);
  assert.match(rule[1], /currentColor|var\(--/);
  assert.match(css, /@keyframes ai-spin/);
  assert.match(css, /prefers-reduced-motion: reduce\)\s*\{[^@]*button\[aria-busy="true"\]::after\s*\{[^}]*animation:\s*none/);
});
