// 작성·수정 태그 UI(수정 Task 8, 2026-12-16): 쉼표 입력 대신 선택한 태그 칩(제거 버튼) + 글 목록에서 모은 기존 태그 드롭다운
// + 새 태그 입력·추가(Enter/버튼). 최대 3개·1~30자·중복·공백 검사, AI 제안은 칩으로만 채우고 저장은 최종 저장 때 배열로 보낸다.
// 실행: node --experimental-vm-modules --test tests/editor_tags.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick } = require("./helpers/fake-dom.cjs");

const ID = "a".repeat(24);
const byId = (root, id) => all(root, (n) => n.id === id)[0];
const button = (root, label) => all(root, (n) => n.tag === "button" && n.textContent === label)[0];
const form = (root) => all(root, (n) => n.tag === "form")[0];
const submitForm = (root) => form(root).listeners.submit({ preventDefault() {} });
const chips = (root) => byClass(root, "editor-tag-chip").map((c) => byClass(c, "editor-tag-text")[0].textContent);
const removeButton = (root, tag) => all(root, (n) => n.tag === "button" && n.getAttribute("aria-label") === `${tag} Page Flag 제거`)[0];
const select = (root) => byId(root, "p-tag-existing");
const options = (root) => select(root).children.map((o) => o.value);
const newTag = (root) => byId(root, "p-tags");
const message = (root) => byClass(root, "editor-tag-preview")[0].textContent;
const listPosts = (...tagLists) => () => ok({ posts: tagLists.map((tags, i) => ({ id: String(i), title: "t", author: "a", tags, comment_count: 0, created_at: "2026-12-11T00:00:00.000Z" })) });
const typeTag = (root, text, via = "enter") => {
  newTag(root).value = text;
  if (via === "enter") {
    let prevented = false;
    newTag(root).listeners.keydown({ key: "Enter", isComposing: false, preventDefault() { prevented = true; } });
    return prevented;
  }
  button(root, "추가").listeners.click();
};

async function editPage(tags = ["C,C++", "b"], opts = {}) {
  const env = await setup(`#/posts/${ID}/edit`, opts);
  env.pending[0].resolve(ok({ id: ID, title: "제목", author: "x", tags, body: "본문", body_html: "<p>본문</p>", comments: [], created_at: "2026-12-11T00:00:00.000Z" }));
  await tick(); await tick();
  return env;
}

test("수정 화면은 기존 태그를 칩으로 보이고(쉼표 든 'C,C++'도 하나) 건드리지 않고 저장하면 그 배열을 그대로 보낸다", async () => {
  const env = await editPage();
  assert.deepEqual(chips(env.root), ["C,C++", "b"]);
  assert.equal(byName(env.root, "tags"), undefined); // 쉼표 문자열 입력칸은 없다
  assert.equal(newTag(env.root).value, "");
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "제목", body: "본문", tags: ["C,C++", "b"] });
});

test("기존 태그 드롭다운은 글 목록(GET /api/posts)의 태그를 중복 없이 이름 순으로, 이미 고른 태그는 빼고 보이며 고르면 칩이 된다", async () => {
  const env = await editPage(["b"], { tagReply: listPosts(["DB", "b"], ["C,C++", "DB"], []) });
  assert.deepEqual(env.tagRequests.map((r) => r.url), ["/api/posts"]);
  const box = select(env.root);
  assert.equal(box.tag, "select");
  assert.equal(all(env.root, (n) => n.tag === "label" && n.htmlFor === "p-tag-existing").length, 1); // 접근 가능한 이름
  assert.deepEqual(options(env.root), ["", "C,C++", "DB"]);
  box.value = "C,C++";
  box.listeners.change();
  assert.deepEqual(chips(env.root), ["b", "C,C++"]);
  assert.equal(select(env.root).value, ""); // 다시 고를 수 있게 첫 항목으로
  assert.deepEqual(options(env.root), ["", "DB"]);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["b", "C,C++"]);
});

