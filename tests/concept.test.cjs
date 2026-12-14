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

// 2차 레이아웃: 서버가 질문별 카드(questions)·구간 판단(sections)·점수(score)·직접 연결 노트(neighbors)를 준다.
// 따로 주지 않으면 checks를 카드 하나씩(이전 시도 없음)으로 쓴다.
const detail = (over = {}) => { const d = {
  goal: "interview",
  concept: { id: A, title: "TCP", tags: ["네트워크", "RAG"], status: "review", last_checked_at: "2026-12-10T00:00:00.000Z",
    updated_after_check: true, quiz_available: true },
  checks: [
    { id: "k1", question: "연결 순서는?", answer: "SYN", verdict: "partial", feedback_html: "<p>ACK가 빠졌다</p>\n",
      created_at: "2026-12-10T00:00:00.000Z", same_version: false },
    { id: "k2", question: "옛 질문", answer: "옛 답", verdict: "understood", feedback_html: "<p>좋다</p>\n",
      created_at: "2026-12-01T00:00:00.000Z", same_version: null },
  ],
  related: [
    { id: B, title: "소켓", status: "review", updated_after_check: false, shared_tags: ["네트워크"], linked: true },
    { id: C, title: "UDP", status: "unchecked", updated_after_check: false, shared_tags: [], linked: true },
  ],
  neighbors: [
    { id: B, title: "소켓", status: "review", updated_after_check: false, score: 0.9 },
    { id: C, title: "UDP", status: "unchecked", updated_after_check: false, score: 0.8 },
  ],
  sections: [{ index: 0, title: "연결", verdict: "partial", heading: 0 }, { index: 1, title: "흐름", verdict: null, heading: 1 }],
  score: { checked: 1, total: 2, points: 0.5 },
  links_available: true,
  ...over,
}; if (!over.questions) d.questions = d.checks.map((c) => ({ ...c, attempts: [] })); return d; };

async function concept(data = detail()) {
  const env = await setup(`#/assistant/concepts/${A}`);
  assert.equal(env.pending.length, 1); // AI 추천은 자동으로 요청하지 않는다
  assert.equal(env.pending[0].url, `/api/study/concepts/${A}`);
  env.pending[0].resolve(ok(data));
  await tick(); await tick();
  return env;
}

test("개념 상세는 기록 근거·노트 보기·가이드로 돌아가기를 보이고 3차에서 뺀 안내 문구는 없다", async () => {
  const env = await concept();
  assert.equal(env.root.dataset.view, "concept");
  const text = texts(env.root);
  assert.match(text, /TCP/);
  assert.doesNotMatch(text, /노트 하나를 개념 하나로|학습 목적:|설정에서 변경|숙달 판정|이해함 1 · 부분|AI 추론|노트 내용 아님|제목·태그·학습 목적만/);
  assert.equal(byClass(env.root, "guide-goal-line").length, 0);
  assert.equal(links(env.root).find((a) => a.textContent === "학습 가이드로").href, "#/assistant");
  assert.equal(links(env.root).find((a) => a.textContent === "노트 보기").href, `#/posts/${A}`);
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /다시 볼 것[\s\S]*확인 후 수정됨/);
  const [evidence] = byClass(env.root, "concept-evidence");
  const items = byClass(evidence, "concept-check");
  assert.equal(items.length, 2);
  assert.match(items[0].textContent, /부분 이해[\s\S]*연결 순서는\?[\s\S]*노트가 바뀌어/);
  assert.match(items[1].textContent, /이해함[\s\S]*옛 질문[\s\S]*버전 정보가 없는/);
  const [mine] = all(items[0], (n) => n.tag === "details");
  assert.match(mine.textContent, /SYN/); // 내 답·피드백은 접어 둔다
  assert.deepEqual(byClass(mine, "markdown").map((n) => n._text), ["<p>ACK가 빠졌다</p>\n"]);

  const empty = await concept(detail({ goal: null, checks: [] }));
  assert.match(texts(empty.root), /현재 목적의 확인 기록이 없습니다/);
  assert.equal(buttons(empty.root, "새 퀴즈 받기")[0].disabled, true);
  assert.ok(links(empty.root).some((a) => a.href === "#/settings"));
});

test("최근 확인 기록은 어떤 노트 구간을 풀었는지 보이고 이전 기록에는 없는 구간을 꾸미지 않는다", async () => {
  const [first, second] = detail().checks;
  const env = await concept(detail({ checks: [{ ...first, section: { index: 1, total: 4, title: "흐름 제어" } }, second] }));
  assert.equal(byClass(env.root, "concept-board-column").length, 0); // 판단별 열 없이 한 열 목록
  assert.equal(byClass(env.root, "concept-checks").length, 1);
  const items = byClass(env.root, "concept-check");
  assert.match(items[0].textContent, /구간 2\/4 · 흐름 제어/);
  assert.doesNotMatch(items[1].textContent, /구간/);
});

