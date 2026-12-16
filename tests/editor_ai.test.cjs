const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick, tagChips, tagField, addTag, removeTag } = require("./helpers/fake-dom.cjs");

const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];
// 제안 패널의 독립 섹션(내용 점검)
const sections = (root) => byClass(root, "editor-suggestion-section");
const section = (root, heading) => sections(root).find(s => all(s, n => n.tag === "h3")[0]?.textContent === heading);

async function page(hash = "#/new") {
  const env = await setup(hash);
  if (hash.includes("/edit")) {
    env.pending[0].resolve(ok({ id: "a".repeat(24), title: "원제", body: "기존 본문", tags: ["C,C++"] }));
    await tick();
  }
  return env;
}

const suggestion = { title: "TCP 연결", tags: ["네트워크", "새태그"], existing_tags: ["네트워크", "C,C++"],
  issues: [{ excerpt: "기존 본문", reason: "용어를 확인하세요", suggestion: "수정 권고" }] };

test("AI 요청은 현재 초안을 보내고, 제안은 확인 전에는 입력을 바꾸지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const title = byName(env.root, "title"), body = byName(env.root, "body");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(env.pending[1].url, "/api/editor/suggest");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "원제", body: "기존 본문", post_id: "a".repeat(24) });
  env.pending[1].resolve(ok(suggestion));
  await done;
  assert.equal(title.value, "원제");
  assert.equal(body.value, "기존 본문");
  assert.deepEqual(tagChips(env.root), ["C,C++", "네트워크", "새태그"]);
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.match(section(panel, "내용 점검").textContent, /용어를 확인하세요/);
});

// 수정 화면은 제목은 그대로 두고 AI 추천 Page Flags는 기존 칩의 빈 자리에만 넣는다. 제안 상자는 본문 변경만 보여 준다.
test("수정 화면 제안 상자에는 제목·태그 비교·적용·추천 태그 선택이 없고 내용 점검만 있다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  assert.doesNotMatch(byClass(env.root, "editor-review-empty")[0].textContent, /제목|태그/);
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, tag_evidence: { 네트워크: "기존 본문" } }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(sections(panel).map(s => all(s, n => n.tag === "h3")[0].textContent), ["내용 점검"]);
  assert.equal(button(env.root, "제목 적용"), undefined);
  assert.equal(byClass(panel, "suggested-tag").length, 0);
  assert.equal(byClass(panel, "editor-tag-evidence").length, 0);
  assert.equal(all(panel, n => n.tag === "dt").length, 0);
  assert.doesNotMatch(panel.textContent, /TCP 연결|네트워크|새태그|기존 태그|새 태그|관련성은 직접 확인/);
  assert.equal(byName(env.root, "title").value, "원제");
  assert.deepEqual(tagChips(env.root), ["C,C++", "네트워크", "새태그"]);
});

test("수정 화면은 고정 AI 패널 대신 본문 바로 뒤에서 점검하고 제안을 검토한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  assert.match(all(env.root, n => n.id === "p-tags-hint")[0].textContent, /최대 3개/);
  assert.equal(byClass(env.root, "editor-rail").length, 0);
  const form = all(env.root, n => n.tag === "form")[0];
  assert.ok(button(form, "AI 제안 받기"));
  assert.ok(byClass(form, "editor-suggestions")[0]);
});

test("제안을 받은 뒤에도 제목·본문은 사람이 고친 값으로, Page Flags는 선택된 칩으로 저장한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion)); await done;
  byName(env.root, "title").value = "직접 고친 제목";
  byName(env.root, "body").value = "내가 고친 본문";
  const form = all(env.root, n => n.tag === "form")[0];
  form.listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[2].opts.body),
    { title: "직접 고친 제목", body: "내가 고친 본문", tags: ["C,C++", "네트워크", "새태그"] });
});

