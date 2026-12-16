// 글 작성·수정 2열 작업 공간(와이어프레임): 왼쪽 본문, 오른쪽 제목·태그·수정 제안·하단 동작. 문서 스크롤 없이 내부 스크롤.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { setup, byName, byClass, all, ok, tick, tagChips, tagField } = require("./helpers/fake-dom.cjs");

const POST = "a".repeat(24);
const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];
const form = (root) => all(root, n => n.tag === "form")[0];
const submit = (root) => form(root).listeners.submit({ preventDefault() {} });
const within = (node, cls) => { for (let p = node.parentElement; p; p = p.parentElement) if ((p.className || "").split(" ").includes(cls)) return true; return false; };
const suggestion = { title: "인덱스", tags: ["DB"], existing_tags: [], tag_evidence: { DB: "본문" },
  issues: [{ excerpt: "본문", reason: "이유", suggestion: "내용" }] };

async function edit() {
  const env = await setup(`#/posts/${POST}/edit`);
  env.pending[0].resolve(ok({ id: POST, title: "원제", body: "기존 본문", tags: ["C,C++"] }));
  await tick();
  return env;
}

test("작성·수정 폼은 왼쪽 본문·첨부와 오른쪽 제목·태그·수정 제안 상자, 하단 동작으로 나뉜다", async () => {
  for (const env of [await setup("#/new"), await edit()]) {
    const main = byClass(env.root, "editor-main")[0], side = byClass(env.root, "editor-side")[0];
    assert.ok(main && side);
    for (const name of ["body"]) assert.ok(within(byName(env.root, name), "editor-main"));
    assert.ok(within(all(env.root, n => n.id === "p-image")[0], "editor-main"));
    assert.ok(within(byName(env.root, "title"), "editor-side"));
    assert.ok(within(tagField(env.root), "editor-side"));
    assert.ok(within(byClass(env.root, "editor-tag-chips")[0], "editor-side"));
    assert.ok(within(byClass(env.root, "editor-suggestions")[0], "editor-review-box"));
    assert.ok(within(byClass(env.root, "editor-review-box")[0], "editor-side"));
    assert.ok(within(all(env.root, n => n.tag === "button" && n.type === "submit")[0], "editor-footer"));
  }
});

test("새 글은 점검 전 제목·태그 자리에 비어 있음을 밝힌 자리표시를 두고 진행 중과 구분한다", async () => {
  const env = await setup("#/new");
  const placeholder = byClass(env.root, "editor-meta-placeholder")[0];
  assert.ok(placeholder && !placeholder.hidden);
  assert.match(placeholder.textContent, /AI 점검 후/);
  assert.equal(byClass(env.root, "editor-meta-fields")[0].hidden, true);
  const box = byClass(env.root, "editor-review-box")[0];
  assert.match(byClass(box, "editor-review-empty")[0].textContent, /AI 점검하기/);
  assert.equal(box.getAttribute("aria-busy"), null);
  byName(env.root, "body").value = "본문";
  submit(env.root);
  assert.equal(box.getAttribute("aria-busy"), "true"); // 실제 요청 중일 때만 진행 중
  env.pending[0].resolve(ok({ error: { message: "실패" } }, 503));
  await tick();
  assert.equal(box.getAttribute("aria-busy"), null);
  assert.ok(!placeholder.hidden);
});

test("새 글 점검 뒤 같은 제목·태그 입력이 오른쪽 위 제자리에서 열리고 문서 스크롤 없이 제안 상자에 포커스한다(결과 제목 없음)", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submit(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  const fields = byClass(env.root, "editor-meta-fields")[0];
  assert.equal(fields.hidden, false);
  assert.equal(fields.parentElement, byClass(env.root, "editor-side")[0]);
  assert.equal(byClass(env.root, "editor-meta-placeholder")[0].hidden, true);
  assert.equal(all(env.root, n => n.name === "title").length, 1);
  const box = byClass(env.root, "editor-suggestions")[0];
  assert.equal(all(box, n => n.tag === "h2").length, 0); // 상자 머리의 '수정 제안'과 겹치는 결과 제목은 두지 않는다
  assert.equal(box.focused, true);
  assert.notEqual(box.scrolledIntoView, true);
  assert.match(byClass(env.root, "editor-step-status")[0].textContent, /아직 저장되지 않았습니다/);
  assert.equal(form(env.root).dataset.pane, "review"); // 좁은 화면은 검토 화면으로 전환
});

