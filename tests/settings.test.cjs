// 학습 설정 화면(#/settings): 학습 목적은 가이드 밖의 서비스 전역 설정이다(/api/study/profile).
// 실행: node --experimental-vm-modules --test tests/settings.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const { all, byName, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const texts = (root) => all(root, () => true).map((n) => n._text).join("\n");
const pills = (root) => all(root, (n) => n.tag === "button" && n.getAttribute("aria-pressed") !== null);
const pill = (root, text) => pills(root).find((b) => b.textContent === text);

async function settings(goal, interests = []) {
  const env = await setup("#/settings");
  assert.equal(env.pending[0].url, "/api/study/profile");
  env.pending[0].resolve(ok({ goal, interests }));
  await tick(); await tick();
  return env;
}

test("설정 화면은 저장된 학습 목적을 pill로 보이고 메뉴·화면 종류를 설정으로 표시한다", async () => {
  const env = await settings("exam");
  assert.equal(env.root.dataset.view, "settings");
  assert.match(texts(env.root), /학습 설정/);
  assert.deepEqual(pills(env.root).map((b) => [b.textContent, b.getAttribute("aria-pressed")]),
    [["기술 면접", "false"], ["시험", "true"], ["지식 확장", "false"]]);
  const [group] = all(env.root, (n) => n.role === "group");
  assert.ok(group.getAttribute("aria-labelledby"));
  assert.match(texts(env.root), /학습 가이드/); // 어디에 쓰이는지 알린다

  const empty = await settings(null);
  assert.ok(pills(empty.root).every((b) => b.getAttribute("aria-pressed") === "false"));
  assert.match(texts(empty.root), /아직 학습 목적을 고르지 않았습니다/);
});

test("목적을 누르면 저장하고, 저장 중 중복 요청을 막되 버튼을 비활성화하지 않는다", async () => {
  const env = await settings(null);
  const saving = pill(env.root, "기술 면접").listeners.click();
  assert.equal(env.pending[1].url, "/api/study/profile");
  assert.equal(env.pending[1].opts.method, "PUT");
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { goal: "interview" });
  await pill(env.root, "시험").listeners.click();
  assert.equal(env.pending.length, 2);
  assert.ok(pills(env.root).every((b) => !b.disabled)); // 비활성화하면 키보드 포커스가 사라진다
  env.pending[1].resolve(ok({ goal: "interview" }));
  await saving;
  assert.equal(pill(env.root, "기술 면접").getAttribute("aria-pressed"), "true");
  assert.match(byClass(env.root, "settings-status")[0].textContent, /저장했습니다/);
});

test("저장이 실패하면 경고를 보이고 선택 표시는 바꾸지 않는다", async () => {
  const env = await settings("exam");
  const saving = pill(env.root, "지식 확장").listeners.click();
  env.pending[1].resolve(ok({ error: { message: "학습 목적은 interview, exam, expand 중 하나여야 합니다." } }, 400));
  await saving;
  assert.equal(pill(env.root, "시험").getAttribute("aria-pressed"), "true");
  assert.equal(pill(env.root, "지식 확장").getAttribute("aria-pressed"), "false");
  const [status] = byClass(env.root, "settings-status");
  assert.equal(status.role, "alert");
  assert.match(status.textContent, /하나여야/);
});

// --- 관심사(3차 B): 이름 + 선택 키워드를 직접 작성·저장. 목적 저장과 독립, 태그 자동 채움 없음 ---
const rows = (root) => byClass(root, "interest-row");
const button = (root, text) => all(root, (n) => n.tag === "button" && n.textContent === text)[0];
const values = (root) => rows(root).map((r) => [byName(r, "interest-name").value, byName(r, "interest-keywords").value]);

