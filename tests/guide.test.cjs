// 학습 가이드 화면(#/assistant, 3차 A): 목적 표시(설정은 #/settings) → 이해도 그래프(홈형 연결·배치, 확대·이동, 노드 = 개념 상세 링크)
// → 전체 방향 제안(2차, 근거 노트 상태와 AI 추론 구분) → 보조 영역의 RAG 질문. 퀴즈는 개념 상세(tests/concept.test.cjs)에서 한다.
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
const noLinks = ok({ links: [], min_score: 0.8 });

const nodes = (root) => byClass(root, "understanding-node");
const node = (root, id) => nodes(root).find((n) => n.dataset.postId === id);
const viewport = (root) => byClass(root, "guide-graph")[0];
const control = (root, name) => all(root, (n) => n.tag === "button" && n.getAttribute("aria-label") === name)[0];
const px = (v) => Number(String(v).replace("px", ""));
const place = (a) => [px(a.parentElement.style.left), px(a.parentElement.style.top)];
// 가짜 그래프 영역은 600×400(왼쪽 위 0,0)이고 원점(이동 0)은 그 가운데에 그린다.
const offsets = (root) => nodes(root).map((a) => { const [x, y] = place(a); return [x - 300, y - 200]; });

// 상태와 연결을 함께 받고(연결 실패는 선 없이), 목적이 있으면 방향 제안 요청이 이어진다(응답은 각 테스트가 정한다).
async function guide(goal = "interview", data = status(goal), linkReply = noLinks, env) {
  env ??= await setup("#/assistant");
  const [s, l] = env.pending.slice(-2);
  assert.equal(s.url, "/api/study/status");
  assert.equal(l.url, "/api/graph/links");
  s.resolve(ok(data));
  l.resolve(linkReply);
  await tick(); await tick();
  return env;
}

test("목적은 표시만 하고 변경은 설정 화면으로 보내며, 상태 기준을 설명한다", async () => {
  const env = await guide("interview");
  const text = texts(env.root);
  assert.match(text, /학습 가이드/);
  assert.match(text, /작성 = 이해할 범위/);
  assert.match(text, /노트 전체 숙달 아님/);
  assert.doesNotMatch(text, /일반 설명/);
  const [line] = byClass(env.root, "guide-goal-line");
  assert.match(line.textContent, /학습 목적: 기술 면접/);
  assert.equal(links(line)[0].href, "#/settings");
  assert.equal(all(env.root, (n) => n.tag === "button" && n.getAttribute("aria-pressed") !== null).length, 0); // 목적 pill 없음

  const none = await guide(null);
  assert.equal(none.pending[2].url, "/api/study/direction"); // 관심사 방향은 목적 없이도 받는다
  assert.match(byClass(none.root, "guide-goal-line")[0].textContent, /설정되지 않았습니다/);
});

test("G27 노드는 개념 상세 링크이고 Tab 순서 = 복습 추천 순, 접근성 이름에 제목·상태, 인라인 퀴즈 없음", async () => {
  const env = await guide("interview", status("interview"), ok({ links: [{ source: A, target: B, score: 0.9 }], min_score: 0.8 }));
  assert.deepEqual(nodes(env.root).map((n) => n.dataset.postId), [A, B, C]);
  assert.ok(nodes(env.root).every((n) => n.tag === "a" && (n.className || "").split(" ").includes("node")));
  assert.deepEqual(nodes(env.root).map((n) => n.href), [A, B, C].map((id) => `#/assistant/concepts/${id}`));
  assert.deepEqual(nodes(env.root).map((n) => n.getAttribute("aria-label")),
    ["TCP, 다시 볼 것, 확인 후 수정됨", "소켓, 미확인", "긴 노트, 최근 퀴즈 이해함"]);
  assert.deepEqual(nodes(env.root).map((n) => n.className.match(/status-(\w+)/)[1]), ["review", "unchecked", "checked"]);
  assert.match(node(env.root, A).textContent, /TCP[\s\S]*다시 볼 것/);
  assert.equal(all(env.root, (n) => n.tag === "line").length, 1);
  assert.equal(all(env.root, (n) => n.tag === "button" && /퀴즈/.test(n.textContent)).length, 0);
  assert.equal(byClass(env.root, "concept-panel").length, 0);
  const [summary] = byClass(env.root, "guide-graph-summary");
  assert.match(summary.textContent, /노트 3개 · 다시 볼 것 1 · 미확인 1 · 최근 퀴즈 이해함 1/);
  assert.match(texts(env.root), /선: AI 추천 연결 \(내용 유사도\)/);
  const [legend] = byClass(env.root, "understanding-legend");
  for (const label of ["미확인", "다시 볼 것", "최근 퀴즈 이해함", "확인 후 수정됨"]) assert.match(legend.textContent, new RegExp(label));
  assert.match(legend.textContent, /숙달·점수가 아닙니다/);
  assert.doesNotMatch(texts(env.root), /%/);
  // 전체 방향은 그래프와 별도 영역, RAG 질문은 접힌 보조 영역이다.
  assert.equal(byClass(env.root, "guide-ask-details")[0].tag, "details");
  assert.ok(!byClass(env.root, "guide-ask-details")[0].open);
});