test("수정 화면의 AI 실패와 요청 중 초안 변경은 기존 작성 내용을 보존한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  byName(env.root, "body").value = "첫 본문";
  const ai = button(env.root, "AI 제안 받기");
  const first = ai.listeners.click();
  assert.equal(ai.disabled, true);
  env.pending[1].resolve(ok({ error: { message: "AI 일시 실패" } }, 503));
  await first;
  assert.equal(ai.disabled, false);
  assert.match(byClass(env.root, "editor-ai-status")[0].textContent, /AI 일시 실패/);
  const second = ai.listeners.click();
  byName(env.root, "body").value = "바뀐 본문";
  env.pending[2].resolve(ok({ ...suggestion, issues: [] }));
  await second;
  assert.equal(byClass(env.root, "editor-suggestions")[0].children.length, 0);
  assert.equal(byName(env.root, "body").value, "바뀐 본문");
});

test("수정 추천은 기존 note 참고 수를 알리되 본문을 자동 변경하지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, comment_count: 2 }));
  await done;
  assert.match(byClass(env.root, "editor-suggestions")[0].textContent, /Sticky Memo 2개를 참고/);
  assert.equal(byName(env.root, "body").value, "기존 본문");
});

test("제안은 내용 점검 한 섹션이고 적용 버튼은 그 섹션 안에 둔다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(sections(panel).map(s => s.tag + ":" + all(s, n => n.tag === "h3")[0].textContent),
    ["section:내용 점검"]);
  assert.ok(button(section(panel, "내용 점검"), "이 변경 적용"));
  assert.equal(byClass(section(panel, "내용 점검"), "editor-issues").length, 1);
});

// 3개 상한 경고는 제안 상자·제목·태그 영역에 행을 더하지 않고 하단 상태 줄(저장 버튼 위)에만 넘었을 때 보인다.
const within = (node, cls) => { for (let p = node.parentElement; p; p = p.parentElement) if ((p.className || "").split(" ").includes(cls)) return true; return false; };
for (const hash of ["#/posts/" + "a".repeat(24) + "/edit", "#/new"]) {
  // 수정 Task 8: 쉼표 입력 대신 칩이라 네 번째 태그는 들어가지 않고 경고만 보인다(경고 위치·aria-live 계약은 그대로).
  test(`${hash.includes("edit") ? "수정" : "새 글"} 태그를 3개 넘게 넣으려 하면 하단 상태 줄에만 상한 경고를 보이고 하나를 지우면 지운다`, async () => {
    const env = await page(hash);
    if (hash === "#/new") button(env.root, "직접 입력").listeners.click();
    const preview = byClass(env.root, "editor-tag-preview")[0];
    assert.ok(within(preview, "editor-footer"));
    assert.ok(!within(preview, "editor-side"));
    assert.equal(preview.ariaLive, "polite");
    for (const tag of ["a", "b", "c"].slice(tagChips(env.root).length)) addTag(env.root, tag);
    assert.equal(tagChips(env.root).length, 3);
    assert.equal(preview.textContent, "");
    addTag(env.root, "d");
    assert.match(preview.textContent, /최대 3개/);
    assert.equal(tagChips(env.root).length, 3);
    removeTag(env.root, "c");
    assert.equal(preview.textContent, "");
  });
}

test("지적이 없으면 빈 상태 문구를 보이고 적용 버튼을 만들지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, tags: [], issues: [] }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.match(section(panel, "내용 점검").textContent, /지적한 내용이 없습니다/);
  assert.equal(button(panel, "이 변경 적용"), undefined);
});

test("입력 레이블은 이름과 보조 안내를 분리한다(태그 안내는 입력칸 아래, editor_layout.test.cjs)", async () => {
  const env = await page();
  const label = all(env.root, n => n.tag === "label" && n.htmlFor === "p-tags")[0];
  assert.equal(label.textContent, "Page Flags");
  const image = all(env.root, n => n.tag === "label" && n.htmlFor === "p-image")[0];
  assert.equal(image.children[0].textContent, "이미지 첨부");
  assert.match(byClass(image, "field-hint")[0].textContent, /5MB/);
});