test("G31 저장된 관심사를 이름·키워드(쉼표) 입력으로 보이고 추가·삭제하며, 상한에서는 추가를 막고 이유를 보인다", async () => {
  const env = await settings("exam", [{ name: "네트워크", keywords: ["TCP", "소켓"] }, { name: "운영체제", keywords: [] }]);
  assert.deepEqual(values(env.root), [["네트워크", "TCP, 소켓"], ["운영체제", ""]]);
  const text = texts(env.root);
  assert.match(text, /비워도 이름으로 맞춥니다/);
  assert.match(text, /노트 태그로 자동으로 채우지 않습니다/);
  for (const r of rows(env.root)) { // 레이블과 입력이 연결돼 있다
    const labels = all(r, (n) => n.tag === "label");
    assert.deepEqual(labels.map((l) => l.htmlFor), [byName(r, "interest-name").id, byName(r, "interest-keywords").id]);
  }
  button(env.root, "관심사 추가").listeners.click();
  assert.deepEqual(values(env.root).at(-1), ["", ""]);
  assert.equal(byName(rows(env.root).at(-1), "interest-name").focused, true);
  button(rows(env.root)[0], "삭제").listeners.click();
  assert.deepEqual(values(env.root), [["운영체제", ""], ["", ""]]);
  for (let i = 0; i < 20; i++) button(env.root, "관심사 추가").listeners.click();
  assert.equal(rows(env.root).length, 12);
  assert.equal(button(env.root, "관심사 추가").disabled, true);
  assert.match(texts(env.root), /관심사는 12개까지/);
  assert.equal(env.pending.length, 1); // 편집만으로는 저장 요청이 없다
});

test("G31 관심사 저장은 목적과 따로 PUT하고, 성공하면 정리된 값으로 다시 그리며 중복 저장을 막는다", async () => {
  const env = await settings("exam", [{ name: "네트워크", keywords: ["TCP"] }]);
  byName(rows(env.root)[0], "interest-keywords").value = " TCP ,  소켓 ,, ";
  button(env.root, "관심사 추가").listeners.click();
  byName(rows(env.root)[1], "interest-name").value = " 보안 ";
  const saving = button(env.root, "관심사 저장").listeners.click();
  assert.equal(env.pending[1].url, "/api/study/interests");
  assert.equal(env.pending[1].opts.method, "PUT");
  // 키워드는 쉼표로 나눠 빈 칸만 뺀다. 이름·공백 정리와 중복 검사는 서버가 한다.
  assert.deepEqual(JSON.parse(env.pending[1].opts.body), { interests: [
    { name: "네트워크", keywords: ["TCP", "소켓"] }, { name: " 보안 ", keywords: [] }] });
  await button(env.root, "관심사 저장").listeners.click();
  assert.equal(env.pending.length, 2);
  assert.notEqual(button(env.root, "관심사 저장").disabled, true); // 비활성화하면 키보드 포커스가 사라진다
  env.pending[1].resolve(ok({ interests: [{ name: "네트워크", keywords: ["TCP", "소켓"] }, { name: "보안", keywords: [] }] }));
  await saving;
  assert.deepEqual(values(env.root), [["네트워크", "TCP, 소켓"], ["보안", ""]]);
  assert.match(byClass(env.root, "interests-status")[0].textContent, /저장했습니다/);
  assert.equal(pill(env.root, "시험").getAttribute("aria-pressed"), "true"); // 목적 표시는 그대로
});

test("G31 관심사 저장이 실패하면 입력을 지우지 않고 경고를 보인다", async () => {
  const env = await settings(null, [{ name: "네트워크", keywords: [] }]);
  button(env.root, "관심사 추가").listeners.click();
  byName(rows(env.root)[1], "interest-name").value = "네트워크";
  const saving = button(env.root, "관심사 저장").listeners.click();
  env.pending[1].resolve(ok({ error: { message: "관심사 이름이 겹칩니다: 네트워크" } }, 400));
  await saving;
  assert.deepEqual(values(env.root), [["네트워크", ""], ["네트워크", ""]]);
  const [status] = byClass(env.root, "interests-status");
  assert.equal(status.role, "alert");
  assert.match(status.textContent, /겹칩니다/);
});