test("G27 연결 요청이 실패하면 선 없이 노드를 배치하고, 같은 데이터는 같은 위치다", async () => {
  const env = await guide("interview", status("interview"), ok({ error: { message: "RAG 꺼짐" } }, 503));
  assert.equal(all(env.root, (n) => n.tag === "line").length, 0);
  assert.doesNotMatch(texts(env.root), /선: AI 추천 연결/);
  assert.ok(offsets(env.root).flat().every(Number.isFinite));
  const again = await guide("interview", status("interview"), ok({ error: { message: "RAG 꺼짐" } }, 503));
  assert.deepEqual(offsets(again.root), offsets(env.root));
});

test("G28 확대·축소·맞춤 버튼과 휠은 영역 가운데 기준 0.5~3배, 배율 1 미만이면 레이블을 줄인다", async () => {
  const env = await guide("interview", many(30));
  const base = offsets(env.root);
  // 좌표는 0.1px로 반올림되므로 가운데에 아주 가까운 값은 비율 비교에서 뺀다.
  const ratio = () => offsets(env.root).flat().map((v, i) => (Math.abs(base.flat()[i]) > 20 ? v / base.flat()[i] : null)).filter((r) => r !== null);
  assert.match(viewport(env.root).className, /is-compact/); // 30개가 600×400에 맞으려면 1배보다 작다
  control(env.root, "확대").listeners.click();
  assert.ok(ratio().every((r) => Math.abs(r - 1.25) < 0.02), "확대 버튼 1.25배");
  for (let i = 0; i < 20; i++) control(env.root, "확대").listeners.click();
  assert.ok(ratio().every((r) => Math.abs(r - 3) < 0.02), "최대 3배");
  for (let i = 0; i < 20; i++) control(env.root, "축소").listeners.click();
  assert.ok(ratio().every((r) => Math.abs(r - 0.5) < 0.02), "최소 0.5배");
  control(env.root, "맞춤").listeners.click();
  assert.deepEqual(offsets(env.root), base);
  let prevented = false;
  viewport(env.root).listeners.wheel({ deltaY: -300, ctrlKey: false, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.ok(ratio()[0] > 1);
  const small = await guide("interview", status("interview"));
  assert.doesNotMatch(viewport(small.root).className, /is-compact/);
});

test("G28 영역 배경을 끌면 모든 노드가 같이 움직이고, 노드에서 시작한 끌기는 이동하지 않는다", async () => {
  const env = await guide("interview");
  const before = offsets(env.root);
  const vp = viewport(env.root);
  vp.listeners.pointerdown({ clientX: 100, clientY: 100, pointerId: 1, target: vp, button: 0 });
  vp.listeners.pointermove({ clientX: 130, clientY: 90, pointerId: 1 });
  vp.listeners.pointerup({ pointerId: 1 });
  assert.deepEqual(offsets(env.root), before.map(([x, y]) => [x + 30, y - 10]));
  vp.listeners.pointermove({ clientX: 200, clientY: 200, pointerId: 1 }); // 끌기가 끝난 뒤에는 움직이지 않는다
  assert.deepEqual(offsets(env.root), before.map(([x, y]) => [x + 30, y - 10]));
  vp.listeners.pointerdown({ clientX: 0, clientY: 0, pointerId: 2, target: node(env.root, A), button: 0 });
  vp.listeners.pointermove({ clientX: 50, clientY: 50, pointerId: 2 });
  vp.listeners.pointerup({ pointerId: 2 });
  assert.deepEqual(offsets(env.root), before.map(([x, y]) => [x + 30, y - 10]));
});

test("G28 키보드 포커스가 영역 밖 노드에 가면 노드 상자 전체가 보이게 이동한다", async () => {
  const env = await guide("interview", many(30));
  for (let i = 0; i < 10; i++) control(env.root, "확대").listeners.click();
  const box = (a) => { const [x, y] = place(a); return { l: x - 56, r: x + 56, t: y - 8, b: y + 58 }; };
  const outside = nodes(env.root).find((a) => { const b = box(a); return b.l < 0 || b.r > 600 || b.t < 0 || b.b > 400; });
  assert.ok(outside, "3배 확대하면 영역 밖 노드가 있다");
  outside.listeners.focus();
  const b = box(outside);
  assert.ok(b.l >= 0 && b.r <= 600 && b.t >= 0 && b.b <= 400, JSON.stringify(b));
  assert.match(outside.className, /is-revealed/); // 배율 1 미만에서도 포커스 노드는 레이블을 보인다
});

test("G28 그래프 영역이 페이지 안쪽(화면 좌표 ≠ 0)에 있어도 포커스 노드 상자는 영역 안에 들어온다", async () => {
  const env = await setup("#/assistant");
  const [s, l] = env.pending.slice(-2);
  s.resolve(ok(many(30))); l.resolve(noLinks);
  await tick(); await tick();
  // 실제 390px 화면처럼 영역 왼쪽 위가 (16, 338)이면, 그 오프셋을 노드 좌표(영역 기준)와 섞으면 안 된다.
  viewport(env.root).rect = { left: 16, top: 338, right: 616, bottom: 738, width: 600, height: 400 };
  control(env.root, "맞춤").listeners.click();
  for (let i = 0; i < 10; i++) control(env.root, "확대").listeners.click();
  const box = (a) => { const [x, y] = place(a); return { l: x - 56, r: x + 56, t: y - 8, b: y + 58 }; };
  for (const a of nodes(env.root)) {
    a.listeners.focus();
    const b = box(a);
    assert.ok(b.l >= 0 && b.r <= 600 && b.t >= 0 && b.b <= 400, `${a.getAttribute("aria-label")} ${JSON.stringify(b)}`);
    a.listeners.blur();
  }
});

test("G28 영역 크기가 바뀌면(1440→390) 포커스된 노드가 다시 영역 안에 보이게 이동하고, 포커스는 옮기지 않는다", async () => {
  const observers = [];
  const RO = class { constructor(cb) { this.cb = cb; observers.push(this); } observe() {} disconnect() {} };
  const env = await setup("#/assistant", { ResizeObserver: RO });
  const [s, l] = env.pending.slice(-2);
  s.resolve(ok(many(30))); l.resolve(noLinks);
  await tick(); await tick();
  const vp = viewport(env.root);
  vp.rect = { left: 0, top: 0, width: 1000, height: 600 };
  control(env.root, "맞춤").listeners.click();
  for (let i = 0; i < 10; i++) control(env.root, "확대").listeners.click();
  const box = (a) => { const [x, y] = place(a); return { l: x - 56, r: x + 56, t: y - 8, b: y + 58 }; };
  const inside = (b, w, h) => b.l >= 0 && b.r <= w && b.t >= 0 && b.b <= h;
  // 넓은 영역에서 오른쪽 끝 노드에 포커스해 보이게 옮긴 뒤(G28 포커스 노출), 영역을 390px 화면 크기로 줄인다.
  const target = nodes(env.root).sort((a, b) => place(b)[0] - place(a)[0])[0];
  target.listeners.focus();
  target.focus();
  assert.ok(inside(box(target), 1000, 600));
  vp.rect = { left: 16, top: 338, width: 358, height: 506 }; // 390px 화면의 그래프 영역
  observers.forEach((o) => o.cb());
  const b = box(target); // revealOffset 여백 8px까지 들어와야 한다
  assert.ok(b.l >= 8 && b.r <= 350 && b.t >= 8 && b.b <= 498, JSON.stringify(b));
  assert.equal(target.focused, true);
  // 포커스가 빠진 뒤의 크기 변경은 이동(pan)을 바꾸지 않는다.
  target.listeners.blur();
  const before = offsets(env.root);
  observers.forEach((o) => o.cb());
  assert.deepEqual(offsets(env.root), before);
});

test("G28 개념 상세에서 돌아오면 같은 세션 안에서 배율·이동과 마지막 노드 포커스를 복원한다", async () => {
  const env = await guide("interview", many(30));
  control(env.root, "확대").listeners.click();
  const vp = viewport(env.root);
  vp.listeners.pointerdown({ clientX: 0, clientY: 0, pointerId: 1, target: vp, button: 0 });
  vp.listeners.pointermove({ clientX: 40, clientY: 20, pointerId: 1 });
  vp.listeners.pointerup({ pointerId: 1 });
  const before = offsets(env.root);
  const target = nodes(env.root)[4];
  target.listeners.click();
  env.location.hash = target.href;
  env.module("main.js").route();
  await tick();
  assert.equal(env.pending.at(-1).url, `/api/study/concepts/${target.dataset.postId}`);
  env.location.hash = "#/assistant";
  env.module("main.js").route();
  await tick();
  await guide("interview", many(30), noLinks, env);
  assert.deepEqual(offsets(env.root), before);
  assert.equal(node(env.root, target.dataset.postId).focused, true);
});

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

test("G29 관심사가 없으면 학습 설정 링크만, AI 실패·요청 실패에도 그래프와 결정적 분석은 그대로다", async () => {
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
  assert.equal(nodes(failed.root).length, 3);

  const down = await guide("interview");
  down.pending[2].resolve(ok({ error: { message: "서버 오류" } }, 500));
  await tick();
  assert.match(section(down.root).textContent, /서버 오류/);
  assert.equal(nodes(down.root).length, 3);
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

test("노트가 없으면 빈 그래프 안내를 보인다", async () => {
  const env = await guide("interview", { goal: "interview", notes: [] });
  assert.equal(nodes(env.root).length, 0);
  assert.match(texts(env.root), /아직 노트가 없습니다/);
});
