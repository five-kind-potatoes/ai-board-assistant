// 노트 상세의 AI 질문 패널: 질문 → AI 일반 설명(검색 없음), 오류 표시, 확인 후 AI note 저장.
// 상단 #/assistant는 학습 가이드로 바뀌었다(tests/guide.test.cjs).
// 실행: node --experimental-vm-modules --test tests/assistant.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const ID = "b".repeat(24);
const submitEvent = { preventDefault() {} };
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const form = (root) => all(root, (n) => n.tag === "form" && n.className.includes("assistant-form"))[0];
const submitButton = (root) => all(form(root), (n) => n.tag === "button" && n.type === "submit")[0];
const panel = (root) => byClass(root, "assistant-widget")[0]; // 상세의 다른 오류 표시와 구분한다
const detailPost = { id: ID, title: "TCP", author: "unknown", tags: [], created_at: "2026-12-11T00:00:00.000Z",
  updated_at: null, body: "본문", body_html: "<p>본문</p>", comments: [] };

// 상세 화면을 그린 뒤 글 조회 요청을 지워, 패널의 요청부터 0번으로 센다.
async function assistant() {
  const env = await setup(`#/posts/${ID}`);
  env.pending[0].resolve(ok(detailPost));
  await tick(); await tick();
  env.pending.splice(0);
  return env;
}

// async 함수가 Promise를 그대로 돌려주면 await가 응답까지 기다리므로 객체로 감싼다.
async function ask(env, question) {
  byName(env.root, "question").value = question;
  const done = form(env.root).listeners.submit(submitEvent);
  await tick();
  return { done };
}

// 상세 패널은 RAG 검색 없이 일반 설명만 받는다(/api/explain). 근거 답변·참고 글·근거 부족 표시는 학습 가이드가 맡는다(guide.test.cjs).
const general = { answer: "`SYN` → **SYN-ACK** → ACK", answer_html: "<p><code>SYN</code> → <strong>SYN-ACK</strong> → ACK</p>\n" };
// 서버가 render_markdown으로 만든 HTML이 markdown 블록에 그대로 들어갔는가(가짜 DOM은 innerHTML 문자열을 보관한다).
const markdownHtml = (box) => byClass(box, "markdown").map((n) => n._text);

test("상세 질문은 현재 글 ID와 함께 /api/explain으로 보내고 AI 설명만 보이며, 근거 답변·참고 글·근거 부족 표시는 없다", async () => {
  const env = await assistant();
  assert.ok(all(env.root, (n) => n.tag === "label" && n.htmlFor === byName(env.root, "question").id)[0]);
  const { done } = await ask(env, "TCP 3-way handshake?");
  assert.equal(env.pending.length, 1);
  assert.equal(env.pending[0].url, "/api/explain");
  assert.equal(env.pending[0].opts.method, "POST");
  assert.deepEqual(JSON.parse(env.pending[0].opts.body), { question: "TCP 3-way handshake?", post_id: ID }); // 제목·태그는 서버가 ID로 읽는다
  assert.equal(submitButton(env.root).disabled, true);
  assert.match(texts(panel(env.root)), /AI 설명을 만드는 중/);
  assert.doesNotMatch(texts(panel(env.root)), /근거를 찾는/);

  env.pending[0].resolve(ok(general));
  await done;
  assert.equal(submitButton(env.root).disabled, false);
  const [box] = byClass(env.root, "assistant-general");
  assert.deepEqual(markdownHtml(box), [general.answer_html]);
  assert.equal(byClass(box, "assistant-label")[0].textContent, "AI 설명");
  assert.doesNotMatch(texts(env.root), /노트 근거/); // 상세 화면 어디에도 쓸모없는 구분 문구가 없다
  for (const cls of ["assistant-answer", "assistant-sources", "assistant-ungrounded"]) {
    assert.equal(byClass(panel(env.root), cls).length, 0, cls);
  }
  assert.doesNotMatch(texts(panel(env.root)), /참고 글|근거 부족/);
  assert.equal(byClass(panel(env.root), "error").length, 0);
});

test("답변을 기다리는 동안 다시 제출해도 요청은 하나다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "첫 질문");
  await form(env.root).listeners.submit(submitEvent); // 비활성 버튼을 거치지 않고 핸들러를 직접 불러도
  assert.equal(env.pending.length, 1);
  env.pending[0].resolve(ok(general));
  await done;
});

test("오류는 경고로 보이고 앞선 답변을 지운다, 다시 물으면 회복한다", async () => {
  const env = await assistant();
  let { done } = await ask(env, "TCP?");
  env.pending[0].resolve(ok(general));
  await done;

  ({ done } = await ask(env, "TCP 다시?"));
  env.pending[1].resolve(ok({ error: { message: "AI 답변을 지금 만들 수 없습니다. 잠시 후 다시 시도해 주세요." } }, 503));
  await done;
  const [error] = byClass(panel(env.root), "error");
  assert.equal(error.role, "alert");
  assert.match(error.textContent, /잠시 후 다시/);
  assert.equal(byClass(env.root, "assistant-general").length, 0); // 이전 설명이 남지 않는다
  assert.equal(submitButton(env.root).disabled, false);

  ({ done } = await ask(env, "TCP 세 번째?"));
  env.pending[2].resolve(ok(general));
  await done;
  assert.equal(byClass(panel(env.root), "error").length, 0);
  assert.equal(byClass(env.root, "assistant-general").length, 1);
});

