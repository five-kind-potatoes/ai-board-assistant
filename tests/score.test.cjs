// 학습 점수(2026-12-15 사용자 확정) 화면: 노트마다 100점 만점 점수(정수 반올림)를 상태 라벨과 따로 보이고,
// 가이드 링은 기존 '최근 퀴즈 이해함 노트 비율' 의미를 그대로 둔다. 개념 상세는 노트 점수와 구간 점수를 보인다.
// 실행: node --experimental-vm-modules --test tests/score.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const id = (c) => c.repeat(24);
const row = (c, title, status, score) => ({ id: id(c), title, status, score, last_checked_at: null, updated_after_check: false, quiz_available: true });
const notes = [row("a", "TCP", "review", 45), row("b", "소켓", "unchecked", 50), row("c", "긴 노트", "checked", 52.5)];
const profile = ok({ goal: "interview", interests: [{ name: "네트워크", keywords: [] }] });

async function guide(data) {
  const env = await setup("#/assistant");
  env.pending[0].resolve(ok({ goal: "interview", notes: data }));
  env.pending[1].resolve(ok({ links: [], min_score: 0.8 }));
  env.pending[2].resolve(profile);
  await tick(); await tick();
  return env;
}

test("가이드: 다음 학습·그래프 노드에 학습 점수(정수 반올림)를 상태와 따로 보인다", async () => {
  const env = await guide(notes);
  assert.match(byClass(env.root, "guide-next-state")[0].textContent, /^다시 볼 것 · 학습 점수 45점$/);
  const nodes = byClass(env.root, "guide-map-node");
  assert.deepEqual(nodes.map((n) => byClass(n, "guide-node-score")[0].textContent), ["45점", "50점", "53점"]); // 52.5 → 53
  assert.deepEqual(nodes.map((n) => byClass(n, "label")[0].textContent), ["TCP", "소켓", "긴 노트"]); // 제목과 점수는 다른 줄
  assert.match(nodes[0].getAttribute("aria-label"), /TCP, 다시 볼 것, 학습 점수 45점/);
  assert.equal(byClass(env.root, "guide-map-order")[0].textContent, "점수 낮은 순");
  // 링은 2026-12-15 후속 요청으로 점수 평균 온도가 되었다(tests/temperature.test.cjs)
});

test("가이드: 다음 학습은 상태와 무관하게 점수가 가장 낮은(서버 순서 첫) 노트다", async () => {
  const env = await guide([row("a", "TCP", "checked", 40), row("b", "소켓", "unchecked", 50)]);
  assert.match(byClass(env.root, "guide-next")[0].textContent, /TCP[\s\S]*최근 퀴즈 이해함 · 학습 점수 40점/);
});

test("가이드: 그래프 밖 나머지 노트 목록도 점수를 보인다", async () => {
  const many = ["d", "e", "f", "g", "h", "i"].map((c, i) => row(c, `노트 ${c}`, "unchecked", 50 + i));
  const env = await guide(many);
  const rows = byClass(env.root, "guide-note-meta");
  assert.deepEqual(rows.map((r) => r.textContent), ["미확인 · 학습 점수 55점"]);
});

test("가이드: 관심사 카드의 다음에 볼 노트에도 점수를 보인다", async () => {
  const env = await guide(notes);
  const direction = env.pending.at(-1);
  assert.equal(direction.url, "/api/study/direction");
  const review = [{ id: id("a"), title: "TCP", status: "review", score: 45, updated_after_check: false, match: [{ term: "네트워크", by: "tag" }] }];
  direction.resolve(ok({ goal: "interview", unmatched_count: 0, new_topics: [], interests: [{ name: "네트워크", terms: ["네트워크"],
    uncovered_terms: [], status_counts: { review: 1, unchecked: 0, checked: 0 }, notes: review, review }] }));
  await tick();
  const [list] = byClass(env.root, "interest-note-list");
  assert.deepEqual(byClass(list, "guide-note-score").map((n) => n.textContent), ["45점"]);
});

const S = (index, title, verdict, score) => ({ index, title, verdict, heading: index, score });
const detail = (over = {}) => ({
  goal: "interview", checks: [], related: [], neighbors: [], links_available: true,
  concept: { id: id("a"), title: "TCP", tags: [], status: "review", last_checked_at: null, updated_after_check: false, quiz_available: true, score: 52.5 },
  sections: [S(0, "연결", "partial", 55), S(1, "흐름", null, 50)],
  score: { value: 52.5, checked: 1, total: 2 },
  questions: [{ id: "k1", question: "연결?", answer: "a", verdict: "partial", feedback_html: "<p>f</p>", created_at: "2026-12-12T00:00:00.000Z",
    same_version: true, section: { index: 0, total: 2, title: "연결" } },
  { id: "k2", question: "순서?", answer: "b", verdict: "understood", feedback_html: "<p>f</p>", created_at: "2026-12-11T00:00:00.000Z",
    same_version: true, section: { index: 0, total: 2, title: "연결" } }],
  ...over,
});

async function concept(data) {
  const env = await setup(`#/assistant/concepts/${id("a")}`);
  env.pending[0].resolve(ok(data));
  await tick(); await tick();
  return env;
}

test("개념 상세: 노트 점수 x / 100(정수 반올림)과 구간별 점수를 보이고 질문별 최신 기록 수만 센다", async () => {
  const env = await concept(detail());
  const [summary] = byClass(env.root, "concept-summary");
  assert.equal(byClass(summary, "concept-score")[0].textContent, "점수 53 / 100");
  assert.match(byClass(summary, "concept-score-line")[0].textContent, /^구간 1\/2 확인/);
  const blocks = byClass(env.root, "concept-section-block");
  assert.deepEqual(blocks.map((b) => byClass(b, "concept-section-score")[0].textContent), ["55점", "50점"]);
  assert.deepEqual(blocks.map((b) => byClass(b, "concept-section-count")[0].textContent), ["질문 2개", "기록 없음"]);
  const fresh = await concept(detail({ sections: [S(0, "연결", null, 50)], score: { value: 50, checked: 0, total: 1 }, questions: [] }));
  assert.equal(byClass(fresh.root, "concept-score")[0].textContent, "점수 50 / 100"); // 확인 전에도 시작 점수 50
});

test("개념 상세: 기록 카드는 질문별 최신 답 하나만 보이고 이전 시도 묶음을 만들지 않는다", async () => {
  const env = await concept(detail());
  byClass(env.root, "concept-section-block")[0].listeners.click();
  const cards = byClass(env.root, "concept-check");
  assert.equal(cards.length, 2);
  assert.equal(byClass(env.root, "concept-attempts").length, 0);
  assert.ok(all(env.root, (n) => n.tag === "summary").every((s) => !/이전 시도/.test(s.textContent)));
});