test("관련 노트는 현재 노드를 가운데 둔 그래프로 직접 연결된 노트만 상태 점과 함께 보이고 AI 추천과 섞이지 않는다", async () => {
  const env = await concept();
  const [related] = byClass(env.root, "concept-related");
  assert.deepEqual(links(related).map((a) => a.href), [B, C].map((id) => `#/assistant/concepts/${id}`));
  const [center] = byClass(related, "concept-graph-center");
  assert.equal(center.tag, "span"); // 현재 노드는 자기 자신으로 가는 링크가 아니다
  assert.match(center.textContent, /TCP/);
  const nodes = byClass(related, "concept-graph-node").filter((n) => n.tag === "a");
  assert.deepEqual(nodes.map((n) => byClass(n, "guide-status-mark")[0].className.split(" ").find((c) => c.startsWith("status-"))),
    ["status-review", "status-unchecked"]);
  assert.deepEqual(nodes.map((n) => n.attrs["aria-label"]), ["소켓, 다시 볼 것", "UDP, 미확인"]);
  assert.equal(all(related, (n) => n.tag === "line").length, 2);
  assert.doesNotMatch(related.textContent, /AI 추론|같은 태그/);
  for (const over of [{ neighbors: [] }, { neighbors: [], links_available: false }]) {
    const lone = await concept(detail(over)); // 연결이 없어도 현재 노드는 항상 가운데
    const [box] = byClass(lone.root, "concept-related");
    assert.match(byClass(box, "concept-graph-center")[0].textContent, /TCP/);
    assert.equal(links(box).length, 0);
    assert.equal(all(box, (n) => n.tag === "line").length, 0);
    assert.match(box.textContent, over.links_available === false ? /내용 유사도 연결을 계산할 수 없습니다/ : /직접 연결된 노트가 없습니다/);
  }
});

async function openQuiz(env) {
  const opened = buttons(env.root, "새 퀴즈 받기")[0].listeners.click();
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
  checks: [{ id: `n-${question}`, question, answer: "a", verdict, feedback_html: "<p>f</p>", created_at: "2026-12-14T00:00:00.000Z", same_version: true },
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
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
  assert.doesNotMatch(byClass(env.root, "concept-summary")[0].textContent, /확인 후 수정됨/);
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
  assert.doesNotMatch(text, /기술 면접|학습 목적/);
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "TCP 개정");
  assert.deepEqual(byClass(env.root, "tag").filter((t) => !/같은 태그|내용 유사도/.test(t.textContent)).map((t) => t.textContent), ["전송"]);
  assert.notEqual(buttons(env.root, "새 퀴즈 받기")[0].disabled, true);
  assert.doesNotMatch(text, /긴 노트는 아직 퀴즈로 확인할 수 없습니다/);
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /미확인/);
  assert.match(byClass(env.root, "concept-evidence")[0].textContent, /현재 목적의 확인 기록이 없습니다/);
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
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);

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
  assert.match(byClass(env3.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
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
  assert.match(byClass(env2.root, "concept-summary")[0].textContent, /다시 볼 것/); // 저장된 판단으로 상태만 반영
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
  assert.notEqual(buttons(long.root, "새 퀴즈 받기")[0].disabled, true);
  assert.doesNotMatch(texts(long.root), /긴 노트는 아직 퀴즈로 확인할 수 없습니다/);
});

test("AI 일반 개념 추천은 버튼으로만 요청하고 평문으로 보이며 실패는 그 상자만 알린다", async () => {
  const env = await concept();
  const [box] = byClass(env.root, "concept-ai");
  assert.doesNotMatch(box.textContent, /AI 추론|노트 내용 아님/);
  let asked = buttons(box, "AI 추천 받기")[0].listeners.click();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}/related-topics`);
  assert.equal(env.pending.at(-1).opts.method, "POST");
  await buttons(box, "AI 추천 받기")[0].listeners.click();
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ items: [{ topic: "[흐름 제어](#/posts/x)", reason: "다음 단계" }] }));
  await asked;
  assert.equal(env.pending.length, count);
  assert.equal(links(box).length, 0);
  const [chip] = byClass(box, "concept-topic");
  assert.equal(chip.tag, "button"); // 태그 칩, 이유는 누르면 칩 줄 아래 새 행으로 본다
  assert.equal(chip.textContent, "[흐름 제어](#/posts/x)"); // 글자 그대로(링크로 해석하지 않음)
  assert.equal(chip.title, "다음 단계");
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
  const opened = buttons(env.root, "새 퀴즈 받기")[0].listeners.click();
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


// --- 개선(docs/CONCEPT_DETAIL_PLAN.md): 요약 중심 배치, 판단 배지, 같은 질문 다시 답하기 ---

test("2차 배치: 영역은 작은 화면 순서(타이틀→퀴즈 상태→이해도 요약→기록→관련 노트→AI)로 한 격자에 놓인다", async () => {
  const env = await concept();
  const [layout] = byClass(env.root, "concept-layout");
  const order = ["concept-title", "concept-summary", "concept-understanding", "concept-evidence", "concept-related", "concept-ai"];
  // 문서 순서 = 작은 화면 순서. 관련 노트·AI는 넓은 화면에서 함께 붙어 있도록 concept-side로 묶는다(3차: 오른쪽 빈 공간 해소).
  const found = all(layout, (n) => order.some((c) => (n.className || "").split(" ").includes(c)));
  assert.deepEqual(found.map((n) => order.find((c) => n.className.split(" ").includes(c))), order);
  assert.deepEqual(byClass(layout, "concept-side")[0].children.map((n) => n.className.split(" ").at(-1)), ["concept-related", "concept-ai"]);
  const [summary] = byClass(env.root, "concept-summary");
  assert.match(summary.textContent, /다시 볼 것[\s\S]*확인 후 수정됨/);
  assert.equal(buttons(summary, "새 퀴즈 받기").length, 1);
  assert.equal(links(summary).find((a) => a.textContent === "노트 보기").href, `#/posts/${A}`);
  assert.doesNotMatch(byClass(env.root, "concept-evidence")[0].textContent, /관련 노트|AI 추론/);
});