// 수정 Task 8: 태그는 칩이고 AI 대기 중에는 추가·제거가 막혀(editor_tags.test.cjs) 요청 시점 태그가 그대로 남는다.
// 그래서 낡은 비교 대신 결과를 그대로 보이고, 막힌 동안 넣으려던 태그는 들어가지 않는다.
test("AI 요청 중에는 태그를 바꿀 수 없어 요청 시점 태그로 받은 제안을 그대로 보인다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  addTag(env.root, "새로 쓴 태그");
  removeTag(env.root, "C,C++");
  env.pending[1].resolve(ok(suggestion));
  await done;
  assert.ok(byClass(env.root, "editor-suggestions")[0].children.length > 0);
  assert.doesNotMatch(byClass(env.root, "editor-ai-status")[0].textContent, /초안이 바뀌었습니다/);
  assert.deepEqual(tagChips(env.root), ["C,C++", "네트워크", "새태그"]);
});

test("작성 화면은 고정 AI 패널을 쓰지 않고 한 폼 안 작업 공간을 쓴다", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /main\[data-view="edit"\], main\[data-view="new"\] \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  assert.doesNotMatch(css, /\.editor-rail/);
});

test("직접 일치하는 내용 변경은 비교 후 한 건만 적용하고 저장 전에는 서버를 바꾸지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [{ excerpt: "기존 본문", reason: "표현 확인", suggestion: "고친 본문" }] }));
  await done;
  const change = byClass(env.root, "editor-issue")[0];
  assert.match(change.textContent, /기존 본문/);
  assert.match(change.textContent, /고친 본문/);
  assert.equal(byName(env.root, "body").value, "기존 본문");
  assert.equal(env.pending.length, 2);
  button(change, "이 변경 적용").listeners.click();
  assert.equal(byName(env.root, "body").value, "고친 본문");
  assert.match(change.textContent, /적용됨/);
  const toggle = button(change, "되돌리기"); // 같은 버튼이 되돌리기로 바뀌어 포커스가 그 자리에 남는다
  assert.ok(toggle && !toggle.disabled);
  assert.equal(env.pending.length, 2);
});

test("같은 구절이 여러 곳이거나 Markdown 표기와 불일치하면 자동 적용하지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  byName(env.root, "body").value = "**기존 본문** 기존 본문";
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [{ excerpt: "기존 본문", reason: "표현 확인", suggestion: "고친 본문" }] }));
  await done;
  const change = byClass(env.root, "editor-issue")[0];
  assert.equal(button(change, "이 변경 적용"), undefined);
  assert.match(change.textContent, /직접 고쳐/);
  assert.equal(byName(env.root, "body").value, "**기존 본문** 기존 본문");
});

test("제안을 받은 뒤 원문 구절이 변하면 오래된 변경을 적용하지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [{ excerpt: "기존 본문", reason: "표현 확인", suggestion: "고친 본문" }] }));
  await done;
  byName(env.root, "body").value = "내가 고친 글";
  button(byClass(env.root, "editor-issue")[0], "이 변경 적용").listeners.click();
  assert.equal(byName(env.root, "body").value, "내가 고친 글");
  assert.match(byClass(env.root, "editor-issue")[0].textContent, /다시 점검/);
});

test("겹쳐 나타나는 짧은 발췌도 위치가 모호하면 적용 버튼을 만들지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  byName(env.root, "body").value = "aaaa";
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [{ excerpt: "aaa", reason: "확인", suggestion: "bbb" }] }));
  await done;
  assert.equal(button(byClass(env.root, "editor-issue")[0], "이 변경 적용"), undefined);
});

