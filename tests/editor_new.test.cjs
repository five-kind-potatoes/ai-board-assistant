// 새 글(#/new) 2단계 작성: 본문 → 첫 저장 동작은 AI 점검만(POST 없음) → 제목·태그를 채워 고친 뒤 다시 저장해야 POST.
const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick, tagChips, tagField, addTag, removeTag } = require("./helpers/fake-dom.cjs");

const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];
const submitButton = (root) => all(root, n => n.tag === "button" && n.type === "submit")[0];
const form = (root) => all(root, n => n.tag === "form")[0];
const submitForm = (root) => form(root).listeners.submit({ preventDefault() {} });
const metaFields = (root) => byClass(root, "editor-meta-fields")[0];
const urls = (env) => env.pending.map(p => p.url);
const suggestion = { title: "인덱스", tags: ["DB", "C,C++"], existing_tags: ["DB"],
  tag_evidence: { DB: "B+ 트리", "C,C++": "본문" }, issues: [{ excerpt: "본문", reason: "확인할 이유", suggestion: "권고" }] };

async function draft(text = "B+ 트리 본문") {
  const env = await setup("#/new");
  byName(env.root, "body").value = text;
  return env;
}

test("새 글은 처음에 본문만 받고 제목·태그 입력을 숨기며 첫 단계 버튼과 직접 입력 경로를 안내한다", async () => {
  const env = await setup("#/new");
  assert.equal(metaFields(env.root).hidden, true);
  assert.equal(byName(env.root, "title").required, false); // 숨긴 필수 입력이 브라우저 제출을 막지 않게
  assert.equal(submitButton(env.root).textContent, "AI 점검하기");
  assert.ok(button(env.root, "직접 입력"));
  assert.equal(button(env.root, "AI 제안 받기"), undefined); // 수동 제안 버튼은 수정 화면 전용
  assert.equal(byClass(env.root, "editor-rail").length, 0);
  assert.match(byClass(env.root, "editor-review-empty")[0].textContent, /저장되지 않습니다/);
});

test("첫 저장 동작은 AI 제안만 요청하고 글을 저장하지 않으며 중복 제출을 막는다", async () => {
  const env = await draft();
  submitForm(env.root);
  assert.deepEqual(urls(env), ["/api/editor/suggest"]);
  assert.deepEqual(JSON.parse(env.pending[0].opts.body), { title: "", body: "B+ 트리 본문" });
  // 포커스된 버튼을 disabled로 만들면 브라우저가 포커스를 body로 떨어뜨린다(390px 실측): aria-disabled로 알리고 핸들러가 막는다.
  assert.ok(!submitButton(env.root).disabled);
  assert.equal(submitButton(env.root).getAttribute("aria-disabled"), "true");
  submitForm(env.root); // 대기 중 다시 제출해도 두 번째 요청을 보내지 않는다
  assert.deepEqual(urls(env), ["/api/editor/suggest"]);
});

test("빈 본문이면 AI 요청 없이 본문 입력을 안내한다", async () => {
  const env = await draft("   ");
  submitForm(env.root);
  assert.equal(env.pending.length, 0);
  assert.match(byClass(env.root, "editor-step-status")[0].textContent, /본문을 먼저/);
});

test("제안을 받으면 제목·태그를 AI 값으로 채워 수정할 수 있게 하고, 다시 저장해야 고친 값으로 POST한다", async () => {
  const env = await draft();
  submitForm(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  const title = byName(env.root, "title");
  assert.equal(metaFields(env.root).hidden, false);
  assert.equal(title.required, true);
  assert.equal(title.value, "인덱스");
  assert.deepEqual(tagChips(env.root), ["DB", "C,C++"]); // 쉼표가 든 태그도 칩 하나
  // 제안 상자로 포커스만 옮긴다. 문서 스크롤은 하지 않는다(2열 작업 공간, editor_layout.test.cjs).
  const box = byClass(env.root, "editor-suggestions")[0];
  assert.equal(box.tabIndex, -1);
  assert.equal(box.focused, true);
  assert.notEqual(box.scrolledIntoView, true);
  assert.notEqual(title.focused, true);
  assert.equal(submitButton(env.root).textContent, "최종 저장");
  assert.ok(!submitButton(env.root).disabled);
  assert.equal(button(env.root, "직접 입력"), undefined);
  assert.equal(byName(env.root, "body").value, "B+ 트리 본문"); // 본문은 자동 수정하지 않는다
  const panel = byClass(env.root, "editor-suggestions")[0];
  // 제안 상자에는 내용 수정 제안만: 추천 태그 목록·기존/새 표시·근거·주의 문구를 두지 않는다(태그는 입력칸에만 채운다).
  assert.deepEqual(byClass(panel, "editor-suggestion-section").map(s => all(s, n => n.tag === "h3")[0].textContent), ["내용 변경 검토"]);
  assert.equal(byClass(panel, "editor-tag-evidence").length, 0);
  assert.equal(byClass(panel, "editor-tag-options").length, 0);
  assert.doesNotMatch(panel.textContent, /추천 태그|관련성은 직접 확인|기존 태그|새 태그|B\+ 트리$|DB/);
  assert.match(panel.textContent, /확인할 이유/);
  assert.equal(byClass(env.root, "editor-step-status")[0].textContent, "AI 점검 완료 · 아직 저장되지 않았습니다.");
  assert.deepEqual(urls(env), ["/api/editor/suggest"]); // 아직 저장하지 않았다
  submitForm(env.root); // 채운 값 그대로 저장하면 쉼표가 든 태그도 쪼개지지 않는다
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "인덱스", body: "B+ 트리 본문", tags: ["DB", "C,C++"] });
});