test("수정 화면은 기존 제목·태그를 바로 보이고 제안 영역만 비워 두며, 제안 뒤에도 문서를 스크롤하지 않는다", async () => {
  const env = await edit();
  assert.equal(byName(env.root, "title").value, "원제");
  assert.deepEqual(tagChips(env.root), ["C,C++"]);
  assert.equal(byClass(env.root, "editor-meta-placeholder").length, 0);
  assert.match(byClass(env.root, "editor-review-empty")[0].textContent, /AI 제안 받기/);
  assert.ok(within(button(env.root, "AI 제안 받기"), "editor-footer"));
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion));
  await done;
  const box = byClass(env.root, "editor-suggestions")[0];
  assert.equal(all(box, n => n.tag === "h2").length, 0);
  assert.equal(box.tabIndex, -1);
  assert.equal(box.focused, true);
  assert.notEqual(box.scrolledIntoView, true);
  assert.equal(byName(env.root, "title").value, "원제");
  assert.equal(form(env.root).dataset.pane, "review");
});

// 점검 전후 행 수·높이가 같도록 제목·태그는 레이블과 입력(자리표시)이 같은 행에 있다.
const rowsOf = (node) => node.children.map(r => [r.className, r.children.map(c => c.className.split(" ")[0] || c.tag)]);
test("제목·태그는 레이블과 입력칸이 같은 행이고, 새 글 자리표시도 같은 행 구조라 점검 전후 행 수가 같다", async () => {
  const env = await setup("#/new");
  const placeholder = byClass(env.root, "editor-meta-placeholder")[0], fields = byClass(env.root, "editor-meta-fields")[0];
  // 입력 칸(자리표시) 칸에는 입력과, 태그는 그 바로 아래 보조 안내가 함께 있다.
  const cells = (node) => node.children.map(r => r.children[1].children.map(c => c.className.split(" ")[0] || c.tag));
  assert.deepEqual(rowsOf(fields), [["editor-meta-row", ["editor-meta-label", "editor-meta-control"]], ["editor-meta-row", ["editor-meta-label", "editor-meta-control"]]]);
  assert.deepEqual(rowsOf(placeholder), rowsOf(fields));
  // 수정 Task 8: 태그 칸은 새 태그 입력+추가 줄, 보조 안내, 고른 칩, 기존 태그 드롭다운 순이다.
  assert.deepEqual(cells(fields), [["input"], ["editor-tag-add", "editor-field-note", "editor-tag-chips", "editor-tag-existing"]]);
  assert.deepEqual(cells(placeholder), [["editor-skeleton-field"], ["editor-skeleton-field", "editor-field-note"]]);
  assert.deepEqual(fields.children.map(r => r.children[0].children[0].textContent), ["제목", "Page Flags"]);
  assert.deepEqual(placeholder.children.map(r => r.children[0].children[0].textContent), ["제목", "Page Flags"]);
  // 레이블은 이름 한 줄뿐: 보조 안내는 입력칸 아래로 옮겼다.
  assert.deepEqual([...fields.children, ...placeholder.children].map(r => r.children[0].textContent), ["제목", "Page Flags", "제목", "Page Flags"]);
  assert.deepEqual(fields.children.map(r => r.children[0].htmlFor), ["p-title", "p-tags"]);
  const edited = await edit();
  assert.deepEqual(rowsOf(byClass(edited.root, "editor-meta-fields")[0]), rowsOf(fields));
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /\.editor-meta-row \{[^}]*display: grid;[^}]*grid-template-columns:/);
  // 입력칸과 자리표시는 같은 높이 규칙을 공유한다(점검 전후 높이 동일)
  assert.match(css, /\.editor-form \.editor-meta-row input, \.editor-meta-row \.editor-skeleton-field \{[^}]*height:/);
});