test("검토 뒤 사람이 원문을 바꾸면 같은 발췌가 남아도 낡은 제안은 적용하지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [{ excerpt: "기존 본문", reason: "확인", suggestion: "새 본문" }] }));
  await done;
  byName(env.root, "body").value = "내가 추가한 문장. 기존 본문";
  button(byClass(env.root, "editor-issue")[0], "이 변경 적용").listeners.click();
  assert.equal(byName(env.root, "body").value, "내가 추가한 문장. 기존 본문");
  assert.match(byClass(env.root, "editor-issue-state")[0].textContent, /다시 점검/);
});

test("서로 다른 두 변경은 각각 선택해 같은 초안에 순서대로 적용할 수 있다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues: [
    { excerpt: "기존", reason: "확인", suggestion: "새" },
    { excerpt: "본문", reason: "확인", suggestion: "내용" },
  ] }));
  await done;
  const [first, second] = byClass(env.root, "editor-issue");
  button(first, "이 변경 적용").listeners.click();
  button(second, "이 변경 적용").listeners.click();
  assert.equal(byName(env.root, "body").value, "새 내용");
});

const EDIT = "#/posts/" + "a".repeat(24) + "/edit";
async function reviewed(body, issues) {
  const env = await page(EDIT);
  byName(env.root, "body").value = body;
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, issues }));
  await done;
  return env;
}
const issueAt = (env, i) => byClass(env.root, "editor-issue")[i];
const press = (env, i, label) => button(issueAt(env, i), label).listeners.click();

test("각 지적은 원문/제안 Markdown과 짧은 이유를 나란히 보이고, 카드 클릭이 아니라 이 변경 적용 버튼으로만 바꾼다", async () => {
  const env = await reviewed("**굵은** 원문", [{ excerpt: "**굵은**", reason: "강조 확인", suggestion: "_기울임_" }]);
  const change = issueAt(env, 0);
  assert.equal(change.listeners.click, undefined);
  const [before, after] = byClass(change, "editor-diff")[0].children;
  assert.match(before.textContent, /원문[\s\S]*\*\*굵은\*\*/);
  assert.match(after.textContent, /제안[\s\S]*_기울임_/);
  assert.match(byClass(change, "editor-issue-reason")[0].textContent, /^이유: 강조 확인$/);
  assert.equal(byName(env.root, "body").value, "**굵은** 원문");
  press(env, 0, "이 변경 적용");
  assert.equal(byName(env.root, "body").value, "_기울임_ 원문");
  assert.equal(env.pending.length, 2); // 저장 전까지 서버 요청 없음
});

test("적용한 변경 한 건만 되돌리고, 되돌린 뒤 다시 적용할 수 있다", async () => {
  const env = await reviewed("가 나 다", [{ excerpt: "나", reason: "r", suggestion: "NA" }]);
  const toggle = button(issueAt(env, 0), "이 변경 적용");
  toggle.listeners.click();
  assert.equal(byName(env.root, "body").value, "가 NA 다");
  assert.equal(toggle.textContent, "되돌리기");
  assert.match(byClass(issueAt(env, 0), "editor-issue-state")[0].textContent, /적용됨/);
  toggle.listeners.click();
  assert.equal(byName(env.root, "body").value, "가 나 다");
  assert.equal(toggle.textContent, "이 변경 적용");
  assert.match(byClass(issueAt(env, 0), "editor-issue-state")[0].textContent, /되돌렸습니다/);
  toggle.listeners.click();
  assert.equal(byName(env.root, "body").value, "가 NA 다");
  assert.equal(env.pending.length, 2);
});

