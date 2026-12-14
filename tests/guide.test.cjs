// 학습 가이드의 관심사 방향과 보조 RAG 질문. 퀴즈는 개념 상세(tests/concept.test.cjs)에서 한다.
// 실행: node --experimental-vm-modules --test tests/guide.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const B = "b".repeat(24);
const C = "c".repeat(24);
const submitEvent = { preventDefault() {} };
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const links = (root) => all(root, (n) => n.tag === "a");
const status = (goal) => ({ goal, notes: [
  { id: A, title: "TCP", status: "review", last_checked_at: "2026-12-10T00:00:00.000Z", updated_after_check: true, quiz_available: true },
  { id: B, title: "소켓", status: "unchecked", last_checked_at: null, updated_after_check: false, quiz_available: true },
  { id: C, title: "긴 노트", status: "checked", last_checked_at: "2026-12-09T00:00:00.000Z", updated_after_check: false, quiz_available: false },
] });
const many = (n) => ({ goal: "interview", notes: Array.from({ length: n }, (_, i) => ({ id: String(i).padStart(24, "0"),
  title: `노트 ${i}`, status: ["review", "unchecked", "checked"][i % 3], last_checked_at: null, updated_after_check: i % 5 === 0,
  quiz_available: true })) });
// 관심사 기준 전체 방향(3차 B) 응답. 매칭은 서버가 정한 태그 일치·제목 포함뿐이다.
const direction = { goal: "interview", unmatched_count: 2, new_topics: [
  { interest: "네트워크", topic: "[흐름 제어](#/posts/x)", reason: "TCP 다음 단계" },
  { interest: "운영체제", topic: "가상 메모리", reason: "프로세스와 함께" }],
  interests: [
    { name: "네트워크", terms: ["네트워크", "QUIC"], uncovered_terms: ["QUIC"],
      status_counts: { review: 1, unchecked: 1, checked: 1 },
      notes: [
        { id: A, title: "TCP", status: "review", updated_after_check: true, match: [{ term: "네트워크", by: "tag" }] },
        { id: B, title: "소켓", status: "unchecked", updated_after_check: false, match: [{ term: "네트워크", by: "title" }] },
        { id: C, title: "긴 노트", status: "checked", updated_after_check: false, match: [{ term: "네트워크", by: "tag" }] }],
      review: [
        { id: A, title: "TCP", status: "review", updated_after_check: true, match: [{ term: "네트워크", by: "tag" }] },
        { id: B, title: "소켓", status: "unchecked", updated_after_check: false, match: [{ term: "네트워크", by: "title" }] }] },
    { name: "운영체제", terms: ["운영체제"], uncovered_terms: ["운영체제"], status_counts: { review: 0, unchecked: 0, checked: 0 },
      notes: [], review: [] }] };

async function guide(goal = "interview", data = status(goal), env) {
  env ??= await setup("#/assistant");
  const [s, l] = env.pending.slice(-2);
  assert.equal(s.url, "/api/study/status");
  assert.equal(l.url, "/api/graph/links");
  s.resolve(ok(data));
  l.resolve(ok({ links: [], min_score: 0.8 }));
  await tick(); await tick();
  return env;
}

const section = (root) => byClass(root, "guide-direction")[0];

test("G29 관심사마다 커버리지 줄과 확인 상태 줄을 다른 레이블로, 복습 추천은 개념 상세 링크와 매칭 이유로 보인다", async () => {
  const env = await guide("interview");
  assert.equal(env.pending[2].url, "/api/study/direction");
  env.pending[2].resolve(ok(direction));
  await tick();
  const groups = byClass(section(env.root), "interest-group");
  assert.deepEqual(groups.map((g) => all(g, (n) => n.tag === "h3")[0].textContent), ["네트워크", "운영체제"]);
  const [net, os] = groups;
  const coverage = byClass(net, "interest-coverage")[0];
  const checks = byClass(net, "interest-status")[0];
  assert.notEqual(coverage, checks);
  assert.match(coverage.textContent, /노트 3개/);
  assert.match(coverage.textContent, /노트 없는 용어[\s\S]*QUIC/);
  assert.match(checks.textContent, /확인 상태[\s\S]*다시 볼 것 1 · 미확인 1 · 최근 퀴즈 이해함 1/);
  const review = byClass(net, "interest-review")[0];
  assert.deepEqual(links(review).map((a) => a.href), [A, B].map((id) => `#/assistant/concepts/${id}`));
  assert.match(review.textContent, /TCP[\s\S]*다시 볼 것[\s\S]*확인 후 수정됨[\s\S]*태그 일치: 네트워크/);
  assert.match(review.textContent, /소켓[\s\S]*미확인[\s\S]*제목 포함: 네트워크/);
  const matched = all(net, (n) => n.tag === "details")[0]; // 매칭된 노트 전체는 접어 둔다
  assert.equal(links(matched).length, 3);
  assert.match(os.textContent, /노트 0개[\s\S]*운영체제/);
  assert.match(os.textContent, /복습 추천 없음/);
  const text = section(env.root).textContent;
  assert.match(text, /관심사 밖 노트 2개/);
  assert.match(text, /제목·태그 문자열 기준/); // ‘노트 없음’의 의미를 매칭 기준으로 한정
  assert.doesNotMatch(text, /%|충분|부족|점수/);
});

