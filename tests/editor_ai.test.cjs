const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick } = require("./helpers/fake-dom.cjs");

const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];
// 제안 패널의 독립 섹션(제목·태그·내용 점검)과 섹션 안 현재/추천 비교 행
const sections = (root) => byClass(root, "editor-suggestion-section");
const section = (root, heading) => sections(root).find(s => all(s, n => n.tag === "h3")[0]?.textContent === heading);
const rows = (node) => all(node, n => n.tag === "dt").map(dt => [dt.textContent,
  dt.parentElement.children[dt.parentElement.children.indexOf(dt) + 1].textContent]);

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
  assert.equal(byName(env.root, "tags").value, "C,C++");
  assert.ok(button(env.root, "제목 적용"));
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(rows(section(panel, "제목")), [["현재", "원제"], ["추천", "TCP 연결"]]);
  assert.deepEqual(rows(section(panel, "태그"))[0], ["현재", "C,C++"]);
  assert.match(section(panel, "내용 점검").textContent, /용어를 확인하세요/);
  assert.match(panel.textContent, /새 태그/);
});

test("추천 태그 선택 목록에는 AI가 추천한 태그만 보인다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, existing_tags: ["네트워크", "C,C++", "Python"] }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(byClass(panel, "suggested-tag").map(n => n.textContent), ["네트워크", "새태그"]);
  assert.deepEqual(rows(section(panel, "태그"))[0], ["현재", "C,C++"]);
  assert.doesNotMatch(panel.textContent, /Python/);
  assert.match(panel.textContent, /기존 태그/);
  assert.match(panel.textContent, /새 태그/);
});

test("수정 화면에 태그 최대 3개를 안내하고 AI 제안 버튼은 왼쪽 패널에 둔다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  assert.ok(all(env.root, n => n.tag === "label" && n.htmlFor === "p-tags"
    && /최대 3개/.test(n.textContent)).length === 1);
  const rail = byClass(env.root, "editor-rail")[0];
  assert.ok(rail);
  assert.equal(rail.children[0], byClass(rail, "side-rail-scroll")[0]);
  assert.ok(button(rail, "AI 제안 받기"));
  assert.ok(byClass(rail, "editor-suggestions")[0]);
  assert.equal(byClass(all(env.root, n => n.tag === "form")[0], "editor-suggestions").length, 0);
});

test("제목만 적용하거나 태그를 선택할 수 있고 원문은 사람이 수정한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion)); await done;
  button(env.root, "제목 적용").listeners.click();
  const tags = byClass(env.root, "suggested-tag");
  assert.equal(tags.length, 2);
  tags[0].listeners.click();
  tags[1].listeners.click();
  tags[1].listeners.click(); // 선택 취소 가능
  byName(env.root, "body").value = "내가 고친 본문";
  const form = all(env.root, n => n.tag === "form")[0];
  form.listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[2].opts.body),
    { title: "TCP 연결", body: "내가 고친 본문", tags: ["C,C++", "네트워크"] });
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
  assert.match(byClass(env.root, "editor-suggestions")[0].textContent, /note 2개를 참고/);
  assert.equal(byName(env.root, "body").value, "기존 본문");
});

test("제안은 제목·태그·내용 점검을 각각 제목이 있는 독립 섹션으로 나누고 버튼은 해당 섹션 안에 둔다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(sections(panel).map(s => s.tag + ":" + all(s, n => n.tag === "h3")[0].textContent),
    ["section:제목", "section:태그", "section:내용 점검"]);
  assert.ok(button(section(panel, "제목"), "제목 적용"));
  assert.equal(byClass(section(panel, "태그"), "suggested-tag").length, 2);
  assert.equal(byClass(section(panel, "내용 점검"), "editor-issues").length, 1);
});

