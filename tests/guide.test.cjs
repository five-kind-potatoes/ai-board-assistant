// 학습 가이드의 관심사별 학습 방향 카드. 퀴즈는 개념 상세(tests/concept.test.cjs), 노트 질문은 #/ask(tests/ask.test.cjs)에서 한다.
// 실행: node --experimental-vm-modules --test tests/guide.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const A = "a".repeat(24);
const B = "b".repeat(24);
const C = "c".repeat(24);
const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const links = (root) => all(root, (n) => n.tag === "a");
const status = (goal) => ({ goal, notes: [
  { id: A, title: "TCP", status: "review", last_checked_at: "2026-12-10T00:00:00.000Z", updated_after_check: true, quiz_available: true, score: 45 },
  { id: B, title: "소켓", status: "unchecked", last_checked_at: null, updated_after_check: false, quiz_available: true, score: 50 },
  { id: C, title: "긴 노트", status: "checked", last_checked_at: "2026-12-09T00:00:00.000Z", updated_after_check: false, quiz_available: false, score: 60 },
] });
const profile = { goal: "interview", interests: [{ name: "네트워크", keywords: ["Network", "QUIC"] },
  { name: "AI", keywords: [] }, { name: "운영체제", keywords: [] }] };
// 관심사 기준 전체 방향(3차 B 개정) 응답: 직접 일치(tag·title) → 유사 일치(similar, matched) → 없음(uncovered_terms).
const direction = { goal: "interview", unmatched_count: 2, new_topics: [
  { interest: "네트워크", topic: "[흐름 제어](#/posts/x)", reason: "TCP 다음 단계" },
  { interest: "운영체제", topic: "가상 메모리", reason: "프로세스와 함께" }],
  interests: [
    { name: "네트워크", terms: ["네트워크", "Network", "QUIC"], uncovered_terms: ["QUIC"],
      status_counts: { review: 1, unchecked: 1, checked: 1 },
      notes: [
        { id: A, title: "TCP", status: "review", score: 45, updated_after_check: true, match: [{ term: "네트워크", by: "tag" }] },
        { id: B, title: "소켓", status: "unchecked", score: 50, updated_after_check: false,
          match: [{ term: "Network", by: "similar", matched: "네트워킹" }] },
        { id: C, title: "긴 노트", status: "checked", score: 60, updated_after_check: false, match: [{ term: "네트워크", by: "title" }] }],
      review: [
        { id: A, title: "TCP", status: "review", score: 45, updated_after_check: true, match: [{ term: "네트워크", by: "tag" }] },
        { id: B, title: "소켓", status: "unchecked", score: 50, updated_after_check: false,
          match: [{ term: "Network", by: "similar", matched: "네트워킹" }] }] },
    { name: "AI", terms: ["AI"], uncovered_terms: [], status_counts: { review: 0, unchecked: 0, checked: 1 },
      notes: [{ id: C, title: "긴 노트", status: "checked", score: 60, updated_after_check: false,
        match: [{ term: "AI", by: "similar", matched: "LLM" }] }],
      review: [{ id: C, title: "긴 노트", status: "checked", score: 60, updated_after_check: false, match: [{ term: "AI", by: "similar", matched: "LLM" }] }] },
    { name: "운영체제", terms: ["운영체제"], uncovered_terms: ["운영체제"], status_counts: { review: 0, unchecked: 0, checked: 0 },
      notes: [], review: [] }] };

async function guide(goal = "interview", data = status(goal), env) {
  env ??= await setup("#/assistant");
  const [s, l, p] = env.pending.slice(-3);
  assert.equal(s.url, "/api/study/status");
  assert.equal(l.url, "/api/graph/links");
  assert.equal(p.url, "/api/study/profile");
  s.resolve(ok(data));
  l.resolve(ok({ links: [], min_score: 0.8 }));
  p.resolve(ok(profile));
  await tick(); await tick();
  return env;
}

async function withDirection(data = direction) {
  const env = await guide("interview");
  assert.equal(env.pending.at(-1).url, "/api/study/direction");
  env.pending.at(-1).resolve(ok(data));
  await tick();
  return env;
}

const section = (root) => byClass(root, "guide-direction")[0];
const cards = (root) => byClass(section(root), "interest-card");
const chip = (card, term) => byClass(card, "guide-term").find((c) => c.children.some((n) => n._text === term));