test("퀴즈 상태는 점수 x / y(판단 합 / 확인 구간)와 구간 a/b 확인·판단별 개수 한 줄을 보이고 백분율·확인 전 점수를 만들지 않는다", async () => {
  const env = await concept(detail({ sections: [{ index: 0, title: "a", verdict: "understood" }, { index: 1, title: "b", verdict: "partial" },
    { index: 2, title: "c", verdict: "partial" }, { index: 3, title: "d", verdict: null }], score: { checked: 3, total: 4, points: 2 } }));
  const [summary] = byClass(env.root, "concept-summary");
  assert.equal(byClass(summary, "concept-score")[0].textContent, "점수 2 / 3");
  assert.equal(byClass(summary, "concept-score-line")[0].textContent, "구간 3/4 확인 · ✓이해함 1 · ◐부분 이해 2 · ✕아직 아님 0");
  assert.doesNotMatch(summary.textContent, /%/);
  const half = await concept(detail({ score: { checked: 1, total: 2, points: 0.5 } }));
  assert.equal(byClass(half.root, "concept-score")[0].textContent, "점수 0.5 / 1");
  const none = await concept(detail({ sections: [{ index: 0, title: "a", verdict: null }], score: { checked: 0, total: 1, points: 0 } }));
  const [s2] = byClass(none.root, "concept-summary");
  assert.equal(byClass(s2, "concept-score")[0].textContent, "아직 확인 전");
  assert.match(s2.textContent, /구간 0\/1 확인/);
  assert.doesNotMatch(s2.textContent, /점수|%/);
});

test("이해도 요약은 노트 전체 구간을 칸 띠로만 보이고 미확인 칸을 구분하며 줄글·퀴즈 버튼이 없다", async () => {
  const env = await concept(detail({ sections: [{ index: 0, title: "연결", verdict: "understood" }, { index: 1, title: "흐름", verdict: null },
    { index: 2, title: "종료", verdict: "not_yet" }] }));
  const [box] = byClass(env.root, "concept-understanding");
  const cells = byClass(box, "concept-strip-cell");
  assert.deepEqual(cells.map((c) => c.className.split(" ").find((k) => k.startsWith("verdict-"))),
    ["verdict-understood", "verdict-unchecked", "verdict-not_yet"]);
  assert.deepEqual(cells.map((c) => byClass(c, "sr-only")[0].textContent),
    ["구간 1 연결: 이해함, 노트에서 보기", "구간 2 흐름: 미확인, 노트에서 보기", "구간 3 종료: 아직 아님, 노트에서 보기"]); // 링크 이름
  // 호버·키보드 포커스 툴팁: 칸은 노트 보기로 가는 링크(키보드 포커스·Enter)이고 구간 제목·판단을 툴팁으로 단다(네이티브 title 중복 없음).
  assert.ok(cells.every((c) => c.tag === "a" && c.href === `#/posts/${A}` && !c.title));
  assert.deepEqual(cells.map((c) => c.dataset.tip), ["1. 연결 · 이해함", "2. 흐름 · 미확인", "3. 종료 · 아직 아님"]);
  assert.equal(byClass(box, "concept-strip-titles").length, 0); // 4차: 칸 아래 구간 제목 목록 없음, 툴팁만
  assert.equal(all(box, (n) => n.tag === "button" || n.tag === "p").length, 0);
});

test("질문별 기록은 한 열 목록에 질문당 카드 하나를 두고 이전 시도는 접으며 판단 시각을 보이지 않는다", async () => {
  const card = { id: "n1", question: "흐름?", answer: "새 답", verdict: "understood", feedback_html: "<p>좋다</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, attempts: [
      { id: "o1", question: "흐름?", answer: "옛 답", verdict: "not_yet", feedback_html: "<p>부족</p>", created_at: "2026-12-11T00:00:00.000Z", same_version: true }] };
  const other = { id: "n2", question: "연결?", answer: "x", verdict: "not_yet", feedback_html: "<p>f</p>",
    created_at: "2026-12-10T00:00:00.000Z", same_version: true, attempts: [] };
  const env = await concept(detail({ questions: [card, other] }));
  const [board] = byClass(env.root, "concept-evidence");
  assert.equal(byClass(board, "concept-board-column").length, 0);
  const cards = byClass(board, "concept-check");
  assert.deepEqual(cards.map((n) => n.textContent.match(/흐름\?|연결\?/)[0]), ["흐름?", "연결?"]); // 서버 순서(최근 시도 순)
  assert.match(byClass(cards[0], "concept-verdict")[0].textContent, /✓이해함/);
  const [mine] = all(cards[0], (n) => n.tag === "details");
  assert.match(all(mine, (n) => n.tag === "summary")[0].textContent, /이전 시도 1개/);
  assert.match(mine.textContent, /새 답[\s\S]*좋다[\s\S]*아직 아님[\s\S]*옛 답[\s\S]*부족/);
  assert.equal(buttons(cards[0], "이 질문에 다시 답하기").length, 1);
  assert.doesNotMatch(board.textContent, /2026|AI 판단 ·/);
});

