// Notebook 목록(#/list) 의미 검색(2026-12-16 요청 1)과 Page Flags pill(요청 2).
// 의미 검색은 기존 RAG 색인 경로(POST /api/rag/search)를 쓰고, 결과를 Page Flags pill 거르기와 함께(교집합) 보인다.
// 실행: node --experimental-vm-modules --test tests/list_search.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { all, byClass, byName, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const id = (i) => String(i).padStart(24, "0");
const post = (i, tags) => ({ id: id(i), title: `노트 ${i}`, author: "a", tags, comment_count: 0, created_at: "2026-12-11T00:00:00.000Z" });
const posts = [post(1, ["RAG", "LLM"]), post(2, []), post(3, ["Network"]), post(4, ["LLM"])];
const submitEvent = { preventDefault() {} };

async function list() {
  const env = await setup("#/list");
  env.pending.shift().resolve(ok({ posts }));
  await tick(); await tick();
  return env;
}
const titles = (root) => byClass(root, "post-title").map((n) => n.textContent);
const tab = (root, label) => byClass(root, "post-tab").find((b) => b.textContent.startsWith(label + " "));
const form = (root) => byClass(root, "post-search")[0];
const status = (root) => byClass(root, "post-search-status")[0];

async function search(env, question) {
  byName(form(env.root), "question").value = question;
  form(env.root).listeners.submit(submitEvent);
  await tick();
}

test("목록 위 의미 검색 폼: 레이블·검색 버튼이 있고 빈 검색어는 요청하지 않는다", async () => {
  const env = await list();
  const f = form(env.root);
  assert.equal(f.tag, "form");
  assert.equal(f.getAttribute("role"), "search");
  const input = byName(f, "question");
  assert.ok(all(f, (n) => n.tag === "label" && n.htmlFor === input.id).length === 1);
  await search(env, "   ");
  assert.equal(env.pending.length, 0);
  assert.match(status(env.root).textContent, /검색어를 입력/);
});

test("의미 검색 결과는 점수 순으로 보이고 Page Flags pill과 함께 거르며, pill 개수도 검색 결과 기준이다", async () => {
  const env = await list();
  await search(env, "검색 증강");
  const req = env.pending.shift();
  assert.equal(req.url, "/api/rag/search");
  assert.equal(req.opts.method, "POST");
  assert.deepEqual(JSON.parse(req.opts.body), { question: "검색 증강" });
  assert.equal(byClass(form(env.root), "post-search-submit")[0].getAttribute("aria-busy"), "true");
  req.resolve(ok({ results: [{ id: id(4), title: "노트 4", score: 0.9 }, { id: id(1), title: "노트 1", score: 0.8 },
    { id: id(9), title: "목록에 없는 글", score: 0.7 }], min_score: 0.64 }));
  await tick(); await tick();
  assert.equal(byClass(form(env.root), "post-search-submit")[0].getAttribute("aria-busy"), null);
  assert.deepEqual(titles(env.root), ["노트 4", "노트 1"]);
  assert.match(status(env.root).textContent, /2개/);
  assert.equal(tab(env.root, "전체").textContent, "전체 2");
  assert.equal(tab(env.root, "RAG").textContent, "RAG 1");
  assert.equal(tab(env.root, "Network").textContent, "Network 0");
  tab(env.root, "RAG").listeners.click();
  assert.deepEqual(titles(env.root), ["노트 1"]);
  tab(env.root, "Network").listeners.click();
  assert.deepEqual(titles(env.root), []);
  assert.match(byClass(env.root, "posts-empty")[0].textContent, /검색 결과가 없습니다/);
  // 검색 지우기: 전체 목록과 원래 개수로 돌아가고 고른 pill은 유지한다.
  const clear = byClass(env.root, "post-search-clear")[0];
  assert.equal(clear.hidden, false);
  clear.listeners.click();
  assert.deepEqual(titles(env.root), ["노트 3"]);
  assert.equal(tab(env.root, "전체").textContent, "전체 4");
  assert.equal(clear.hidden, true);
});

test("빈 결과는 빈 목록 안내를, 실패는 오류를 보이고 이전 목록을 그대로 둔다(늦게 온 이전 응답은 버린다)", async () => {
  const env = await list();
  await search(env, "없는 주제");
  env.pending.shift().resolve(ok({ results: [], min_score: 0.64 }));
  await tick(); await tick();
  assert.deepEqual(titles(env.root), []);
  assert.match(byClass(env.root, "posts-empty")[0].textContent, /검색 결과가 없습니다/);
  assert.match(status(env.root).textContent, /0개/);

  byClass(env.root, "post-search-clear")[0].listeners.click();
  await search(env, "첫 검색");
  const first = env.pending.shift();
  await search(env, "둘째 검색");
  const second = env.pending.shift();
  second.resolve({ ok: false, status: 503, json: async () => ({ error: { message: "의미 검색을 지금 할 수 없습니다." } }) });
  await tick(); await tick();
  assert.equal(status(env.root).getAttribute("role"), "alert");
  assert.match(status(env.root).textContent, /의미 검색을 지금 할 수 없습니다/);
  assert.deepEqual(titles(env.root), ["노트 1", "노트 2", "노트 3", "노트 4"]);
  first.resolve(ok({ results: [{ id: id(3), title: "노트 3", score: 0.9 }] }));
  await tick(); await tick();
  assert.deepEqual(titles(env.root), ["노트 1", "노트 2", "노트 3", "노트 4"]); // 늦은 이전 응답 무시
});

test("pill은 이름과 개수를 나누고 개수만 muted, 높이는 이전 36px보다 낮다(CSS)", async () => {
  const env = await list();
  const all4 = tab(env.root, "전체");
  const count = byClass(all4, "post-tab-count")[0];
  assert.equal(count.textContent, "4");
  const css = fs.readFileSync("board/static/style.css", "utf8");
  const pill = css.match(/\.post-tab\s*\{([^}]*)\}/)[1];
  const height = Number(pill.match(/min-height:\s*(\d+)px/)[1]);
  assert.ok(height < 36 && height >= 28, `pill 높이 ${height}px`);
  assert.match(pill, /color:\s*var\(--text\)/);
  assert.match(css, /\.post-tab-count\s*\{[^}]*color:\s*var\(--muted\)/);
  assert.match(css, /\.post-search\s*\{/);
});