test("새 태그는 입력 후 Enter(폼 제출 없이)나 추가 버튼으로 칩이 되고, 앞뒤 공백을 지우며 쉼표도 태그 글자로 둔다", async () => {
  const env = await editPage([]);
  assert.equal(typeTag(env.root, "  X,Y  "), true);
  assert.equal(env.pending.length, 1); // Enter가 글 저장을 보내지 않는다
  typeTag(env.root, "Go", "button");
  assert.deepEqual(chips(env.root), ["X,Y", "Go"]);
  assert.equal(newTag(env.root).value, "");
  assert.equal(newTag(env.root).maxLength, 30);
  assert.equal(newTag(env.root).getAttribute("aria-describedby"), "p-tags-hint");
  // 한글 조합 중 Enter는 글자 확정이라 추가하지 않는다
  newTag(env.root).value = "한";
  newTag(env.root).listeners.keydown({ key: "Enter", isComposing: true, preventDefault() {} });
  assert.deepEqual(chips(env.root), ["X,Y", "Go"]);
});

test("빈 값·31자·중복·네 번째 태그는 추가하지 않고 이유를 알린다(입력은 남긴다)", async () => {
  const env = await editPage(["a", "b"]);
  typeTag(env.root, "   ");
  assert.match(message(env.root), /Page Flag를 입력/);
  typeTag(env.root, "x".repeat(31));
  assert.match(message(env.root), /30자/);
  assert.equal(newTag(env.root).value, "x".repeat(31));
  typeTag(env.root, " a ");
  assert.match(message(env.root), /이미 고른/);
  typeTag(env.root, "c");
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  assert.equal(message(env.root), "");
  typeTag(env.root, "d");
  assert.match(message(env.root), /최대 3개/);
  assert.equal(newTag(env.root).value, "d");
  const box = select(env.root);
  box.value = "zz"; // 드롭다운도 같은 검사
  box.listeners.change();
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  assert.equal(byClass(env.root, "editor-tag-preview")[0].ariaLive, "polite");
});

test("칩의 제거 버튼은 태그 이름이 든 읽기 이름을 갖고, 제거 뒤 포커스는 다음 칩 제거 버튼(없으면 새 태그 입력)으로 간다", async () => {
  const env = await editPage(["a", "b", "c"]);
  const remove = removeButton(env.root, "b");
  assert.equal(remove.type, "button");
  remove.listeners.click();
  assert.deepEqual(chips(env.root), ["a", "c"]);
  assert.equal(removeButton(env.root, "c").focused, true);
  removeButton(env.root, "c").listeners.click();
  assert.equal(removeButton(env.root, "a").focused, true); // 마지막을 지우면 앞 칩으로
  removeButton(env.root, "a").listeners.click();
  assert.deepEqual(chips(env.root), []);
  assert.equal(newTag(env.root).focused, true);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, []);
});

test("새 태그 칸에 추가하지 않은 글자가 남아 있으면 저장하지 않고 추가하거나 지우라고 알린다", async () => {
  const env = await editPage(["a"]);
  newTag(env.root).value = "덜 넣은 태그";
  submitForm(env.root);
  assert.equal(env.pending.length, 1);
  assert.match(message(env.root), /추가하거나 지워/);
  assert.equal(newTag(env.root).focused, true);
  newTag(env.root).value = ""; // 지우고 다시 저장하면 그 안내는 사라지고 저장한다(브라우저 실측에서 남아 있던 문제)
  submitForm(env.root);
  assert.equal(message(env.root), "");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["a"]);
});

