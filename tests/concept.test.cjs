// 개념 상세 화면(#/assistant/concepts/{id}, 3차 C·G30): 현재 목적의 확인 기록과 한 문제 판단의 한계, 퀴즈, 노트 보기,
// 결정적 관련 노트와 분리된 AI 일반 개념 추천(버튼 요청, 잠정 기본값). 실행: node --experimental-vm-modules --test tests/concept.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const B = "b".repeat(24);
const C = "c".repeat(24);
const submitEvent = { preventDefault() {} };
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const buttons = (root, text) => all(root, (n) => n.tag === "button" && n.textContent === text);
const links = (root) => all(root, (n) => n.tag === "a");

const detail = (over = {}) => ({
  goal: "interview",
  concept: { id: A, title: "TCP", tags: ["네트워크", "RAG"], status: "review", last_checked_at: "2026-12-10T00:00:00.000Z",
    updated_after_check: true, quiz_available: true },
  checks: [
    { question: "연결 순서는?", answer: "SYN", verdict: "partial", feedback_html: "<p>ACK가 빠졌다</p>\n",
      created_at: "2026-12-10T00:00:00.000Z", same_version: false },
    { question: "옛 질문", answer: "옛 답", verdict: "understood", feedback_html: "<p>좋다</p>\n",
      created_at: "2026-12-01T00:00:00.000Z", same_version: null },
  ],
  related: [
    { id: B, title: "소켓", status: "review", updated_after_check: false, shared_tags: ["네트워크"], linked: true },
    { id: C, title: "UDP", status: "unchecked", updated_after_check: false, shared_tags: [], linked: true },
  ],
  links_available: true,
  ...over,
});

async function concept(data = detail()) {
  const env = await setup(`#/assistant/concepts/${A}`);
  assert.equal(env.pending.length, 1); // AI 추천은 자동으로 요청하지 않는다
  assert.equal(env.pending[0].url, `/api/study/concepts/${A}`);
  env.pending[0].resolve(ok(data));
  await tick(); await tick();
  return env;
}

test("개념 상세는 기록 근거·한 문제 판단 한계·노트 보기·가이드로 돌아가기를 보이고 점수를 만들지 않는다", async () => {
  const env = await concept();
  assert.equal(env.root.dataset.view, "concept");
  const text = texts(env.root);
  assert.match(text, /TCP/);
  assert.match(text, /노트 하나를 개념 하나로 봅니다/);
  assert.match(text, /학습 목적: 기술 면접/);
  assert.match(text, /한 문제에 대한 AI 판단이며 숙달·점수가 아닙니다/);
  assert.doesNotMatch(text, /%/);
  assert.equal(links(env.root).find((a) => a.textContent === "학습 가이드로").href, "#/assistant");
  assert.equal(links(env.root).find((a) => a.textContent === "노트 보기").href, `#/posts/${A}`);
  const [evidence] = byClass(env.root, "concept-evidence");
  assert.match(evidence.textContent, /다시 볼 것[\s\S]*확인 후 수정됨/);
  const items = byClass(evidence, "concept-check");
  assert.equal(items.length, 2);
  assert.match(items[0].textContent, /연결 순서는\?[\s\S]*AI 판단 · 부분 이해[\s\S]*당시 노트와 다름/);
  assert.match(items[1].textContent, /옛 질문[\s\S]*이해함[\s\S]*알 수 없음/);
  const [mine] = all(items[0], (n) => n.tag === "details");
  assert.match(mine.textContent, /SYN/); // 내 답·피드백은 접어 둔다
  assert.deepEqual(byClass(mine, "markdown").map((n) => n._text), ["<p>ACK가 빠졌다</p>\n"]);

  const empty = await concept(detail({ goal: null, checks: [] }));
  assert.match(texts(empty.root), /현재 목적의 확인 기록이 없습니다/);
  assert.equal(buttons(empty.root, "퀴즈 받기")[0].disabled, true);
  assert.ok(links(empty.root).some((a) => a.href === "#/settings"));
});