test("기록 판단은 글자와 서로 다른 모양 표식으로 구분되고 기록마다 판단 클래스를 단다", async () => {
  const verdicts = ["understood", "partial", "not_yet"];
  const env = await concept(detail({ checks: verdicts.map((verdict, i) => ({ id: `v${i}`, question: `질문 ${i}`, answer: "a",
    verdict, feedback_html: "<p>f</p>", created_at: "2026-12-10T00:00:00.000Z", same_version: true })) }));
  const items = byClass(env.root, "concept-check");
  assert.deepEqual(items.map((n) => verdicts.find((v) => n.className.split(" ").includes(`verdict-${v}`))), verdicts);
  const badges = items.map((n) => byClass(n, "concept-verdict")[0]);
  const marks = badges.map((b) => byClass(b, "concept-verdict-mark")[0]);
  assert.deepEqual(badges.map((b, i) => b.textContent.replace(marks[i].textContent, "").trim()), ["이해함", "부분 이해", "아직 아님"]);
  assert.equal(new Set(marks.map((m) => m.textContent)).size, 3); // 색이 없어도 모양 글리프가 다르다
  assert.ok(marks.every((m) => m.attrs["aria-hidden"] === "true"));
});

test("같은 버전 기록만 같은 질문에 다시 답할 수 있고 새 확인값으로 제출해 새 기록을 추가한다", async () => {
  const same = { id: "k0", question: "흐름 제어는?", answer: "윈도", verdict: "partial", feedback_html: "<p>더</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: { index: 1, total: 3, title: "흐름" } };
  const env = await concept(detail({ checks: [same, ...detail().checks] }));
  const items = byClass(env.root, "concept-check");
  assert.equal(buttons(items[0], "이 질문에 다시 답하기").length, 1);
  for (const item of items.slice(1)) {
    assert.equal(buttons(item, "이 질문에 다시 답하기").length, 0);
    assert.match(item.textContent, /새 퀴즈 받기/);
  }
  const [again] = buttons(items[0], "이 질문에 다시 답하기");
  // 실제 브라우저는 문서에 붙지 않은 요소의 focus()를 무시한다: 포커스 시점에 화면 트리에 붙어 있었는지 기록한다.
  const top = (n) => { while (n.parentElement) n = n.parentElement; return n; };
  const proto = Object.getPrototypeOf(env.root);
  const focus = proto.focus;
  proto.focus = function () { this.attachedOnFocus = top(this) === top(env.root); focus.call(this); };
  const opening = again.listeners.click();
  await again.listeners.click(); // 발급 중 중복 요청 없음
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}/checks/k0/retry`);
  assert.equal(env.pending.at(-1).opts.method, "POST");
  const count = env.pending.length;
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "흐름 제어는?", quiz_token: "retry-tok",
    section: { index: 1, total: 3, title: "흐름" } }));
  await opening;
  assert.equal(env.pending.length, count);
  // 11차: 재응답 상자는 퀴즈 상태가 아니라 그 질문 카드 안에 열린다.
  const [quiz] = byClass(byClass(env.root, "concept-check")[0], "concept-retry-box");
  assert.match(quiz.textContent, /같은 질문에 다시 답합니다[\s\S]*흐름 제어는\?/);
  assert.equal(all(byClass(env.root, "concept-summary")[0], (n) => n.tag === "form").length, 0);
  const form = all(quiz, (n) => n.tag === "form")[0];
  assert.equal(byName(form, "answer").focused, true);
  assert.equal(byName(form, "answer").attachedOnFocus, true);
  proto.focus = focus;
  byName(form, "answer").value = "슬라이딩 윈도";
  const submitted = form.listeners.submit(submitEvent);
  assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body),
    { post_id: A, question: "흐름 제어는?", answer: "슬라이딩 윈도", quiz_token: "retry-tok", section_index: 1 });
  env.pending.at(-1).resolve(judged("understood"));
  await tick();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${A}`);
  const latest = { ...same, id: "k9", answer: "슬라이딩 윈도", verdict: "understood", attempts: [{ ...same }] };
  env.pending.at(-1).resolve(ok(detail({ checks: [latest, ...detail().checks],
    questions: [latest, ...detail().checks.map((c) => ({ ...c, attempts: [] }))],
    concept: { ...detail().concept, status: "checked", updated_after_check: false } })));
  await submitted;
  assert.match(byClass(env.root, "concept-summary")[0].textContent, /최근 퀴즈 이해함/);
  const [card] = byClass(env.root, "concept-check");
  assert.match(byClass(card, "concept-verdict")[0].textContent, /이해함/); // 카드가 최신 시도로 갱신
  assert.match(card.textContent, /이전 시도 1개/);
  assert.equal(byClass(env.root, "concept-retry-box").length, 0); // 성공하면 상자를 닫는다
  assert.equal(buttons(card, "이 질문에 다시 답하기")[0].focused, true); // 같은 질문 카드에서 이어 간다
});