test("태그 섹션은 저장될 태그를 미리 보여 주고 선택·입력 변경을 따라 갱신한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok(suggestion));
  await done;
  const preview = () => byClass(env.root, "editor-tag-preview")[0].textContent;
  assert.match(preview(), /저장될 태그: C,C\+\+$/);
  const [network, fresh] = byClass(env.root, "suggested-tag");
  network.listeners.click();
  assert.match(preview(), /저장될 태그: C,C\+\+, 네트워크$/);
  const tagInput = byName(env.root, "tags");
  tagInput.value = "a, b, c";
  tagInput.listeners.input();
  assert.match(preview(), /저장될 태그: a, b, c, 네트워크 · 최대 3개를 넘어 저장할 수 없습니다/);
  network.listeners.click();
  fresh.listeners.click();
  tagInput.value = "";
  tagInput.listeners.input();
  assert.match(preview(), /저장될 태그: 새태그$/);
  all(env.root, n => n.tag === "form")[0].listeners.submit({ preventDefault() {} });
  assert.deepEqual(JSON.parse(env.pending[2].opts.body).tags, ["새태그"]);
});

test("관련 태그가 없거나 지적이 없으면 빈 상태 문구를 보이고 선택 버튼을 만들지 않는다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  byName(env.root, "tags").value = "";
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, tags: [], issues: [] }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.equal(byClass(panel, "suggested-tag").length, 0);
  assert.match(section(panel, "태그").textContent, /본문과 직접 관련된 추천 태그가 없습니다/);
  assert.deepEqual(rows(section(panel, "태그"))[0], ["현재", "없음"]);
  assert.match(section(panel, "내용 점검").textContent, /지적한 내용이 없습니다/);
  assert.match(byClass(panel, "editor-tag-preview")[0].textContent, /저장될 태그: 없음$/);
});

test("입력 레이블은 이름과 보조 안내를 분리한다", async () => {
  const env = await page();
  const label = all(env.root, n => n.tag === "label" && n.htmlFor === "p-tags")[0];
  assert.equal(label.children[0].textContent, "태그");
  assert.match(byClass(label, "field-hint")[0].textContent, /최대 3개/);
  const image = all(env.root, n => n.tag === "label" && n.htmlFor === "p-image")[0];
  assert.equal(image.children[0].textContent, "이미지 첨부");
  assert.match(byClass(image, "field-hint")[0].textContent, /5MB/);
});

test("추천 태그마다 AI가 댄 본문 근거를 보이고, 관련성은 사람이 판단해야 함을 알린다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...suggestion, tag_evidence: { 네트워크: "기존 본문", 새태그: "본문" } }));
  await done;
  const tags = section(byClass(env.root, "editor-suggestions")[0], "태그");
  assert.deepEqual(byClass(tags, "editor-tag-evidence").map(n => n.textContent), ["근거: 기존 본문", "근거: 본문"]);
  assert.match(tags.textContent, /관련성은 직접 확인/);
});

test("AI 요청 중 태그 입력을 바꾸면 낡은 비교를 버리고 다시 요청하게 한다", async () => {
  const env = await page("#/posts/" + "a".repeat(24) + "/edit");
  const done = button(env.root, "AI 제안 받기").listeners.click();
  byName(env.root, "tags").value = "C,C++, 새로 쓴 태그";
  env.pending[1].resolve(ok(suggestion));
  await done;
  assert.equal(byClass(env.root, "editor-suggestions")[0].children.length, 0);
  assert.match(byClass(env.root, "editor-ai-status")[0].textContent, /초안이 바뀌었습니다/);
  assert.equal(byName(env.root, "tags").value, "C,C++, 새로 쓴 태그");
});

test("900px 이하에서는 작성 폼이 AI 패널보다 먼저 오고, 넓은 화면은 왼쪽 패널 배치를 유지한다", () => {
  const css = require("node:fs").readFileSync("board/static/style.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const narrow = [...css.matchAll(/@media \(max-width: 900px\) \{([\s\S]*?)\n\}/g)].map(m => m[1]).join("\n");
  const row = (view, cls) => Number(narrow.match(new RegExp(`main\\[data-view="${view}"\\] > \\.${cls} \\{ grid-row: (\\d+); \\}`))[1]);
  for (const view of ["edit", "new"]) assert.ok(row(view, "editor-form") < row(view, "editor-rail"), view);
  assert.match(css, /main\[data-view="edit"\] > \.editor-rail, main\[data-view="new"\] > \.editor-rail \{ grid-column: 1; grid-row: 1 \/ span 3; \}/);
});