test("최근 확인 기록은 어떤 노트 구간을 풀었는지 보이고 이전 기록에는 없는 구간을 꾸미지 않는다", async () => {
  const data = detail();
  data.checks[0].section = { index: 1, total: 4, title: "흐름 제어" };
  const env = await concept(data);
  const items = byClass(env.root, "concept-check");
  assert.match(items[0].textContent, /구간 2\/4 · 흐름 제어/);
  assert.doesNotMatch(items[1].textContent, /구간/);
});

test("관련 노트는 결정적 근거 칩과 상태로 보이고 AI 추천과 섞이지 않는다", async () => {
  const env = await concept();
  const [related] = byClass(env.root, "concept-related");
  assert.deepEqual(links(related).map((a) => a.href), [B, C].map((id) => `#/assistant/concepts/${id}`));
  assert.match(related.textContent, /소켓[\s\S]*다시 볼 것[\s\S]*같은 태그: 네트워크[\s\S]*내용 유사도 연결/);
  assert.match(related.textContent, /UDP[\s\S]*미확인/);
  assert.doesNotMatch(related.textContent, /AI 추론/);
  const off = await concept(detail({ related: [], links_available: false }));
  assert.match(byClass(off.root, "concept-related")[0].textContent, /같은 태그만 사용합니다[\s\S]*관련 노트가 없습니다/);
});

async function openQuiz(env) {
  const opened = buttons(env.root, "퀴즈 받기")[0].listeners.click();
  assert.equal(env.pending.at(-1).url, "/api/study/quiz");
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { post_id: A });
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "새 질문?", quiz_token: "tok" }));
  await opened;
  return all(env.root, (n) => n.tag === "form" && n.className.includes("guide-answer"))[0];
}
const judged = (verdict) => ok({ post: { id: A, title: "TCP" }, verdict, feedback: "좋다", feedback_html: "<p>좋다</p>\n",
  created_at: "2026-12-14T00:00:00.000Z" }, 201);
const afterCheck = (question, verdict, status) => detail({
  concept: { ...detail().concept, status, updated_after_check: false, last_checked_at: "2026-12-14T00:00:00.000Z" },
  checks: [{ question, answer: "a", verdict, feedback_html: "<p>f</p>", created_at: "2026-12-14T00:00:00.000Z", same_version: true },
    ...detail().checks] });