test("적용·미적용 건수를 간결하게 보이고 적용·되돌리기를 따라 갱신한다(적용할 수 없는 지적도 미적용)", async () => {
  const env = await reviewed("가 나 다", [
    { excerpt: "가", reason: "r", suggestion: "GA" },
    { excerpt: "나", reason: "r", suggestion: "NA" },
    { excerpt: "없는 구절", reason: "r", suggestion: "x" },
  ]);
  const count = () => byClass(env.root, "editor-issue-count")[0].textContent;
  assert.equal(count(), "적용 0건 · 미적용 3건");
  press(env, 1, "이 변경 적용");
  assert.equal(count(), "적용 1건 · 미적용 2건");
  press(env, 0, "이 변경 적용");
  assert.equal(count(), "적용 2건 · 미적용 1건");
  press(env, 1, "되돌리기");
  assert.equal(count(), "적용 1건 · 미적용 2건");
});

test("길이가 다른 여러 변경을 역순으로 적용하고 가운데 한 건만 되돌려도 다른 적용은 유지되며 다시 적용된다", async () => {
  const env = await reviewed("A1 B2 C3", [
    { excerpt: "A1", reason: "r", suggestion: "alpha-one" },
    { excerpt: "B2", reason: "r", suggestion: "b" },
    { excerpt: "C3", reason: "r", suggestion: "gamma-three" },
  ]);
  const body = () => byName(env.root, "body").value;
  press(env, 2, "이 변경 적용");
  press(env, 0, "이 변경 적용");
  press(env, 1, "이 변경 적용");
  assert.equal(body(), "alpha-one b gamma-three");
  press(env, 1, "되돌리기");
  assert.equal(body(), "alpha-one B2 gamma-three");
  press(env, 0, "되돌리기");
  assert.equal(body(), "A1 B2 gamma-three");
  press(env, 1, "이 변경 적용");
  assert.equal(body(), "A1 b gamma-three");
});

test("적용 뒤 사람이 본문을 고치면 되돌리기·추가 적용이 추측으로 덮어쓰지 않고 재점검·직접 수정을 안내한다", async () => {
  const env = await reviewed("가 나 다", [
    { excerpt: "가", reason: "r", suggestion: "GA" },
    { excerpt: "다", reason: "r", suggestion: "DA" },
  ]);
  press(env, 0, "이 변경 적용");
  const body = byName(env.root, "body");
  body.value += " 내가 쓴 문장"; // 적용 구간 밖의 수동 편집도 위치 추측 근거로 쓰지 않는다
  press(env, 0, "되돌리기");
  press(env, 1, "이 변경 적용");
  assert.equal(body.value, "GA 나 다 내가 쓴 문장");
  for (const i of [0, 1]) assert.match(byClass(issueAt(env, i), "editor-issue-state")[0].textContent, /직접 바뀌어[\s\S]*다시 점검/);
  assert.equal(byClass(env.root, "editor-issue-count")[0].textContent, "적용 1건 · 미적용 1건");
  assert.ok(button(issueAt(env, 0), "되돌리기")); // 상태를 거짓으로 바꾸지 않는다
});

test("원문 구간이 겹치는 제안은 먼저 적용한 변경을 되돌리기 전까지 적용하지 않고, 되돌린 뒤에는 적용된다", async () => {
  const env = await reviewed("ab", [
    { excerpt: "ab", reason: "r", suggestion: "aab" },
    { excerpt: "b", reason: "r", suggestion: "Z" }, // 적용한 문구 안에 같은 글자가 우연히 다시 나타나도 건드리지 않는다
  ]);
  const body = byName(env.root, "body");
  press(env, 0, "이 변경 적용");
  press(env, 1, "이 변경 적용");
  assert.equal(body.value, "aab");
  assert.match(byClass(issueAt(env, 1), "editor-issue-state")[0].textContent, /변경 1과 겹쳐[\s\S]*되돌리거나 직접/);
  assert.ok(button(issueAt(env, 1), "이 변경 적용"));
  press(env, 0, "되돌리기");
  assert.equal(body.value, "ab");
  press(env, 1, "이 변경 적용");
  assert.equal(body.value, "aZ");
  assert.equal(byClass(env.root, "editor-issue-count")[0].textContent, "적용 1건 · 미적용 1건");
});