test("채운 제목·태그와 본문을 사람이 고친 값으로 저장한다", async () => {
  const env = await draft();
  submitForm(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  byName(env.root, "title").value = "B+ 트리 인덱스";
  for (const tag of tagChips(env.root)) removeTag(env.root, tag);
  addTag(env.root, "데이터베이스");
  byName(env.root, "body").value = "고친 본문";
  submitForm(env.root);
  assert.equal(env.pending[1].url, "/api/posts");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "B+ 트리 인덱스", body: "고친 본문", tags: ["데이터베이스"] });
});

test("AI 실패(503)면 첫 단계에 머물러 본문을 보존하고 재시도·직접 입력을 할 수 있다", async () => {
  const env = await draft();
  submitForm(env.root);
  env.pending[0].resolve(ok({ error: { message: "AI 제안 기능이 꺼져 있습니다." } }, 503));
  await tick();
  assert.equal(metaFields(env.root).hidden, true);
  assert.equal(byName(env.root, "body").value, "B+ 트리 본문");
  assert.ok(!submitButton(env.root).disabled);
  assert.equal(submitButton(env.root).getAttribute("aria-disabled"), null);
  assert.equal(submitButton(env.root).textContent, "AI 점검하기");
  assert.equal(byClass(env.root, "editor-step-status")[0].textContent, "AI 제안 기능이 꺼져 있습니다."); // 서버 오류 문구만
  submitForm(env.root);
  assert.deepEqual(urls(env), ["/api/editor/suggest", "/api/editor/suggest"]);
});

test("요청 중 본문이 바뀌면 낡은 제안을 버리고 첫 단계에서 다시 점검하게 한다", async () => {
  const env = await draft();
  submitForm(env.root);
  byName(env.root, "body").value = "더 쓴 본문";
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.equal(metaFields(env.root).hidden, true);
  assert.equal(byName(env.root, "title").value, "");
  assert.equal(byName(env.root, "body").value, "더 쓴 본문");
  assert.equal(byClass(env.root, "editor-suggestions")[0].children.length, 0);
  assert.match(byClass(env.root, "editor-step-status")[0].textContent, /본문이 바뀌었습니다/);
  assert.ok(!submitButton(env.root).disabled);
});

test("직접 입력은 요청·저장 없이 빈 제목·태그를 열고, 늦게 온 AI 제안은 사용자의 입력을 덮지 않는다", async () => {
  const env = await draft();
  submitForm(env.root);
  button(env.root, "직접 입력").listeners.click();
  assert.equal(metaFields(env.root).hidden, false);
  assert.equal(byName(env.root, "title").focused, true);
  assert.equal(submitButton(env.root).textContent, "최종 저장");
  assert.ok(!submitButton(env.root).disabled);
  byName(env.root, "title").value = "직접 쓴 제목";
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.equal(byName(env.root, "title").value, "직접 쓴 제목");
  assert.deepEqual(tagChips(env.root), []);
  assert.deepEqual(urls(env), ["/api/editor/suggest"]);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "직접 쓴 제목", body: "B+ 트리 본문", tags: [] });
});