test("G30 퀴즈 판단 뒤 이 화면 데이터를 다시 불러 근거·상태를 갱신하고 답은 남긴다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  const answer = byName(form, "answer");
  assert.equal(answer.focused, true);
  answer.value = "SYN, SYN-ACK, ACK";
  const submitted = form.listeners.submit(submitEvent);
  await tick();
  assert.equal(env.pending.at(-1).url, "/api/study/checks");
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { post_id: A, question: "새 질문?", answer: "SYN, SYN-ACK, ACK", quiz_token: "tok" });
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}`);
  env.pending.at(-1).resolve(ok(afterCheck("새 질문?", "understood", "checked")));
  await submitted;
  assert.match(byClass(env.root, "guide-verdict")[0].textContent, /AI 판단 · 이해함/);
  const [evidence] = byClass(env.root, "concept-evidence");
  assert.match(evidence.textContent, /최근 퀴즈 이해함/);
  assert.doesNotMatch(evidence.textContent, /확인 후 수정됨/);
  assert.equal(byClass(evidence, "concept-check").length, 3);
  assert.equal(byName(form, "answer").value, "SYN, SYN-ACK, ACK");
});

test("G30 키보드로 답을 제출해도 판단 중·후에 제출 버튼이 비활성화되지 않아 포커스가 남는다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "SYN";
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  submit.focus();
  const submitted = form.listeners.submit(submitEvent);
  await tick();
  // disabled로 바꾸면 실제 브라우저에서 포커스가 body로 빠진다(1440 실측). 중복 제출은 busy 플래그가 막는다.
  assert.notEqual(submit.disabled, true);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  env.pending.at(-1).resolve(ok(afterCheck("새 질문?", "understood", "checked")));
  await submitted;
  assert.notEqual(submit.disabled, true);
  assert.equal(submit.focused, true);
});

test("G30 판단 뒤 재조회가 목적·제목·태그·퀴즈 가능 여부가 바뀐 응답이면 화면 문맥 전체를 맞추고 답·퀴즈 상자·초점은 남긴다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "SYN";
  const submit = all(form, (n) => n.tag === "button" && n.type === "submit")[0];
  submit.focus();
  const submitted = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  // 다른 탭에서 목적을 시험으로 바꾸고 노트 제목·태그를 고친 상황.
  env.pending.at(-1).resolve(ok(detail({ goal: "exam", checks: [],
    concept: { ...detail().concept, title: "TCP 개정", tags: ["전송"], status: "unchecked", last_checked_at: null,
      updated_after_check: false, quiz_available: true } })));
  await submitted;
  const text = texts(env.root);
  assert.match(byClass(env.root, "guide-goal-line")[0].textContent, /학습 목적: 시험/);
  assert.doesNotMatch(text, /기술 면접/);
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "TCP 개정");
  assert.deepEqual(byClass(env.root, "tag").filter((t) => !/같은 태그|내용 유사도/.test(t.textContent)).map((t) => t.textContent), ["전송"]);
  assert.notEqual(buttons(env.root, "퀴즈 받기")[0].disabled, true);
  assert.doesNotMatch(text, /긴 노트는 아직 퀴즈로 확인할 수 없습니다/);
  assert.match(byClass(env.root, "concept-evidence")[0].textContent, /미확인[\s\S]*현재 목적의 확인 기록이 없습니다/);
  assert.equal(byName(form, "answer").value, "SYN");
  assert.ok(byClass(env.root, "guide-verdict").length === 1); // 방금 받은 판단·퀴즈 상자는 그대로
  assert.equal(submit.focused, true);
});

test("G30 늦게 온 옛 재조회 응답·실패는 새 근거를 덮지 않는다", async () => {
  const env = await concept();
  let form = await openQuiz(env);
  byName(form, "answer").value = "1";
  const first = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  const r1 = env.pending.at(-1);
  form = await openQuiz(env);
  byName(form, "answer").value = "2";
  const second = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  const r2 = env.pending.at(-1);
  assert.notEqual(r1, r2);
  r2.resolve(ok(afterCheck("둘째", "understood", "checked")));
  await second;
  r1.resolve(ok(afterCheck("첫째", "not_yet", "review")));
  await first;
  const [evidence] = byClass(env.root, "concept-evidence");
  assert.match(evidence.textContent, /둘째/);
  assert.doesNotMatch(evidence.textContent, /첫째/);
  assert.match(evidence.textContent, /최근 퀴즈 이해함/);

  // 늦게 실패한 옛 재조회도 새 근거·상태를 되돌리지 않는다(실패 시 저장된 판단으로 상태를 채우는 경로).
  const env3 = await concept();
  form = await openQuiz(env3);
  byName(form, "answer").value = "1";
  const late = form.listeners.submit(submitEvent);
  env3.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  const f1 = env3.pending.at(-1);
  form = await openQuiz(env3);
  byName(form, "answer").value = "2";
  const fresh = form.listeners.submit(submitEvent);
  env3.pending.at(-1).resolve(judged("understood"));
  await tick();
  env3.pending.at(-1).resolve(ok(afterCheck("둘째", "understood", "checked")));
  await fresh;
  f1.resolve(ok({ error: { message: "DB 오류" } }, 503));
  await late;
  assert.match(byClass(env3.root, "concept-evidence")[0].textContent, /둘째/);
  assert.match(byClass(env3.root, "concept-evidence")[0].textContent, /최근 퀴즈 이해함/);
  assert.doesNotMatch(texts(env3.root), /근거를 갱신하지 못했습니다/);

  const env2 = await concept();
  form = await openQuiz(env2);
  byName(form, "answer").value = "x";
  const done = form.listeners.submit(submitEvent);
  env2.pending.at(-1).resolve(judged("not_yet"));
  await tick();
  env2.pending.at(-1).resolve(ok({ error: { message: "DB 오류" } }, 503));
  await done;
  assert.match(texts(env2.root), /근거를 갱신하지 못했습니다/);
  assert.match(byClass(env2.root, "concept-evidence")[0].textContent, /다시 볼 것/); // 저장된 판단으로 상태만 반영
});

test("G30 판단 실패·409는 답을 지우지 않고 409는 다시 받는다", async () => {
  const env = await concept();
  const form = await openQuiz(env);
  byName(form, "answer").value = "기존 답";
  let submitted = form.listeners.submit(submitEvent);
  await form.listeners.submit(submitEvent);
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ error: { message: "AI 퀴즈·판단을 지금 만들 수 없습니다." } }, 503));
  await submitted;
  assert.equal(env.pending.length, count);
  assert.equal(byName(form, "answer").value, "기존 답");
  submitted = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(ok({ error: { message: "노트가 바뀌었습니다. 퀴즈를 다시 받아 주세요." } }, 409));
  await submitted;
  assert.equal(byName(form, "answer").value, "기존 답");
  assert.equal(buttons(env.root, "퀴즈 다시 받기").length, 1);

  const long = await concept(detail({ concept: { ...detail().concept, quiz_available: true } }));
  assert.notEqual(buttons(long.root, "퀴즈 받기")[0].disabled, true);
  assert.doesNotMatch(texts(long.root), /긴 노트는 아직 퀴즈로 확인할 수 없습니다/);
});

test("AI 일반 개념 추천은 버튼으로만 요청하고 평문으로 보이며 실패는 그 상자만 알린다", async () => {
  const env = await concept();
  const [box] = byClass(env.root, "concept-ai");
  assert.match(box.textContent, /AI 추론 · 노트 내용 아님/);
  let asked = buttons(box, "AI 추천 받기")[0].listeners.click();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}/related-topics`);
  assert.equal(env.pending.at(-1).opts.method, "POST");
  await buttons(box, "AI 추천 받기")[0].listeners.click();
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ items: [{ topic: "[흐름 제어](#/posts/x)", reason: "다음 단계" }] }));
  await asked;
  assert.equal(env.pending.length, count);
  assert.equal(links(box).length, 0);
  assert.match(box.textContent, /\[흐름 제어\]\(#\/posts\/x\) — 다음 단계/); // 글자 그대로(링크로 해석하지 않음)
  asked = buttons(box, "AI 추천 받기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ error: { message: "AI 추천을 지금 만들 수 없습니다." } }, 503));
  await asked;
  assert.match(box.textContent, /만들 수 없습니다/);
  assert.equal(byClass(env.root, "concept-related")[0].children.length > 0, true);
});

test("없는 개념은 오류를 보인다", async () => {
  const env = await setup(`#/assistant/concepts/${A}`);
  env.pending[0].resolve(ok({ error: { message: "게시글을 찾을 수 없습니다." } }, 404));
  await tick(); await tick();
  assert.match(texts(env.root), /게시글을 찾을 수 없습니다/);
});


test("긴 노트 세션은 여러 구간 질문을 각각 표시하고 답·제출·건너뛰기 후 복귀를 지원한다", async () => {
  const env = await concept();
  const opened = buttons(env.root, "퀴즈 받기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, questions: [
    { question: "첫 질문?", quiz_token: "t1", section: { index: 0, total: 5, title: "서론" } },
    { question: "다음 질문?", quiz_token: "t2", section: { index: 3, total: 5, title: "상세" } }
  ] }));
  await opened;
  assert.equal(all(env.root, (n) => n.tag === "form" && n.className.includes("guide-answer")).length, 2);
  assert.match(texts(env.root), /이번 세션[\s\S]*서론[\s\S]*상세/);
  const forms = all(env.root, (n) => n.tag === "form" && n.className.includes("guide-answer"));
  byName(forms[1], "answer").value = "둘째 답";
  const sending = forms[1].listeners.submit(submitEvent);
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body), { post_id: A, question: "다음 질문?", answer: "둘째 답", quiz_token: "t2", section_index: 3 });
  env.pending.at(-1).resolve(judged("partial"));
  await tick();
  env.pending.at(-1).resolve(ok(afterCheck("다음 질문?", "partial", "review")));
  await sending;
  assert.equal(byName(forms[1], "answer").value, "둘째 답");
  assert.match(texts(env.root), /AI 판단 · 부분 이해/);
});
