// 노트에 질문하기(#/ask): 과제 AI 도우미 필수 요건(질문 입력·답변·참고 게시글). 학습 가이드 하단 접힌 영역에서 옮겨 왔다.
// 실행: node --experimental-vm-modules --test tests/ask.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const submitEvent = { preventDefault() {} };
const links = (root) => all(root, (n) => n.tag === "a");

async function ask(env, question) {
  const form = all(env.root, (n) => n.tag === "form" && n.className.includes("guide-ask"))[0];
  byName(form, "question").value = question;
  const done = form.listeners.submit(submitEvent);
  await tick();
  return { form, done };
}

const grounded = { answer: "TCP는 다시 볼 것", answer_html: "<p>TCP는 다시 볼 것</p>\n", grounded: true,
  sources: [{ id: A, title: "TCP", status: "review" }], goal_suggestion: "흐름 제어", goal_suggestion_html: "<p>흐름 제어</p>\n" };

test("#/ask는 자체 화면으로 질문 입력을 바로 보이고 요청 없이 열린다", async () => {
  const env = await setup("#/ask");
  assert.equal(env.root.dataset.view, "ask");
  assert.equal(env.pending.length, 0);
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "노트에 질문하기");
  const [form] = all(env.root, (n) => n.tag === "form");
  assert.ok(byName(form, "question"));
  assert.equal(all(env.root, (n) => n.tag === "details").length, 0); // 접힌 영역이 아니다
});

test("헤더 메뉴에 '노트 질문' 아이콘 링크가 #/ask로 있다", () => {
  const html = fs.readFileSync(path.join(__dirname, "../board/static/index.html"), "utf8");
  const nav = html.slice(html.indexOf("<nav"), html.indexOf("</nav>"));
  assert.match(nav, /<a href="#\/ask" aria-label="노트 질문"><svg viewBox="0 0 24 24" aria-hidden="true">/);
});

test("노트 질문은 근거 답변·참고 글(상태)·AI 제안 기준을 나눠 보인다", async () => {
  const env = await setup("#/ask");
  const { form, done } = await ask(env, "어디까지 공부했지?");
  assert.equal(env.pending.at(-1).url, "/api/study/ask");
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { question: "어디까지 공부했지?" });
  const count = env.pending.length;
  await form.listeners.submit(submitEvent); // 기다리는 동안 다시 제출해도 요청은 하나
  assert.equal(env.pending.length, count);
  env.pending.at(-1).resolve(ok(grounded));
  await done;
  const [answer] = byClass(env.root, "assistant-answer");
  assert.match(answer.textContent, /노트 근거 답변/);
  const [sources] = byClass(env.root, "assistant-sources");
  assert.equal(links(sources)[0].href, `#/posts/${A}`);
  assert.match(sources.textContent, /TCP[\s\S]*다시 볼 것/);
  const [suggestion] = byClass(env.root, "guide-suggestion");
  assert.match(suggestion.textContent, /AI 제안 기준 · 노트 내용 아님/);
  assert.equal(links(suggestion).length, 0);
  assert.equal(byClass(env.root, "assistant-general").length, 0);
});

test("노트 질문의 근거 부족·오류를 구분하고, 오류 뒤에는 앞선 답변이 남지 않는다", async () => {
  const env = await setup("#/ask");
  let { done } = await ask(env, "김치찌개");
  env.pending.at(-1).resolve(ok({ answer: "근거를 찾지 못했습니다.", answer_html: "<p>근거를 찾지 못했습니다.</p>\n", grounded: false,
    sources: [], suggestion_error: "AI 제안 기준을 만들지 못했습니다." }));
  await done;
  assert.match(byClass(env.root, "assistant-ungrounded")[0].textContent, /근거 부족/);
  assert.equal(byClass(env.root, "assistant-sources").length, 0);
  ({ done } = await ask(env, "다시"));
  env.pending.at(-1).resolve(ok(grounded));
  await done;
  ({ done } = await ask(env, "또"));
  env.pending.at(-1).resolve(ok({ error: { message: "AI 답변을 지금 만들 수 없습니다." } }, 503));
  await done;
  const [error] = byClass(byClass(env.root, "guide-ask-result")[0], "error");
  assert.equal(error.role, "alert");
  assert.equal(byClass(env.root, "assistant-answer").length, 0);
  assert.equal(byClass(env.root, "guide-suggestion").length, 0);
});
