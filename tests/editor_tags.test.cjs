// 작성·수정 Page Flags: Enter로 칩 추가, 최대 3개·1~30자·중복·공백 검사.
// AI 제안은 칩으로만 채우고 저장은 최종 저장 때 배열로 보낸다.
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
const newTag = (root) => byId(root, "p-tags");
const message = (root) => byClass(root, "editor-tag-preview")[0].textContent;
const typeTag = (root, text) => {
  newTag(root).value = text;
  let prevented = false;
  newTag(root).listeners.keydown({ key: "Enter", isComposing: false, preventDefault() { prevented = true; } });
  return prevented;
};

test("작성·수정 Page Flags는 별도 추가 버튼과 기존 선택 줄 없이 Enter로 칩을 저장한다", async () => {
  for (const env of [await setup("#/new"), await editPage([])]) {
    assert.equal(button(env.root, "추가"), undefined);
    assert.equal(select(env.root), undefined);
    assert.equal(all(env.root, (n) => n.tag === "label" && n.textContent === "기존 Page Flags").length, 0);
    if (env.pending.length === 0) {
      byName(env.root, "body").value = "본문";
      button(env.root, "직접 입력").listeners.click();
      byName(env.root, "title").value = "제목";
    }
    assert.equal(typeTag(env.root, "새 깃발"), true);
    assert.deepEqual(chips(env.root), ["새 깃발"]);
    submitForm(env.root);
    assert.deepEqual(JSON.parse(env.pending.at(-1).opts.body).tags, ["새 깃발"]);
  }
});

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

test("새 태그는 입력 후 Enter(폼 제출 없이)로 칩이 되고, 앞뒤 공백을 지우며 쉼표도 태그 글자로 둔다", async () => {
  const env = await editPage([]);
  assert.equal(typeTag(env.root, "  X,Y  "), true);
  assert.equal(env.pending.length, 1); // Enter가 글 저장을 보내지 않는다
  typeTag(env.root, "Go");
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
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submitForm(env.root);
  env.pending[0].resolve(ok({ title: "인덱스", tags: ["DB", "C,C++"], existing_tags: ["DB"], issues: [] }));
  await tick(); await tick();
  assert.deepEqual(chips(env.root), ["DB", "C,C++"]);
  assert.equal(env.pending.length, 1); // AI 점검만, 저장은 아직
  removeButton(env.root, "DB").listeners.click();
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "인덱스", body: "본문", tags: ["C,C++"] });
  const manual = await setup("#/new");
  byName(manual.root, "body").value = "본문";
  button(manual.root, "직접 입력").listeners.click();
  assert.deepEqual(chips(manual.root), []);
});

test("AI 응답을 기다리는 동안 태그 칸은 읽기 전용·칩 제거는 막히고, 직접 부른 추가·제거도 무시한다", async () => {
  const env = await editPage(["a"]);
  button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(newTag(env.root).readOnly, true);
  assert.equal(removeButton(env.root, "a").disabled, true);
  typeTag(env.root, "x");
  removeButton(env.root, "a").listeners.click();
  assert.deepEqual(chips(env.root), ["a"]);
  env.pending[1].resolve(ok({ title: "t", tags: ["다른"], existing_tags: [], issues: [] }));
  await tick(); await tick();
  assert.deepEqual(chips(env.root), ["a", "다른"]); // 응답 뒤에는 빈 자리에 추천 칩을 넣는다
  assert.equal(newTag(env.root).readOnly, false);
  assert.equal(removeButton(env.root, "a").disabled, false);
});

test("수정 AI 추천은 기존 칩을 유지하고 중복 없이 남은 자리만 순서대로 채워 최종 저장한다", async () => {
  const env = await editPage(["기존", "공통"]);
  const done = button(env.root, "AI 제안 받기").listeners.click();
  assert.deepEqual(chips(env.root), ["기존", "공통"]); // 응답 전에는 그대로
  env.pending[1].resolve(ok({ title: "바꾼 제목", tags: ["공통", "추가", "버림"], issues: [] }));
  await done;
  assert.deepEqual(chips(env.root), ["기존", "공통", "추가"]);
  assert.match(message(env.root), /최대 3개/);
  assert.equal(byName(env.root, "title").value, "제목");
  assert.equal(byClass(env.root, "editor-suggestions")[0].textContent.includes("버림"), false);
  assert.equal(env.pending.length, 2); // 추천은 저장 요청이 아니다
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[2].opts.body).tags, ["기존", "공통", "추가"]);
});