test("새 글: AI 점검 결과의 태그를 칩으로만 채우고(저장 요청 없음) 최종 저장 때 칩 배열을 보낸다; 직접 입력은 빈 칩", async () => {
  const env = await setup("#/new", { tagReply: listPosts(["DB"]) });
  byName(env.root, "body").value = "본문";
  submitForm(env.root);
  env.pending[0].resolve(ok({ title: "인덱스", tags: ["DB", "C,C++"], existing_tags: ["DB"], issues: [] }));
  await tick(); await tick();
  assert.deepEqual(chips(env.root), ["DB", "C,C++"]);
  assert.equal(env.pending.length, 1); // AI 점검만, 저장은 아직
  assert.deepEqual(options(env.root), [""]); // DB는 이미 골랐다
  removeButton(env.root, "DB").listeners.click();
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "인덱스", body: "본문", tags: ["C,C++"] });
  const manual = await setup("#/new");
  byName(manual.root, "body").value = "본문";
  button(manual.root, "직접 입력").listeners.click();
  assert.deepEqual(chips(manual.root), []);
});

test("AI 응답을 기다리는 동안 태그 칸은 읽기 전용·버튼·드롭다운은 막히고, 직접 부른 추가·제거도 무시한다", async () => {
  const env = await editPage(["a"], { tagReply: listPosts(["DB"]) });
  button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(newTag(env.root).readOnly, true);
  assert.equal(select(env.root).disabled, true);
  assert.equal(button(env.root, "추가").disabled, true);
  assert.equal(removeButton(env.root, "a").disabled, true);
  typeTag(env.root, "x");
  removeButton(env.root, "a").listeners.click();
  select(env.root).value = "DB";
  select(env.root).listeners.change();
  assert.deepEqual(chips(env.root), ["a"]);
  env.pending[1].resolve(ok({ title: "t", tags: ["다른"], existing_tags: [], issues: [] }));
  await tick(); await tick();
  assert.deepEqual(chips(env.root), ["a"]); // 수정 화면은 AI 태그 추천을 쓰지 않는다
  assert.equal(newTag(env.root).readOnly, false);
  assert.equal(select(env.root).disabled, false);
  assert.equal(removeButton(env.root, "a").disabled, false);
});

test("기존 태그를 불러오지 못해도 새 태그 입력·칩 제거로 저장할 수 있다", async () => {
  const env = await editPage(["a"], { tagReply: () => ok({ error: { message: "꺼짐" } }, 503) });
  assert.deepEqual(options(env.root), [""]);
  typeTag(env.root, "b");
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["a", "b"]);
});

test("태그 칩 줄은 좁은 오른쪽 열에서 줄바꿈하고 포커스 윤곽을 지우지 않는다(CSS)", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.match(css, /\.editor-tag-chips\s*\{[^}]*display:\s*flex[^}]*flex-wrap:\s*wrap/);
  assert.match(css, /\.editor-tag-add\s*\{[^}]*display:\s*flex[^}]*\}/);
  // 브라우저 실측(1440px 오른쪽 열): 추가 버튼 글자가 세로로 줄바꿈되고 드롭다운이 기본 밝은 모양이었다
  assert.match(css, /\.editor-tag-add-button\s*\{[^}]*flex:\s*none[^}]*white-space:\s*nowrap/);
  assert.match(css, /\.editor-tag-select\s*\{[^}]*background:\s*var\(--input-bg\)[^}]*color:\s*var\(--text\)/);
  assert.doesNotMatch(css, /\.editor-tag[^{]*:focus[^{]*\{[^}]*outline:\s*none/);
});

test("새 글 AI 점검이 태그를 3개 넘게 주면 칩은 그대로 보이되 저장할 수 없다는 경고를 하단에 보이고, 하나를 지우면 지운다", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submitForm(env.root);
  env.pending[0].resolve(ok({ title: "t", tags: ["a", "b", "c", "d"], existing_tags: [], issues: [] }));
  await tick(); await tick();
  assert.deepEqual(chips(env.root), ["a", "b", "c", "d"]);
  assert.match(message(env.root), /Page Flags 4개[\s\S]*최대 3개를 넘어 저장할 수 없습니다/);
  removeButton(env.root, "d").listeners.click();
  assert.equal(message(env.root), "");
});