test("다시 답하기 확인값 발급이 거절되면 이유를 보이고 버튼과 기록은 그대로 둔다", async () => {
  const same = { id: "k0", question: "q", answer: "a", verdict: "not_yet", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true };
  const env = await concept(detail({ checks: [same] }));
  const [again] = buttons(env.root, "이 질문에 다시 답하기");
  again.focus();
  const opening = again.listeners.click();
  env.pending.at(-1).resolve(ok({ error: { message: "이 기록 이후 노트가 바뀌어 같은 질문에 다시 답할 수 없습니다. 새 퀴즈를 받아 주세요." } }, 409));
  await opening;
  const [card] = byClass(env.root, "concept-check");
  assert.match(byClass(card, "concept-retry-box")[0].textContent, /노트가 바뀌어[\s\S]*새 퀴즈를 받아 주세요/); // 그 카드 안에 안내
  assert.equal(buttons(env.root, "이 질문에 다시 답하기")[0], again);
  assert.notEqual(again.disabled, true);
  assert.equal(again.focused, true);
});


// --- 4차: 구간 칸 → 노트 보기의 그 헤딩, AI 칩 펼침 행 ---

async function openNoteFromCell(cellIndex, sections, headings) {
  const env = await concept(detail({ sections }));
  const cell = byClass(env.root, "concept-strip-cell")[cellIndex];
  cell.listeners.click({}); // 링크 기본 동작(href 이동)은 막지 않는다
  env.location.hash = cell.href;
  env.window.scrollTo = (x, y) => { env.scrolledTo = [x, y]; };
  const proto = Object.getPrototypeOf(env.root);
  const original = proto.querySelectorAll;
  proto.querySelectorAll = function (sel) { return sel === "h1, h2, h3, h4, h5, h6" ? headings : original.call(this, sel); };
  try {
    const routed = env.module("main.js").route();
    env.pending.at(-1).resolve(ok({ id: A, title: "TCP", author: "나", created_at: "2026-12-01T00:00:00.000Z", updated_at: null,
      tags: [], body: "b", body_html: "<p>b</p>", comments: [] }));
    await routed;
  } finally {
    proto.querySelectorAll = original;
  }
  return env;
}

test("이해도 칸을 누르면 노트 보기로 가서 그 구간이 속한 헤딩으로, 헤딩 없는 구간은 노트 맨 위로 스크롤한다", async () => {
  const { Element } = require("./helpers/fake-dom.cjs");
  const sections = [{ index: 0, title: "본문", verdict: null, heading: null }, { index: 1, title: "흐름", verdict: "partial", heading: 1 }];
  let heads = [new Element("h1"), new Element("h2")];
  let env = await openNoteFromCell(1, sections, heads);
  assert.equal(env.root.dataset.view, "detail");
  assert.deepEqual(heads.map((h) => h.scrolledIntoView === true), [false, true]);
  assert.equal(heads[1].tabIndex, -1); // 키보드 사용자도 그 위치에서 이어 읽도록 포커스를 옮긴다
  assert.equal(heads[1].focused, true);

  heads = [new Element("h1"), new Element("h2")];
  env = await openNoteFromCell(0, sections, heads);
  assert.deepEqual(env.scrolledTo, [0, 0]);
  assert.ok(heads.every((h) => !h.scrolledIntoView));
});

test("구간 이동 값은 한 번만 쓰이고 다른 노트나 직접 연 노트 보기에는 영향이 없다", async () => {
  const { Element } = require("./helpers/fake-dom.cjs");
  const heads = [new Element("h1"), new Element("h2")];
  const env = await openNoteFromCell(0, [{ index: 0, title: "흐름", verdict: "partial", heading: 1 }], heads);
  assert.equal(heads[1].scrolledIntoView, true);
  heads[1].scrolledIntoView = false;
  const again = env.module("main.js").route(); // 같은 노트를 다시 그려도 이전 이동을 반복하지 않는다
  env.pending.at(-1).resolve(ok({ id: A, title: "TCP", author: "나", created_at: "2026-12-01T00:00:00.000Z", updated_at: null,
    tags: [], body: "b", body_html: "<p>b</p>", comments: [] }));
  await again;
  assert.equal(heads[1].scrolledIntoView, false);
  const view = env.module("view.js");
  view.rememberNoteHeading(B, 0);
  assert.equal(view.takeNoteHeading(A), undefined); // 다른 노트의 값은 버린다
  assert.equal(view.takeNoteHeading(B), undefined);
});

test("AI 추천 칩을 누르면 그 칩이 있는 줄 바로 아래 전체 폭 행에 이유를 열고 다른 칩은 옮기지 않는다", async () => {
  const env = await concept();
  const [box] = byClass(env.root, "concept-ai");
  const asked = buttons(box, "AI 추천 받기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ items: [{ topic: "흐름 제어", reason: "TCP 다음 단계" }, { topic: "혼잡 제어", reason: "망 상태" },
    { topic: "소켓", reason: "실습" }] }));
  await asked;
  const [list] = byClass(box, "concept-topics");
  const chips = byClass(list, "concept-topic");
  // 가짜 DOM에 없는 Element.after(실제 DOM 표준)를 이 테스트에서만 흉내 낸다.
  Object.getPrototypeOf(list).after ??= function (node) {
    node.remove();
    const p = this.parentElement;
    p.children.splice(p.children.indexOf(this) + 1, 0, node);
    node.parentElement = p;
  };
  // 가짜 배치: 앞 두 칩이 첫 줄, 셋째 칩이 둘째 줄
  chips.forEach((c, i) => { c.offsetTop = i < 2 ? 0 : 40; });
  chips[0].listeners.click();
  assert.equal(chips[0].attrs["aria-expanded"], "true");
  assert.ok(chips[0].className.split(" ").includes("is-selected"));
  assert.equal(chips[1].attrs["aria-expanded"], "false");
  let [panel] = byClass(list, "concept-topic-detail");
  assert.deepEqual(list.children.map((n) => n.textContent), ["흐름 제어", "혼잡 제어", "TCP 다음 단계", "소켓"]); // 첫 줄 끝 다음 새 행
  assert.equal(chips[0].attrs["aria-controls"], panel.id);
  chips[2].listeners.click();
  [panel] = byClass(list, "concept-topic-detail");
  assert.deepEqual(list.children.map((n) => n.textContent), ["흐름 제어", "혼잡 제어", "소켓", "실습"]);
  assert.equal(chips[0].attrs["aria-expanded"], "false");
  assert.ok(!chips[0].className.split(" ").includes("is-selected"));
  chips[2].listeners.click(); // 같은 칩을 다시 누르면 닫힌다
  assert.equal(byClass(list, "concept-topic-detail").length, 0);
  assert.equal(chips[2].attrs["aria-expanded"], "false");
});