test("수정 AI 추천은 빈 자리만 채우고 중복·빈 추천·실패·바뀐 본문에서는 칩을 보존한다", async () => {
  const env = await editPage(["a"]);
  const ai = button(env.root, "AI 제안 받기");
  let done = ai.listeners.click();
  env.pending[1].resolve(ok({ tags: ["a", "b", "b", "c", "d"], issues: [] }));
  await done;
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  assert.match(message(env.root), /최대 3개/);
  done = ai.listeners.click();
  env.pending[2].resolve(ok({ tags: [], issues: [] }));
  await done;
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  assert.equal(message(env.root), "");
  assert.match(byClass(env.root, "editor-ai-status")[0].textContent, /새로 넣을 Page Flags는 없습니다/);
  done = ai.listeners.click();
  env.pending[3].resolve(ok({ error: { message: "실패" } }, 503));
  await done;
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  done = ai.listeners.click();
  byName(env.root, "body").value = "바뀐 본문";
  env.pending[4].resolve(ok({ tags: ["새 값"], issues: [] }));
  await done;
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
});

test("수정 칩이 이미 3개면 추천은 아무것도 넣지 않고 경고만 하며 그대로 저장한다", async () => {
  const env = await editPage(["a", "b", "c"]);
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ tags: ["b", "d"], issues: [] }));
  await done;
  assert.deepEqual(chips(env.root), ["a", "b", "c"]);
  assert.match(message(env.root), /최대 3개/);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[2].opts.body).tags, ["a", "b", "c"]);
});

test("기존 칩에 새 태그를 더해 저장할 수 있다", async () => {
  const env = await editPage(["a"]);
  typeTag(env.root, "b");
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body).tags, ["a", "b"]);
});