test("태그 보조 안내는 태그 입력칸 바로 아래에 늘 보이고 aria-describedby로 연결되며, 점검 전 자리표시 아래에도 같은 안내가 있다", async () => {
  for (const env of [await setup("#/new"), await edit()]) {
    const input = tagField(env.root), row = input.parentElement; // 새 태그 입력+추가 버튼 줄
    const note = all(env.root, n => n.id === "p-tags-hint")[0];
    assert.ok(note && !note.hidden);
    assert.match(note.textContent, /^최대 3개, 30자 이하/);
    assert.equal(row.className, "editor-tag-add");
    assert.equal(note.parentElement, row.parentElement);
    assert.equal(note.parentElement.children.indexOf(note), note.parentElement.children.indexOf(row) + 1);
    assert.equal(input.getAttribute("aria-describedby"), "p-tags-hint");
    assert.equal(byClass(all(env.root, n => n.tag === "label" && n.htmlFor === "p-tags")[0], "field-hint").length, 0);
  }
  const placeholder = byClass((await setup("#/new")).root, "editor-meta-placeholder")[0];
  assert.match(byClass(placeholder, "editor-field-note")[0].textContent, /최대 3개, 30자 이하/);
});

test("하단 상태·경고·오류 문구와 제안 상자 빈 상태 안내는 어절 단위로 줄을 바꾼다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /\.editor-footer p, \.editor-review-empty \{[^}]*word-break: keep-all;[^}]*overflow-wrap: anywhere;[^}]*text-wrap: pretty/);
});

test("좁은 화면용 본문/검토 전환 버튼은 aria-pressed와 폼 상태를 함께 바꾸고, 직접 입력은 검토 화면의 제목으로 간다", async () => {
  const env = await setup("#/new");
  const f = form(env.root);
  const [toBody, toReview] = byClass(env.root, "editor-pane-switch")[0].children;
  assert.equal(f.dataset.pane, "body");
  assert.equal(toBody.getAttribute("aria-pressed"), "true");
  toReview.listeners.click();
  assert.equal(f.dataset.pane, "review");
  assert.equal(toReview.getAttribute("aria-pressed"), "true");
  assert.equal(toBody.getAttribute("aria-pressed"), "false");
  toBody.listeners.click();
  button(env.root, "직접 입력").listeners.click();
  assert.equal(f.dataset.pane, "review");
  assert.equal(byName(env.root, "title").focused, true);
});

test("브라우저 필수 입력 검사가 숨은 칸에서 걸리면 그 칸이 있는 화면으로 전환한다", async () => {
  const env = await edit();
  const f = form(env.root);
  f.dataset.pane = "body";
  f.listeners.invalid({ target: byName(env.root, "title") });
  assert.equal(f.dataset.pane, "review");
  f.listeners.invalid({ target: byName(env.root, "body") });
  assert.equal(f.dataset.pane, "body");
});

test("작성·수정 화면에서만 문서 스크롤을 막고 본문 칸·제안 상자만 내부 스크롤하며 오른쪽 열 전체는 스크롤하지 않는다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /html:has\(main\[data-view="new"\]\), html:has\(main\[data-view="edit"\]\) \{[^}]*overflow: hidden/);
  assert.match(css, /main\[data-view="edit"\], main\[data-view="new"\] \{[^}]*height: calc\(100dvh - var\(--header-height\)\)/);
  assert.match(css, /\.editor-form #p-body \{[^}]*overflow-y: auto/);
  assert.match(css, /\.editor-review-box \.editor-suggestions \{[^}]*overflow-y: auto/);
  assert.match(css, /\.editor-suggestions:not\(:empty\) \+ \.editor-review-empty \{[^}]*display: none/);
  const side = css.match(/\.editor-side \{([^}]*)\}/)[1];
  assert.match(side, /overflow: hidden/);
  assert.doesNotMatch(side, /overflow-y: auto/);
  assert.match(css, /\.editor-review-box \{[^}]*min-height: 0/); // 열 높이를 넘지 않게 상자가 줄고 그 안만 스크롤
  assert.match(css, /\.editor-form\[data-pane="body"\] \.editor-side/);
  assert.match(css, /\.editor-form\[data-pane="review"\] \.editor-main/);
});