test("G29 관심사마다 카드 하나: 이름·노트 수·학습 점수 평균 온도를 헤더 한 줄에 둔다", async () => {
  const env = await withDirection();
  assert.deepEqual(cards(env.root).map((c) => all(c, (n) => n.tag === "h3")[0].textContent), ["네트워크", "AI", "운영체제"]);
  const [net, , os] = cards(env.root);
  const head = byClass(net, "interest-card-head")[0];
  assert.match(head.textContent, /노트 3개/);
  const dots = byClass(head, "interest-card-status")[0];
  assert.equal(dots.getAttribute("role"), "img");
  assert.equal(dots.getAttribute("aria-label"), "노트 3개 학습 점수 평균 52점"); // (45+50+60)/3 = 51.67, 온도 표현(tests/temperature.test.cjs)
  assert.equal(byClass(dots, "guide-temp-mark").length, 1);
  assert.match(byClass(os, "interest-card-head")[0].textContent, /노트 0개/);
  // 카드 머리에 <header>를 쓰면 사이트 전역 고정 헤더 규칙(header { position: fixed })이 붙어 화면 맨 위를 덮는다(브라우저 확인에서 발견).
  assert.equal(all(section(env.root), (n) => n.tag === "header").length, 0);
  assert.doesNotMatch(section(env.root).textContent, /%|충분|부족/);
});

test("G29 용어 칩은 직접●·유사◐·없음○을 구분하고, 유사 칩은 실제로 맞은 단어를 툴팁과 읽기 글자로 보인다", async () => {
  const env = await withDirection();
  const [net, ai, os] = cards(env.root);
  const states = (card) => byClass(card, "guide-term").map((c) => [c.children.find((n) => n.className === "guide-term-mark").textContent,
    c.className.split(" ").find((k) => k.startsWith("is-"))]);
  assert.deepEqual(states(net), [["●", "is-direct"], ["◐", "is-similar"], ["○", "is-none"]]);
  assert.match(chip(net, "Network").title, /유사: 네트워킹/);
  assert.match(byClass(chip(net, "Network"), "sr-only")[0].textContent, /유사 일치: 네트워킹/);
  assert.match(byClass(chip(net, "QUIC"), "sr-only")[0].textContent, /노트 없음/);
  assert.equal(byClass(chip(net, "네트워크"), "guide-term-mark")[0].getAttribute("aria-hidden"), "true");
  assert.deepEqual(states(ai), [["◐", "is-similar"]]); // AI↔LLM 태그가 있으면 '노트 없음'이 아니다
  assert.match(chip(ai, "AI").title, /유사: LLM/);
  assert.deepEqual(states(os), [["○", "is-none"]]);
});

test("G29 다음에 볼 노트는 최대 3개 개념 상세 링크(온도 점)이고, 매칭된 노트 전체는 접혀 있다", async () => {
  const env = await withDirection();
  const [net, ai, os] = cards(env.root);
  const next = byClass(net, "interest-next")[0];
  assert.match(next.textContent, /다음에 볼 노트/);
  assert.deepEqual(links(next).map((a) => a.href), [A, B].map((id) => `#/assistant/concepts/${id}`));
  assert.deepEqual(all(next, (n) => n.tag === "li").map((li) => byClass(li, "guide-temp-mark").length), [1, 1]);
  assert.match(next.textContent, /TCP[\s\S]*다시 볼 것[\s\S]*확인 후 수정됨[\s\S]*소켓[\s\S]*미확인/);
  assert.match(byClass(ai, "interest-next")[0].textContent, /긴 노트[\s\S]*최근 퀴즈 이해함/); // 학습 점수 순 상위는 상태로 거르지 않는다
  assert.match(byClass(os, "interest-next")[0].textContent, /매칭된 노트 없음/);
  const matched = all(net, (n) => n.tag === "details" && byClass(n, "interest-matched").length)[0];
  assert.ok(matched && !matched.open);
  assert.match(all(matched, (n) => n.tag === "summary")[0].textContent, /매칭된 노트 3개/);
  assert.equal(links(matched).length, 3);
  assert.match(matched.textContent, /태그 일치: 네트워크[\s\S]*유사 일치: Network ≈ 네트워킹[\s\S]*제목 포함: 네트워크/);
  assert.equal(all(os, (n) => n.tag === "details" && byClass(n, "interest-matched").length).length, 0);
});