test("고른 칩은 영역 밖으로 줄바꿈하지 않고 가로 스크롤하며 양쪽 끝 fade를 보인다(CSS)", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8");
  assert.match(css, /\.editor-tag-chips\s*\{[^}]*flex-wrap:\s*nowrap[^}]*overflow-x:\s*auto/);
  assert.match(css, /\.editor-tag-chip\s*\{[^}]*flex:\s*none/);
  assert.match(css, /\.editor-tag-chips\s*\{[^}]*mask-image:\s*linear-gradient\(to right,/);
  assert.doesNotMatch(css, /\.editor-tag[^{]*:focus[^{]*\{[^}]*outline:\s*none/);
});

test("수정 첫 렌더에서 붙은 칩의 넘침을 스크롤 이벤트 없이 fade로 표시한다", async () => {
  const env = await setup(`#/posts/${ID}/edit`);
  const replace = env.root.replaceChildren.bind(env.root);
  env.root.replaceChildren = (...nodes) => {
    replace(...nodes);
    const list = byClass(env.root, "editor-tag-chips")[0];
    if (list) { list.clientWidth = 100; list.scrollWidth = 220; list.scrollLeft = 0; }
  };
  env.pending[0].resolve(ok({ id: ID, title: "제목", author: "x", tags: ["긴 Page Flag", "다른 Page Flag"], body: "본문", body_html: "<p>본문</p>", comments: [], created_at: "2026-12-11T00:00:00.000Z" }));
  await tick(); await tick();
  const list = byClass(env.root, "editor-tag-chips")[0];
  assert.equal(list.style.vars["--fade-left"], "black");
  assert.equal(list.style.vars["--fade-right"], "transparent");
});

test("칩 스크롤 위치와 크기에 따라 양끝 fade가 독립적으로 바뀐다", async () => {
  const env = await editPage(["긴 Page Flag", "다른 Page Flag"]);
  const list = byClass(env.root, "editor-tag-chips")[0];
  list.clientWidth = 100; list.scrollWidth = 220; list.scrollLeft = 0;
  list.listeners.scroll();
  assert.equal(list.style.vars["--fade-left"], "black");
  assert.equal(list.style.vars["--fade-right"], "transparent");
  list.scrollLeft = 120; list.listeners.scroll();
  assert.equal(list.style.vars["--fade-left"], "transparent");
  assert.equal(list.style.vars["--fade-right"], "black");
  list.scrollWidth = 100; list.scrollLeft = 0; list.listeners.scroll();
  assert.equal(list.style.vars["--fade-left"], "black");
  assert.equal(list.style.vars["--fade-right"], "black");
});

const suggestions = (root) => byClass(root, "editor-tag-option").map((n) => n.textContent);
const resolveTags = async (env, tags) => {
  assert.equal(env.pending.at(-1).url, "/api/posts");
  env.pending.at(-1).resolve(ok({ posts: tags.map((list) => ({ tags: list })) }));
  await tick(); await tick();
};

test("입력 포커스에서 기존 Page Flags를 불러와 중복 제거·정렬하고 선택된 칩을 제외해 입력으로 거른다", async () => {
  for (const env of [await setup("#/new"), await editPage(["DB"])]) {
    if (env.pending.length === 0) button(env.root, "직접 입력").listeners.click();
    newTag(env.root).listeners.focus();
    await resolveTags(env, [["DB", "Go"], ["C,C++", "Go"]]);
    assert.deepEqual(suggestions(env.root), env.pending.length === 1 ? ["C,C++", "DB", "Go"] : ["C,C++", "Go"]);
    newTag(env.root).value = "c,";
    newTag(env.root).listeners.input();
    assert.deepEqual(suggestions(env.root), ["C,C++"]);
    const option = byClass(env.root, "editor-tag-option")[0];
    option.listeners.click();
    assert.deepEqual(chips(env.root), env.pending.length === 1 ? ["C,C++"] : ["DB", "C,C++"]);
    assert.equal(newTag(env.root).value, "");
    assert.equal(newTag(env.root).focused, true);
  }
});

test("기존 플래그는 위아래 화살표와 Enter로 선택하고 Escape로 닫으며 새 값 Enter는 새 칩을 만든다", async () => {
  const env = await editPage([]);
  newTag(env.root).listeners.focus();
  await resolveTags(env, [["Alpha", "Beta"]]);
  const press = (key) => {
    let prevented = false;
    newTag(env.root).listeners.keydown({ key, isComposing: false, preventDefault() { prevented = true; } });
    return prevented;
  };
  assert.equal(newTag(env.root).getAttribute("role"), "combobox");
  assert.equal(newTag(env.root).getAttribute("aria-expanded"), "true");
  assert.equal(press("ArrowUp"), true);
  assert.equal(newTag(env.root).getAttribute("aria-activedescendant"), "p-tag-option-1"); // 처음 위 화살표는 마지막 항목
  newTag(env.root).listeners.input(); // 필터 갱신은 강조를 초기화한다
  assert.equal(press("ArrowDown"), true);
  assert.equal(press("ArrowDown"), true);
  assert.equal(newTag(env.root).getAttribute("aria-activedescendant"), "p-tag-option-1");
  assert.equal(press("Enter"), true);
  assert.deepEqual(chips(env.root), ["Beta"]);
  assert.equal(env.pending.length, 2); // Enter는 저장하지 않는다
  newTag(env.root).listeners.focus(); // 선택 뒤 닫힌 목록을 다시 연다
  assert.equal(press("Escape"), true);
  assert.equal(newTag(env.root).getAttribute("aria-expanded"), "false");
  typeTag(env.root, "새 값");
  assert.deepEqual(chips(env.root), ["Beta", "새 값"]);
});

test("목록 조회 실패나 AI 대기 중에도 기존 칩·새 값과 저장은 보존한다", async () => {
  const env = await editPage(["A"]);
  newTag(env.root).listeners.focus();
  env.pending[1].resolve(ok({ error: { message: "목록 실패" } }, 503));
  await tick(); await tick();
  assert.equal(newTag(env.root).getAttribute("aria-expanded"), "false");
  typeTag(env.root, "B");
  button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(newTag(env.root).getAttribute("aria-expanded"), "false");
  env.pending[2].resolve(ok({ title: "T", issues: [] }));
  await tick(); await tick();
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[3].opts.body).tags, ["A", "B"]);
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