// 오른쪽 열은 스크롤하지 않는다: 결과가 와도 열 스크롤은 그대로, 제안 상자만 맨 위(결과 제목)로 둔다.
for (const screen of ["new", "edit"]) {
  test(`${screen} 점검 결과는 오른쪽 열을 스크롤하지 않고 제안 상자만 맨 위로 둔 채 제안 상자에 포커스한다`, async () => {
    const env = screen === "new" ? await setup("#/new") : await edit();
    const sideEl = byClass(env.root, "editor-side")[0], sugEl = byClass(env.root, "editor-suggestions")[0];
    sideEl.scrollTop = 0; sugEl.scrollTop = 120;
    // 결과 제목이 열 보이는 범위 아래에 있는 측정값에서도(이전 구현은 이때 열을 내렸다) 열은 움직이지 않는다.
    sideEl.rect = { top: 220, bottom: 401 }; byClass(env.root, "editor-review-box")[0].rect = { top: 430, bottom: 600 };
    const realReplace = sugEl.replaceChildren.bind(sugEl);
    sugEl.replaceChildren = (...c) => { realReplace(...c); if (c[0]) c[0].rect = { top: 448, bottom: 468 }; };
    if (screen === "new") { byName(env.root, "body").value = "본문"; submit(env.root); env.pending[0].resolve(ok(suggestion)); await tick(); }
    else { const d = button(env.root, "AI 제안 받기").listeners.click(); env.pending[1].resolve(ok(suggestion)); await d; }
    assert.equal(sideEl.scrollTop, 0);
    assert.equal(sugEl.scrollTop, 0);
    assert.equal(sugEl.focused, true);
    assert.notEqual(sugEl.scrolledIntoView, true);
  });
}

test("좁은 화면에서 본문 칸·첨부가 행 높이를 넘으면 하단 동작 위로 넘치지 않고 왼쪽 칸 안에서 스크롤한다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /\.editor-main \{[^}]*overflow-y: auto/);
});

// 하단 상태 줄에 서로 다른 메시지를 이어 붙일 때는 메시지마다 새 줄에서 시작한다(한 메시지 안은 나누지 않는다).
const stepStatus = (root) => byClass(root, "editor-step-status")[0].textContent;
const aiStatus = (root) => byClass(root, "editor-ai-status")[0].textContent;
test("새 글 점검 대기 중 상태와 잠금 안내는 각자 한 줄로 나뉜다", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submit(env.root);
  assert.equal(stepStatus(env.root), "AI가 제목·Page Flags와 내용을 점검하는 중… 아직 저장되지 않습니다.\nAI 제안을 기다리는 동안에는 편집할 수 없습니다.");
});
test("새 글 점검 완료는 완료·미저장 안내 한 줄만 보인다", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submit(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.equal(stepStatus(env.root), "AI 점검 완료 · 아직 저장되지 않았습니다.");
});
test("새 글 점검 실패 시 서버 오류 문구만 보인다", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "본문";
  submit(env.root);
  env.pending[0].resolve(ok({ error: { message: "AI 제안 기능이 꺼져 있습니다." } }, 503));
  await tick();
  assert.equal(stepStatus(env.root), "AI 제안 기능이 꺼져 있습니다.");
});
test("수정 화면 제안 대기 중 상태와 잠금 안내는 각자 한 줄로 나뉜다", async () => {
  const env = await edit();
  button(env.root, "AI 제안 받기").listeners.click();
  assert.equal(aiStatus(env.root), "제안을 만드는 중…\nAI 제안을 기다리는 동안에는 편집할 수 없습니다.");
});
test("하단 상태 문구는 메시지 사이 줄바꿈을 그대로 보인다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /\.editor-step-status, \.editor-footer \.editor-ai-status \{[^}]*white-space: pre-line/);
});

// .editor-form은 게시글 보기 AI 질문·#/ask·학습 가이드 답 제출 폼도 함께 쓴다: 작성 화면 2열 배치는 작성·수정 화면 폼에만 건다.
test("작성 화면 2열 grid 배치 규칙은 작성·수정 화면(main[data-view=new|edit]) 안의 폼에만 적용된다", () => {
  const css = fs.readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter(([, sel, body]) => /(^|[\s,>])\.editor-form(?![-\w])/.test(sel) && /display: grid|grid-template/.test(body));
  assert.ok(rules.length >= 2); // 넓은 화면·좁은 화면 배치
  for (const [, sel] of rules) {
    for (const part of sel.split(",").map(x => x.trim()).filter(x => /\.editor-form(?![-\w])/.test(x))) {
      assert.match(part, /^main\[data-view="(new|edit)"\] \.editor-form/, `범위 밖으로 번지는 선택자: ${part}`);
    }
  }
});
