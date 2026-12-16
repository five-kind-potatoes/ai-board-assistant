// AI 점검의 구간 제목·note 구간 분류: 상자에 읽기 전용으로 보이고, 저장 요청에 함께 보낸다(서버가 현재 본문으로 다시 거른다).
const test = require("node:test");
const assert = require("node:assert/strict");
const { setup, byName, byClass, all, ok, tick } = require("./helpers/fake-dom.cjs");

const button = (root, label) => all(root, n => n.tag === "button" && n.textContent === label)[0];
const submitForm = (root) => all(root, n => n.tag === "form")[0].listeners.submit({ preventDefault() {} });
const heads = (root) => byClass(byClass(root, "editor-suggestions")[0], "editor-suggestion-section")
  .map(s => all(s, n => n.tag === "h3")[0].textContent);
const H = (c) => c.repeat(64);
const base = { title: "인덱스", tags: [], existing_tags: [], issues: [] };

test("새 글 점검의 AI 구간 제목은 상자에 보이고, 최종 저장 때 지문→제목으로 함께 보낸다", async () => {
  const env = await setup("#/new");
  byName(env.root, "body").value = "도입\n\n# TCP\n본문";
  submitForm(env.root);
  env.pending[0].resolve(ok({ ...base, sections: [{ index: 0, hash: H("a"), title: "도입" }], comment_sections: [] }));
  await tick();
  assert.deepEqual(heads(env.root), ["구간 제목", "내용 변경 검토"]);
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.match(panel.textContent, /구간 1 · 도입/);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[1].opts.body),
    { title: "인덱스", body: "도입\n\n# TCP\n본문", tags: [], section_titles: { [H("a")]: "도입" } });
});

test("수정 화면은 note 분류([Note] 새 구간 포함)를 보이고 저장 때 보낸다; 구간 제안이 없으면 기존 메타를 건드리지 않는다", async () => {
  const id = "a".repeat(24);
  const env = await setup(`#/posts/${id}/edit`);
  env.pending[0].resolve(ok({ id, title: "원제", body: "기존 본문", tags: [] }));
  await tick();
  let done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[1].resolve(ok({ ...base, sections: [], reviewed_comment_ids: ["c1", "c2", "c3"], comment_sections: [
    { comment_id: "c1", section: H("b"), section_index: 0, title: "본문", body_hash: H("1") },
    { comment_id: "c2", title: "[Note] 보충", body_hash: H("2") }] }));
  await done;
  const panel = byClass(env.root, "editor-suggestions")[0];
  assert.deepEqual(heads(env.root), ["구간 제목", "내용 점검"]);
  assert.match(panel.textContent, /Sticky Memo → 구간 1 · 본문/);
  assert.match(panel.textContent, /Sticky Memo → \[Note\] 보충/);
  submitForm(env.root);
  // 점검 당시 note 지문·구간 번호를 그대로 돌려보내고, 점검한 note 범위(c3은 분류 없음 = 해제)도 함께 보낸다.
  assert.deepEqual(JSON.parse(env.pending[2].opts.body), { title: "원제", body: "기존 본문", tags: [],
    comment_sections: { c1: { section: H("b"), section_index: 0, body_hash: H("1") }, c2: { title: "[Note] 보충", body_hash: H("2") } },
    reviewed_comment_ids: ["c1", "c2", "c3"] });

  // 다시 점검해 본 note가 모두 분류 없음이면 그 범위의 해제를 보낸다(점검 밖 note는 서버가 보존).
  done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[3].resolve(ok({ ...base, sections: [], comment_sections: [], reviewed_comment_ids: ["c3"] }));
  await done;
  assert.deepEqual(heads(env.root), ["내용 점검"]);
  submitForm(env.root);
  assert.deepEqual(JSON.parse(env.pending[4].opts.body), { title: "원제", body: "기존 본문", tags: [],
    comment_sections: {}, reviewed_comment_ids: ["c3"] });

  // note가 없는 점검(구간 제안도 없음)은 구간 필드를 보내지 않는다(서버의 기존 메타 유지).
  done = button(env.root, "AI 제안 받기").listeners.click();
  env.pending[5].resolve(ok({ ...base, sections: [], comment_sections: [], reviewed_comment_ids: [] }));
  await done;
  submitForm(env.root);
  assert.deepEqual(Object.keys(JSON.parse(env.pending[6].opts.body)).sort(), ["body", "tags", "title"]);
});