test("AI 응답 전에 다른 화면으로 가면 늦은 제안을 반영하지 않는다", async () => {
  const env = await draft();
  const oldTitle = byName(env.root, "title"), oldFields = metaFields(env.root);
  submitForm(env.root);
  env.location.hash = "#/list";
  const route = env.module("main.js").route();
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.equal(oldTitle.value, ""); // 떠난 화면의 폼에 늦은 제안을 채우지 않는다
  assert.equal(oldFields.hidden, true);
  env.pending[1].resolve(ok({ posts: [] }));
  await route;
  assert.equal(all(env.root, n => n.name === "title").length, 0);
});

test("점검 결과는 완료·미저장을 알리고, 제목·태그 입력은 한 벌만 두며 추천 제목을 다시 나열하지 않는다", async () => {
  const env = await draft();
  submitForm(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.equal(all(panel, n => n.tag === "h2").length, 0); // 완료·미저장은 결과 제목 대신 하단 상태 문구로 알린다
  assert.match(byClass(env.root, "editor-step-status")[0].textContent, /AI 점검 완료[\s\S]*아직 저장되지 않았습니다/);
  assert.equal(all(env.root, n => n.name === "title").length, 1);
  assert.equal(all(env.root, n => n.id === "p-tags").length, 1);
  assert.equal(button(panel, "제목·태그 고치기"), undefined);
  assert.equal(all(panel, n => n.tag === "dt").length, 0);
});


test("새 글 점검 결과에서도 이 변경 적용·되돌리기를 쓰고, 수동 편집 충돌은 직접 수정으로 안내한다(재점검 버튼 없음)", async () => {
  const env = await draft("B+ 트리 본문");
  submitForm(env.root);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  const change = byClass(env.root, "editor-issue")[0];
  const body = byName(env.root, "body");
  button(change, "이 변경 적용").listeners.click();
  assert.equal(body.value, "B+ 트리 권고");
  body.value = "B+ 트리 권고 추가";
  button(change, "되돌리기").listeners.click();
  assert.equal(body.value, "B+ 트리 권고 추가");
  const state = byClass(change, "editor-issue-state")[0].textContent;
  assert.match(state, /직접 고쳐/);
  assert.doesNotMatch(state, /AI 제안 받기/);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { title: "인덱스", body: "B+ 트리 권고 추가", tags: ["DB", "C,C++"] });
});

test("지적이 없으면 새 글 결과는 빈 상태만 보이고 건수·적용 버튼을 만들지 않는다", async () => {
  const env = await draft();
  submitForm(env.root);
  env.pending[0].resolve(ok({ ...suggestion, issues: [] }));
  await tick();
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.match(panel.textContent, /지적한 내용이 없습니다/);
  assert.equal(byClass(panel, "editor-issue-count").length, 0);
  assert.equal(button(panel, "이 변경 적용"), undefined);
});

// 점검을 기다리는 동안 본문·첨부를 고칠 수 없다. 끝나면(성공·실패·직접 입력 전환) 다시 편집할 수 있다.
const lockState = (root) => [byName(root, "title").readOnly, byName(root, "body").readOnly, tagField(root).readOnly,
  all(root, n => n.id === "p-image")[0].disabled].map(Boolean);

test("새 글 AI 점검을 기다리는 동안 입력·첨부를 막고 이유를 알리며, 응답 뒤 다시 편집할 수 있다", async () => {
  const env = await draft();
  submitForm(env.root);
  assert.deepEqual(lockState(env.root), [true, true, true, true]);
  assert.ok(!byName(env.root, "body").disabled);
  assert.match(byClass(env.root, "editor-step-status")[0].textContent, /AI 제안을 기다리는 동안에는 편집할 수 없습니다/);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
});

test("새 글 AI 점검이 실패해도 입력 잠금을 푼다", async () => {
  const env = await draft();
  submitForm(env.root);
  assert.deepEqual(lockState(env.root), [true, true, true, true]);
  env.pending[0].resolve(ok({ error: { message: "실패" } }, 503));
  await tick();
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
});

test("점검 대기 중 직접 입력을 누르면 기다리지 않고 바로 입력을 풀고, 늦은 응답 뒤에도 풀린 채다", async () => {
  const env = await draft();
  submitForm(env.root);
  assert.deepEqual(lockState(env.root), [true, true, true, true]);
  button(env.root, "직접 입력").listeners.click();
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
  assert.equal(byName(env.root, "title").focused, true);
  env.pending[0].resolve(ok(suggestion));
  await tick();
  assert.deepEqual(lockState(env.root), [false, false, false, false]);
});