for (const [name, newline] of [["LF", "\n"], ["CRLF", "\r\n"], ["단독 CR", "\r"]]) {
  test(`${name} 줄바꿈 제안도 적용→되돌리기→재적용 뒤 다음 변경을 적용하고, 직접 편집은 막는다`, async () => {
    const env = await reviewed("A B", [
      { excerpt: "A", reason: "r", suggestion: `x${newline}y` },
      { excerpt: "B", reason: "r", suggestion: "Z" },
    ]);
    const body = byName(env.root, "body");
    const toggle = button(issueAt(env, 0), "이 변경 적용");
    toggle.listeners.click();
    assert.equal(body.value, "x\ny B"); // textarea는 줄바꿈을 LF로 저장한다
    toggle.listeners.click();
    assert.equal(body.value, "A B");
    toggle.listeners.click();
    press(env, 1, "이 변경 적용");
    assert.equal(body.value, "x\ny Z");
    assert.equal(byClass(env.root, "editor-issue-count")[0].textContent, "적용 2건 · 미적용 0건");
    body.value = "x\ny Z!";
    toggle.listeners.click();
    assert.equal(body.value, "x\ny Z!");
    assert.match(byClass(issueAt(env, 0), "editor-issue-state")[0].textContent, /직접 바뀌어/);
  });
}

// 제안을 기다리는 동안 초안을 고칠 수 없다(제안은 요청 시점 초안 기준). 텍스트는 readOnly(포커스·제출 유지), 첨부는 disabled.
const lockState = (root) => [byName(root, "title").readOnly, byName(root, "body").readOnly, tagField(root).readOnly,
  all(root, n => n.id === "p-image")[0].disabled].map(Boolean);

test("수정 화면은 AI 제안을 기다리는 동안 제목·본문·태그·첨부를 막고 이유를 알리며, 응답 뒤 다시 편집할 수 있다", async () => {
  const env = await page(EDIT);
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
  const done = button(env.root, "AI 제안 받기").listeners.click();
  assert.deepEqual(lockState(env.root), [true, true, true, true]);
  assert.ok(!byName(env.root, "body").disabled);
  assert.match(byClass(env.root, "editor-ai-status")[0].textContent, /AI 제안을 기다리는 동안에는 편집할 수 없습니다/);
  env.pending[1].resolve(ok(suggestion));
  await done;
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
});

test("수정 화면 AI 제안이 실패해도 입력 잠금을 푼다", async () => {
  const env = await page(EDIT);
  const done = button(env.root, "AI 제안 받기").listeners.click();
  assert.deepEqual(lockState(env.root), [true, true, true, true]);
  env.pending[1].resolve(ok({ error: { message: "AI 일시 실패" } }, 503));
  await done;
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
});

test("업로드 중 AI 제안을 받으면 업로드가 끝나도 제안 응답 전까지 첨부를 막고, 제안이 먼저 끝나도 업로드 중 첨부는 막힌 채 둔다", async () => {
  const env = await page(EDIT);
  const image = all(env.root, n => n.id === "p-image")[0];
  image.files = [{ name: "a.png" }];
  image.listeners.change();
  const ai = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ url: "/uploads/" + "a".repeat(32) + ".png" }, 201)); // 업로드 먼저 끝남
  await tick();
  assert.equal(image.disabled, true); // 아직 제안 대기 중
  env.pending[2].resolve(ok(suggestion));
  await ai;
  assert.equal(image.disabled, false);
  image.files = [{ name: "b.png" }];
  image.listeners.change(); // 이번엔 업로드 중에 제안이 먼저 끝난다
  const ai2 = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[4].resolve(ok(suggestion));
  await ai2;
  assert.equal(image.disabled, true); // 업로드 중이라 막힌 채
  env.pending[3].resolve(ok({ url: "/uploads/" + "b".repeat(32) + ".png" }, 201));
  await tick();
  assert.equal(image.disabled, false);
});
