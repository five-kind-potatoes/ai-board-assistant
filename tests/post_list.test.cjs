// Notebook 목록의 태그 탭(수정 Task 7, 2026-12-16): 전체 + 기존 태그별(+ 실제 있을 때 태그 없음), 글 목록 API 데이터로 화면 안에서 거른다.
// 실행: node --experimental-vm-modules --test tests/post_list.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const post = (i, tags) => ({ id: String(i).padStart(24, "0"), title: `노트 ${i}`, author: "a", tags, comment_count: 0,
  created_at: "2026-12-11T00:00:00.000Z" });
const posts = [post(1, ["RAG", "LLM"]), post(2, []), post(3, ["C,C++"]), post(4, ["LLM"])];

async function list(data = posts) {
  const env = await setup("#/list");
  assert.equal(env.pending[0].url, "/api/posts");
  assert.equal(env.pending.length, 1); // 태그 목록용 추가 요청 없음
  env.pending[0].resolve(ok({ posts: data }));
  await tick(); await tick();
  return env;
}
const tabs = (root) => byClass(root, "post-tab");
const tabLabels = (root) => tabs(root).map((b) => b.textContent);
const titles = (root) => byClass(root, "post-title").map((n) => n.textContent);
const pressed = (root) => tabs(root).filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent);

test("목록 위에 전체·기존 태그(이름 순)·태그 없음(있을 때만, 끝) 탭이 글 수와 함께 있고 처음은 전체다", async () => {
  const { root } = await list();
  const group = byClass(root, "post-tabs")[0];
  assert.equal(group.getAttribute("role"), "group");
  assert.equal(group.getAttribute("aria-label"), "Page Flags로 Notebook 거르기");
  assert.ok(tabs(root).every((b) => b.tag === "button" && b.type === "button"));
  assert.deepEqual(tabLabels(root), ["전체 4", "C,C++ 1", "LLM 2", "RAG 1", "Page Flags 없음 1"]); // 쉼표가 든 태그도 하나
  assert.deepEqual(pressed(root), ["전체 4"]);
  assert.deepEqual(titles(root), ["노트 1", "노트 2", "노트 3", "노트 4"]);
  const none = await list(posts.filter((p) => p.tags.length));
  assert.ok(!tabLabels(none.root).some((t) => t.startsWith("Page Flags 없음")));
});

test("태그 탭을 누르면 그 태그 글만(복수 태그 글은 각 탭에) 원래 순서로 보이고, 전체 탭으로 되돌린다", async () => {
  const { root } = await list();
  const group = byClass(root, "post-tabs")[0];
  const tab = (label) => tabs(root).find((b) => b.textContent === label);
  const llm = tab("LLM 2");
  llm.listeners.click();
  assert.deepEqual(titles(root), ["노트 1", "노트 4"]);
  assert.deepEqual(pressed(root), ["LLM 2"]);
  assert.equal(byClass(root, "post-tabs")[0], group); // 탭은 다시 만들지 않아 누른 버튼의 포커스가 남는다
  assert.equal(tabs(root).find((b) => b.textContent === "LLM 2"), llm);
  tab("RAG 1").listeners.click();
  assert.deepEqual(titles(root), ["노트 1"]);
  tab("Page Flags 없음 1").listeners.click();
  assert.deepEqual(titles(root), ["노트 2"]);
  tab("C,C++ 1").listeners.click();
  assert.deepEqual(titles(root), ["노트 3"]);
  tab("전체 4").listeners.click();
  assert.deepEqual(titles(root), ["노트 1", "노트 2", "노트 3", "노트 4"]);
  assert.deepEqual(pressed(root), ["전체 4"]);
  // 목록 항목은 그대로 상세 링크다
  assert.equal(all(root, (n) => n.tag === "a" && n.className === "post-row")[0].href, `#/posts/${posts[0].id}`);
});

test("글이 없으면 탭 없이 기존 빈 안내를 보인다", async () => {
  const { root } = await list([]);
  assert.equal(tabs(root).length, 0);
  assert.match(root.textContent, /아직 Notebook이 없습니다/);
  assert.equal(byClass(root, "post-list-scroll").length, 1);
  assert.equal(all(root, (n) => n.tag === "h1" && n.textContent === "Notebook 목록").length, 1);
});

test("첫 목록 렌더에서 붙은 탭의 넘침을 스크롤 이벤트 없이 fade로 표시한다", async () => {
  const env = await setup("#/list");
  const replace = env.root.replaceChildren.bind(env.root);
  env.root.replaceChildren = (...nodes) => {
    replace(...nodes);
    const bar = byClass(env.root, "post-tabs")[0];
    if (bar) { bar.clientWidth = 100; bar.scrollWidth = 220; bar.scrollLeft = 0; }
  };
  env.pending[0].resolve(ok({ posts }));
  await tick(); await tick();
  const bar = byClass(env.root, "post-tabs")[0];
  assert.equal(bar.style.vars["--fade-left"], "black");
  assert.equal(bar.style.vars["--fade-right"], "transparent");
});

test("Page Flags 줄은 양 끝의 실제 넘침에 따라서만 fade를 갱신한다", async () => {
  const { root } = await list();
  const group = byClass(root, "post-tabs")[0];
  group.clientWidth = 100; group.scrollWidth = 220; group.scrollLeft = 0;
  group.listeners.scroll();
  assert.equal(group.style.vars["--fade-left"], "black");
  assert.equal(group.style.vars["--fade-right"], "transparent");
  group.scrollLeft = 120; group.listeners.scroll();
  assert.equal(group.style.vars["--fade-left"], "transparent");
  assert.equal(group.style.vars["--fade-right"], "black");
  group.scrollWidth = 100; group.scrollLeft = 0; group.listeners.scroll();
  assert.equal(group.style.vars["--fade-left"], "black");
  assert.equal(group.style.vars["--fade-right"], "black");
});

test("탭은 한 줄 스크롤 버튼이고 선택 상태가 보이며 포커스 윤곽을 지우지 않는다(CSS)", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.match(css, /\.post-tabs\s*\{[^}]*display:\s*flex[^}]*flex-wrap:\s*nowrap[^}]*overflow-x:\s*auto/);
  assert.match(css, /\.post-tabs\s*\{[^}]*mask-image:/);
  assert.match(css, /\.post-list-scroll\s*\{[^}]*overflow-y:\s*auto/);
  assert.match(css, /html:has\(main\[data-view="list"\]\)\s*\{[^}]*overflow:\s*hidden/);
  assert.match(css, /\.post-tab\[aria-pressed="true"\]\s*\{[^}]*\}/);
  assert.doesNotMatch(css, /\.post-tab[^{]*:focus[^{]*\{[^}]*outline:\s*none/);
});