test("AI 추천이 모두 이미 노트로 정리된 개념이라 빈 목록이면 '새로 추천할 개념이 없습니다'를 보이고 칩을 만들지 않는다", async () => {
  const env = await concept();
  const [box] = byClass(env.root, "concept-ai");
  const asked = buttons(box, "AI 추천 받기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ items: [] }));
  await asked;
  assert.equal(byClass(box, "concept-topic").length, 0);
  assert.match(byClass(box, "concept-ai-result")[0].textContent, /^새로 추천할 개념이 없습니다/);
});


// --- 7차: 새 퀴즈는 오른쪽 열 위 비모달 팝업 패널(작은 화면은 하단 시트) ---

const panelOf = (env) => byClass(env.root, "concept-quiz-panel")[0];
const session = ok({ post: { id: A, title: "TCP" }, questions: [
  { question: "첫 질문?", quiz_token: "t1", section: { index: 0, total: 2, title: "연결" } },
  { question: "둘째 질문?", quiz_token: "t2", section: { index: 1, total: 2, title: "흐름" } }] });

test("새 퀴즈 받기는 퀴즈 상태 아래가 아니라 라벨이 붙은 대화 패널을 열고 첫 답 입력으로 포커스를 옮긴다", async () => {
  const env = await concept();
  const panel = panelOf(env);
  const [openButton] = buttons(env.root, "새 퀴즈 받기");
  assert.equal(panel.hidden, true);
  assert.equal(panel.attrs.role, "dialog");
  assert.equal(panel.attrs["aria-modal"], undefined); // 오른쪽 열만 덮는 비모달
  const title = all(panel, (n) => n.id === panel.attrs["aria-labelledby"])[0];
  assert.equal(title.textContent, "새 퀴즈");
  assert.equal(openButton.attrs["aria-expanded"], "false");
  assert.equal(openButton.attrs["aria-controls"], panel.id);
  const opened = openButton.listeners.click();
  assert.equal(panel.hidden, false);
  assert.equal(openButton.attrs["aria-expanded"], "true");
  env.pending.at(-1).resolve(session);
  await opened;
  const forms = all(panel, (n) => n.tag === "form");
  assert.equal(forms.length, 2);
  assert.equal(byName(forms[0], "answer").focused, true);
  assert.equal(all(byClass(env.root, "concept-summary")[0], (n) => n.tag === "form").length, 0);
});

test("닫기 버튼과 Esc는 진행 중 새 퀴즈를 닫고 포커스를 새 퀴즈 받기로 돌린다", async () => {
  for (const how of ["button", "escape"]) {
    const env = await concept();
    const panel = panelOf(env);
    const [openButton] = buttons(env.root, "새 퀴즈 받기");
    const opened = openButton.listeners.click();
    env.pending.at(-1).resolve(session);
    await opened;
    openButton.focused = false;
    if (how === "button") {
      const [close] = all(panel, (n) => n.tag === "button" && n.attrs["aria-label"] === "새 퀴즈 닫기");
      close.listeners.click();
    } else {
      panel.listeners.keydown({ key: "Enter", preventDefault() {} });
      assert.equal(panel.hidden, false); // 다른 키는 닫지 않는다
      panel.listeners.keydown({ key: "Escape", preventDefault() {} });
    }
    assert.equal(panel.hidden, true);
    assert.equal(all(panel, (n) => n.tag === "form").length, 0);
    assert.equal(openButton.attrs["aria-expanded"], "false");
    assert.equal(openButton.focused, true);
  }
});

test("퀴즈를 만드는 중에 닫으면 늦은 응답이 패널을 다시 열지 않고 새 퀴즈 받기를 바로 다시 쓸 수 있다", async () => {
  const env = await concept();
  const panel = panelOf(env);
  const [openButton] = buttons(env.root, "새 퀴즈 받기");
  const opened = openButton.listeners.click();
  const late = env.pending.at(-1);
  panel.listeners.keydown({ key: "Escape", preventDefault() {} });
  assert.notEqual(openButton.disabled, true);
  assert.equal(openButton.focused, true);
  const again = openButton.listeners.click();
  const fresh = env.pending.at(-1);
  assert.notEqual(fresh, late);
  late.resolve(ok({ post: { id: A, title: "TCP" }, question: "늦은 질문?", quiz_token: "old" }));
  await opened;
  assert.doesNotMatch(panel.textContent, /늦은 질문/);
  fresh.resolve(session);
  await again;
  assert.equal(panel.hidden, false);
  assert.match(panel.textContent, /첫 질문\?/);
  assert.notEqual(openButton.disabled, true); // 늦은 요청의 마무리가 새 요청 상태를 풀지 않는다
});

test("이 질문에 다시 답하기는 팝업도 퀴즈 상태도 아닌 그 질문 카드 안에서 연다", async () => {
  const same = { id: "k0", question: "q?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true };
  const env = await concept(detail({ checks: [same] }));
  const opening = buttons(env.root, "이 질문에 다시 답하기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "q?", quiz_token: "r" }));
  await opening;
  assert.equal(panelOf(env).hidden, true);
  assert.equal(all(byClass(env.root, "concept-summary")[0], (n) => n.tag === "form").length, 0);
  assert.equal(byClass(env.root, "guide-quiz").length, 0); // 퀴즈 상태의 재응답 상자는 없다
  assert.equal(all(byClass(env.root, "concept-check")[0], (n) => n.tag === "form").length, 1);
});

test("10차: 새 퀴즈 질문 블록은 'AI 퀴즈' 제목 옆 오른쪽에 구간을 두고 안내 문구를 빼며 가이드 퀴즈는 그대로다", async () => {
  const env = await concept();
  const panel = panelOf(env);
  const opened = buttons(env.root, "새 퀴즈 받기")[0].listeners.click();
  env.pending.at(-1).resolve(session);
  await opened;
  const parts = byClass(panel, "guide-quiz-part");
  assert.equal(parts.length, 2);
  const [head] = byClass(parts[1], "guide-quiz-head");
  assert.equal(byClass(head, "guide-quiz-title")[0].textContent, "AI 퀴즈");
  assert.equal(byClass(head, "guide-quiz-section")[0].textContent, "구간 2/2 · 흐름");
  const t = texts(panel);
  assert.doesNotMatch(t, /이 질문에 대한 판단만 기록됩니다/);
  assert.doesNotMatch(t, /AI가 이 노트에서 만든 질문/);
  // 제목 → 질문 → 내 답 순서로 대칭
  const order = all(parts[1], (n) => ["guide-quiz-head", "guide-question"].includes(n.className) || n.tag === "label").map((n) => n.className || n.tag);
  assert.deepEqual(order, ["guide-quiz-head", "guide-question", "label"]);
});


// --- 11차: 띠 툴팁·오른쪽 열 높이 변수·제출한 질문 숨김·카드 안 재응답 보존 ---

test("이해도 띠는 한 줄 가로 스크롤이고 툴팁은 스크롤 영역 밖 하나의 요소로 호버·포커스한 칸을 따라간다", async () => {
  const env = await concept(detail({ sections: Array.from({ length: 12 }, (_, i) => ({ index: i, title: `장 ${i}`, verdict: null, heading: i })) }));
  const [box] = byClass(env.root, "concept-understanding");
  const [strip] = byClass(box, "concept-strip");
  const [tip] = byClass(box, "concept-strip-tip");
  assert.ok(tip && !all(strip, (n) => n === tip).length); // 스크롤 영역(overflow) 밖이라 잘리지 않는다
  assert.equal(tip.attrs["aria-hidden"], "true"); // 칸의 숨김 글자가 이미 이름을 준다
  assert.equal(tip.hidden, true);
  const cells = byClass(strip, "concept-strip-cell");
  const calls = [];
  cells[11].scrollIntoView = (opts) => calls.push(opts);
  cells[11].listeners.focus();
  assert.equal(tip.hidden, false);
  assert.equal(tip.textContent, "12. 장 11 · 미확인");
  assert.equal(JSON.stringify(calls), JSON.stringify([{ inline: "nearest", block: "nearest" }])); // 키보드 포커스한 칸을 띠 안에서 보이게(다른 vm 영역 객체라 JSON 비교)
  strip.listeners.scroll(); // 포커스로 띠가 스크롤되며 뒤따르는 scroll 이벤트가 툴팁을 숨기면 안 된다(브라우저 실측 결함)
  assert.equal(tip.hidden, false);
  cells[11].listeners.blur();
  assert.equal(tip.hidden, true);
  cells[2].listeners.mouseenter();
  assert.equal(tip.textContent, "3. 장 2 · 미확인");
  cells[2].listeners.mouseleave();
  assert.equal(tip.hidden, true);
  assert.equal(cells[2].href, `#/posts/${A}`); // 클릭 이동은 그대로
});

test("넓은 화면 오른쪽 열을 함께 고정하도록 이해도 요약 높이를 CSS 변수로 알린다", async () => {
  let observed;
  class RO { constructor(cb) { this.cb = cb; } observe(node) { observed = { node, cb: this.cb }; } disconnect() {} }
  const env = await setup(`#/assistant/concepts/${A}`, { ResizeObserver: RO });
  env.pending[0].resolve(ok(detail()));
  await tick(); await tick();
  const [layout] = byClass(env.root, "concept-layout");
  assert.ok(observed.node.className.split(" ").includes("concept-understanding"));
  observed.node.offsetHeight = 118;
  observed.cb();
  assert.equal(layout.style.vars["--concept-understanding-h"], "118px");
});

async function openSession(env) {
  const opened = buttons(env.root, "새 퀴즈 받기")[0].listeners.click();
  env.pending.at(-1).resolve(session);
  await opened;
  return byClass(panelOf(env), "guide-quiz-part");
}
async function submitPart(env, part, answer, reply, reload) {
  const form = all(part, (n) => n.tag === "form")[0];
  byName(form, "answer").value = answer;
  const sent = form.listeners.submit(submitEvent);
  env.pending.at(-1).resolve(reply);
  await tick();
  if (reload) env.pending.at(-1).resolve(reload);
  await sent;
  return form;
}

test("새 퀴즈에서 판단까지 받은 질문 블록은 숨기고 다음 질문으로, 모두 제출하면 완료 안내로 포커스를 옮긴다", async () => {
  const env = await concept();
  const panel = panelOf(env);
  const parts = await openSession(env);
  const progress = byClass(panel, "guide-quiz-progress")[0];
  assert.equal(progress.textContent, "이번 세션 확인 0/2개");
  await submitPart(env, parts[0], "첫 답", judged("partial"), ok(afterCheck("첫 질문?", "partial", "review")));
  assert.equal(parts[0].hidden, true);
  assert.equal(parts[1].hidden, undefined);
  assert.equal(byName(parts[1], "answer").focused, true);
  assert.equal(progress.textContent, "이번 세션 확인 1/2개");
  await submitPart(env, parts[1], "둘째 답", judged("understood"), ok(afterCheck("둘째 질문?", "understood", "checked")));
  assert.equal(parts[1].hidden, true);
  const [done] = byClass(panel, "guide-quiz-done");
  assert.equal(done.textContent, "모든 질문을 제출했습니다. 결과는 질문별 확인 기록에서 볼 수 있습니다.");
  assert.equal(done.focused, true);
  assert.equal(done.tabIndex, -1);
  assert.equal(progress.textContent, "이번 세션 확인 2/2개");
});

test("새 퀴즈 제출이 판단 실패·409면 질문 블록을 숨기지 않고 답을 남긴다", async () => {
  const env = await concept();
  const parts = await openSession(env);
  let form = await submitPart(env, parts[0], "남길 답", ok({ error: { message: "AI 퀴즈·판단을 지금 만들 수 없습니다." } }, 503));
  assert.notEqual(parts[0].hidden, true);
  assert.equal(byName(form, "answer").value, "남길 답");
  form = await submitPart(env, parts[1], "충돌 답", ok({ error: { message: "노트가 바뀌었습니다. 퀴즈를 다시 받아 주세요." } }, 409));
  assert.notEqual(parts[1].hidden, true);
  assert.equal(byName(form, "answer").value, "충돌 답");
  assert.equal(byClass(panelOf(env), "guide-quiz-done").length, 0);
});

test("가이드 메인 퀴즈 세션(compact 아님)은 제출한 질문을 숨기지 않는다", async () => {
  const env = await concept();
  const guide = env.module("guide.js");
  const { Element } = require("./helpers/fake-dom.cjs");
  const box = new Element("div");
  env.root.append(box);
  guide.showQuizSession(box, { post: { id: A, title: "TCP" }, questions: [
    { question: "q1", quiz_token: "t1", section: { index: 0, total: 2, title: "a" } },
    { question: "q2", quiz_token: "t2", section: { index: 1, total: 2, title: "b" } }] }, async () => {}, () => {});
  const parts = byClass(box, "guide-quiz-part");
  await submitPart(env, parts[0], "x", judged("partial"));
  assert.notEqual(parts[0].hidden, true);
  assert.match(texts(box), /이번 세션 확인 1\/2개 · 나머지 구간은 아직 확인하지 않았습니다/);
});

test("카드 안 재응답 상자는 다른 제출로 화면을 다시 그려도 입력 중인 답과 함께 남는다", async () => {
  const same = { id: "k0", question: "흐름?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>",
    created_at: "2026-12-12T00:00:00.000Z", same_version: true, section: { index: 1, total: 2, title: "흐름" } };
  const env = await concept(detail({ checks: [same] }));
  const opening = buttons(env.root, "이 질문에 다시 답하기")[0].listeners.click();
  env.pending.at(-1).resolve(ok({ post: { id: A, title: "TCP" }, question: "흐름?", quiz_token: "r", section: same.section }));
  await opening;
  const answer = byName(byClass(env.root, "concept-retry-box")[0], "answer");
  answer.value = "쓰는 중";
  // 새 퀴즈 패널에서 다른 질문을 제출해 재조회(drawAll)가 일어난다. 같은 질문 카드는 최신 데이터로 다시 그려진다.
  const parts = await openSession(env);
  const newer = { ...same, id: "k1", created_at: "2026-12-13T00:00:00.000Z" };
  await submitPart(env, parts[0], "다른 답", judged("partial"), ok(detail({ checks: [newer], questions: [{ ...newer, attempts: [same] }] })));
  const [card] = byClass(env.root, "concept-check");
  const [box] = byClass(card, "concept-retry-box");
  assert.ok(box);
  assert.equal(byName(box, "answer"), answer);
  assert.equal(answer.value, "쓰는 중");
  // 상자는 닫기 버튼으로 접을 수 있고 다시 그려도 되살아나지 않는다.
  buttons(box, "다시 답하기 닫기")[0].listeners.click();
  assert.equal(byClass(env.root, "concept-retry-box").length, 0);
  assert.equal(buttons(env.root, "이 질문에 다시 답하기")[0].focused, true);
});