test("G29 AI 새 주제는 별도 영역에 링크 없는 평문으로 관심사 이름과 함께 보인다", async () => {
  const env = await guide("interview");
  env.pending[2].resolve(ok(direction));
  await tick();
  const [ai] = byClass(env.root, "guide-direction-ai");
  assert.ok(!byClass(section(env.root), "interest-group").some((g) => g === ai));
  assert.match(ai.textContent, /AI 추론 · 노트 내용 아님/);
  assert.match(ai.textContent, /네트워크[\s\S]*\[흐름 제어\]\(#\/posts\/x\) — TCP 다음 단계/);
  assert.match(ai.textContent, /운영체제[\s\S]*가상 메모리 — 프로세스와 함께/);
  assert.equal(links(ai).length, 0);
  assert.equal(byClass(ai, "markdown").length, 0);
});

test("관심사가 없으면 설정 링크를 보이고, AI 실패·요청 실패에도 노트 목록은 남는다", async () => {
  const empty = await guide("interview");
  empty.pending[2].resolve(ok({ goal: "interview", interests: [], unmatched_count: 3, new_topics: [] }));
  await tick();
  const text = section(empty.root).textContent;
  assert.match(text, /학습 설정에서 관심사를 직접 작성하세요/);
  assert.ok(links(section(empty.root)).some((a) => a.href === "#/settings"));
  assert.equal(byClass(empty.root, "guide-direction-ai").length, 0);

  const failed = await guide("interview");
  failed.pending[2].resolve(ok({ ...direction, new_topics: [], topics_error: "AI 새 주제 제안을 지금 만들 수 없습니다." }));
  await tick();
  assert.equal(byClass(section(failed.root), "interest-group").length, 2);
  assert.match(byClass(failed.root, "guide-direction-ai")[0].textContent, /만들 수 없습니다/);
  assert.equal(byClass(failed.root, "guide-map-node").length, 3);

  const down = await guide("interview");
  down.pending[2].resolve(ok({ error: { message: "서버 오류" } }, 500));
  await tick();
  assert.match(section(down.root).textContent, /서버 오류/);
  assert.equal(byClass(down.root, "guide-map-node").length, 3);
});

async function ask(env, question) {
  const form = all(env.root, (n) => n.tag === "form" && n.className.includes("guide-ask"))[0];
  byName(form, "question").value = question;
  const done = form.listeners.submit(submitEvent);
  await tick();
  return { form, done };
}

const grounded = { answer: "TCP는 다시 볼 것", answer_html: "<p>TCP는 다시 볼 것</p>\n", grounded: true,
  sources: [{ id: A, title: "TCP", status: "review" }], goal_suggestion: "흐름 제어", goal_suggestion_html: "<p>흐름 제어</p>\n" };

test("보조 영역 RAG 질문은 근거 답변·참고 글(상태)·AI 제안 기준을 나눠 보인다", async () => {
  const env = await guide("interview");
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

test("RAG 질문의 근거 부족·오류를 구분하고, 오류 뒤에는 앞선 답변이 남지 않는다", async () => {
  const env = await guide("interview");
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

test("노트가 없으면 빈 노트 안내를 보인다", async () => {
  const env = await guide("interview", { goal: "interview", notes: [] });
  assert.equal(byClass(env.root, "guide-note-row").length, 0);
  assert.match(texts(env.root), /아직 노트가 없습니다/);
});