test("답변이 오기 전에 다른 화면으로 가면 그 화면을 바꾸지 않는다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP?");
  env.location.hash = "#/new";
  await env.module("main.js").route();
  const before = texts(env.root);
  env.pending[0].resolve(ok(general));
  await done;
  assert.equal(texts(env.root), before);
});

test("초안 생성에 실패하면 설명을 유지하고 다시 생성할 수 있다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP란?");
  env.pending[0].resolve(ok(general));
  await done;
  const save = all(env.root, n => n.tag === "button" && n.textContent === "AI 설명을 Sticky Memo로 저장")[0];
  let drafted = save.listeners.click();
  env.pending[1].resolve(ok({ error: { message: "데이터베이스에 연결할 수 없습니다." } }, 503));
  await drafted;
  assert.equal(save.disabled, false);
  assert.match(byClass(panel(env.root), "error")[0].textContent, /데이터베이스/);
  assert.deepEqual(markdownHtml(byClass(env.root, "assistant-general")[0]), [general.answer_html]);
  drafted = save.listeners.click();
  assert.equal(env.pending[2].url, "/api/explain/note-draft");
  env.pending[2].resolve(ok({ note: "### TCP", note_html: "<h3>TCP</h3>" }));
  await drafted;
  assert.equal(env.pending.length, 3);
});

test("저장 버튼은 먼저 Markdown 초안을 만들어 본문 위치와 요점을 확인시킨 뒤 저장한다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP 연결은 어떻게 만들지?");
  env.pending[0].resolve(ok(general));
  await done;
  byName(env.root, "question").value = "다른 질문";
  const save = all(env.root, n => n.tag === "button" && n.textContent === "AI 설명을 Sticky Memo로 저장")[0];
  const drafted = save.listeners.click();
  assert.equal(env.pending[1].url, "/api/explain/note-draft");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), {
    post_id: ID, question: "TCP 연결은 어떻게 만들지?", answer: general.answer });
  const note = "### TCP 연결 수립\n\n본문의 **「연결 수립」 절**에 같은 내용이 정리되어 있다.\n- 추가 요점";
  env.pending[1].resolve(ok({ note, note_html: "<h3>TCP 연결 수립</h3><p>본문의 연결 수립 절</p>" }));
  await drafted;
  assert.equal(env.pending.length, 2); // 초안은 아직 DB에 쓰이지 않는다
  assert.deepEqual(markdownHtml(panel(env.root)).slice(-1), ["<h3>TCP 연결 수립</h3><p>본문의 연결 수립 절</p>"]);
  const confirm = all(env.root, n => n.tag === "button" && n.textContent === "이 내용으로 Sticky Memo 저장")[0];
  const saved = confirm.listeners.click();
  assert.deepEqual(JSON.parse(env.pending[2].opts.body), { author: "AI", body: note });
  env.pending[2].resolve(ok({}, 201));
  await tick();
  env.pending[3].resolve(ok(detailPost));
  await saved;
});

test("초안 생성 중 버튼을 다시 눌러도 생성 요청은 하나다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP?");
  env.pending[0].resolve(ok(general));
  await done;
  const save = all(env.root, n => n.tag === "button" && n.textContent === "AI 설명을 Sticky Memo로 저장")[0];
  const first = save.listeners.click();
  const second = save.listeners.click();
  await tick();
  const count = env.pending.length;
  for (const request of env.pending.slice(1)) request.resolve(ok({ note: "### TCP", note_html: "<h3>TCP</h3>" }));
  await Promise.all([first, second]);
  assert.equal(count, 2);
});

test("note 저장 실패 후 같은 초안으로 다시 저장할 수 있다", async () => {
  const env = await assistant();
  const { done } = await ask(env, "TCP?");
  env.pending[0].resolve(ok(general));
  await done;
  const prepare = all(env.root, n => n.tag === "button" && n.textContent === "AI 설명을 Sticky Memo로 저장")[0];
  const drafted = prepare.listeners.click();
  env.pending[1].resolve(ok({ note: "### TCP\n\n- 요점", note_html: "<h3>TCP</h3>" }));
  await drafted;
  const confirm = all(env.root, n => n.tag === "button" && n.textContent === "이 내용으로 Sticky Memo 저장")[0];
  const first = confirm.listeners.click();
  env.pending[2].resolve(ok({ error: { message: "저장 실패" } }, 503));
  await first;
  assert.equal(confirm.disabled, false);
  assert.match(byClass(panel(env.root), "error")[0].textContent, /저장 실패/);
  const retry = confirm.listeners.click();
  assert.equal(env.pending[3].url, `/api/posts/${ID}/comments`);
  assert.deepEqual(JSON.parse(env.pending[3].opts.body), { author: "AI", body: "### TCP\n\n- 요점" });
  env.pending[3].resolve(ok({}, 201));
  await tick();
  env.pending[4].resolve(ok(detailPost));
  await retry;
});