test("G29 AI 제안은 카드 안 구분된 행의 링크 없는 칩이고, 이유는 펼침·툴팁으로만 보인다", async () => {
  const env = await withDirection();
  const [net, ai, os] = cards(env.root);
  const [row] = byClass(net, "interest-card-ai");
  assert.match(byClass(row, "assistant-label")[0].textContent, /AI 제안 · 노트 내용 아님/);
  const [topic] = byClass(row, "guide-ai-topic");
  assert.equal(topic.tag, "details");
  const summary = all(topic, (n) => n.tag === "summary")[0];
  assert.equal(summary.textContent, "[흐름 제어](#/posts/x)");
  assert.equal(summary.title, "TCP 다음 단계");
  assert.match(topic.textContent, /TCP 다음 단계/);
  assert.equal(links(row).length, 0);
  assert.equal(byClass(row, "markdown").length, 0);
  assert.ok(!byClass(net, "interest-next")[0].children.includes(row)); // 노트 링크와 다른 영역
  assert.equal(byClass(ai, "interest-card-ai").length, 0);
  assert.match(byClass(os, "interest-card-ai")[0].textContent, /가상 메모리/);
  assert.equal(byClass(env.root, "guide-direction-ai").length, 0); // 섹션 끝 큰 AI 상자는 없앴다
});

test("G29 긴 안내문 대신 섹션 하단 한 줄 각주에 기호 뜻·판단 범위·관심사 밖 노트 수를 둔다", async () => {
  const env = await withDirection();
  const notes = byClass(section(env.root), "guide-direction-note");
  assert.equal(notes.length, 1);
  assert.match(notes[0].textContent, /● 직접 일치[\s\S]*◐ 유사 일치[\s\S]*○ 노트 없음[\s\S]*학습 점수 온도[\s\S]*관심사 밖 노트 2개/);
  assert.equal(section(env.root).children.at(-1), notes[0]);
});

test("유사 매칭·AI 제안 실패는 상태 문구로 알리고 카드와 그래프는 그대로 둔다", async () => {
  const env = await withDirection({ ...direction, new_topics: [], topics_error: "AI 새 주제 제안을 지금 만들 수 없습니다.",
    similar_error: "유사 매칭을 지금 할 수 없어 태그·제목 직접 일치만 보입니다." });
  assert.equal(cards(env.root).length, 3);
  const statuses = all(section(env.root), (n) => n.role === "status").map((n) => n.textContent);
  assert.ok(statuses.some((t) => /유사 매칭을 지금 할 수 없어/.test(t)));
  assert.ok(statuses.some((t) => /AI 새 주제 제안을 지금 만들 수 없습니다/.test(t)));
  assert.equal(byClass(env.root, "interest-card-ai").length, 0);
  assert.equal(byClass(env.root, "guide-map-node").length, 3);
});

test("관심사가 없으면 설정 링크를 보이고, 요청 실패에도 노트 그래프는 남는다", async () => {
  const empty = await withDirection({ goal: "interview", interests: [], unmatched_count: 3, new_topics: [] });
  assert.match(section(empty.root).textContent, /학습 설정에서 관심사를 직접 작성하세요/);
  assert.ok(links(section(empty.root)).some((a) => a.href === "#/settings"));
  assert.equal(cards(empty.root).length, 0);

  const down = await guide("interview");
  down.pending.at(-1).resolve(ok({ error: { message: "서버 오류" } }, 500));
  await tick();
  assert.match(section(down.root).textContent, /서버 오류/);
  assert.equal(byClass(down.root, "guide-map-node").length, 3);
});

test("가이드 화면에는 더 이상 노트 질문 폼이 없다(#/ask로 옮김)", async () => {
  const env = await withDirection();
  assert.equal(all(env.root, (n) => n.tag === "form").length, 0);
  assert.equal(byClass(env.root, "guide-ask-details").length, 0);
  assert.doesNotMatch(env.root.textContent, /내 노트에 질문하기/);
});

test("노트가 없으면 빈 노트 안내를 보인다", async () => {
  const env = await guide("interview", { goal: "interview", notes: [] });
  assert.equal(byClass(env.root, "guide-note-row").length, 0);
  assert.match(texts(env.root), /아직 노트가 없습니다/);
});
