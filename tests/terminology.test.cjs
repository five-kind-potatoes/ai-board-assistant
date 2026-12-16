// 사용자용 용어(2026-12-16 요청 8): Notebook(기본 게시글), Sticky Memo(댓글 형식 추가 글), Page Flags(태그).
// 화면 글자(한글이 든 문자열)에서 이전 용어(게시글·노트·댓글·note·태그)를 쓰지 않는다. 내부 필드·API·CSS 클래스(tags, comments,
// note-*)는 호환을 위해 그대로 둔다.
// 실행: node --experimental-vm-modules --test tests/terminology.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { all, byClass, tick, ok, setup } = require("./helpers/fake-dom.cjs");

const OLD = /게시글|노트|댓글|태그|(?<![A-Za-z-])note(?![A-Za-z-])/;
const HANGUL = /[가-힣]/;

// 주석·정규식·템플릿의 ${코드}를 건너뛰고 문자열 리터럴의 글자 부분만 꺼낸다(중첩 템플릿 포함). 한글이 든 것만 화면 글자로 본다.
function literals(source) {
  const out = [];
  const stack = []; // 열린 템플릿마다 { 글자, ${ 안 중괄호 깊이 }
  let i = 0, prev = "";
  const readTemplate = (t) => { // i는 ` 또는 } 다음. 끝 `(글자 전체를 ${} 자리표시와 함께 내보냄) 또는 ${ 에서 멈춘다
    while (i < source.length) {
      const c = source[i];
      if (c === "\\") { t.text += source.slice(i, i + 2); i += 2; continue; }
      if (c === "`") { i++; out.push(t.text); return; }
      if (c === "$" && source[i + 1] === "{") { i += 2; t.text += "${}"; t.depth = 0; stack.push(t); return; }
      t.text += c; i++;
    }
  };
  while (i < source.length) {
    const c = source[i], n = source[i + 1];
    if (c === "/" && n === "/") { i = source.indexOf("\n", i); if (i < 0) break; continue; }
    if (c === "/" && n === "*") { i = source.indexOf("*/", i) + 2; continue; }
    if (c === "/" && /[(,=:!&|?{};]|^$/.test(prev)) { // 정규식 리터럴
      for (i++; i < source.length && source[i] !== "/"; i++) {
        if (source[i] === "\\") i++;
        else if (source[i] === "[") while (source[++i] !== "]") if (source[i] === "\\") i++;
      }
      i++; prev = "/"; continue;
    }
    if (c === '"' || c === "'") {
      let j = i + 1;
      for (; source[j] !== c; j++) if (source[j] === "\\") j++;
      out.push(source.slice(i + 1, j)); i = j + 1; prev = c; continue;
    }
    if (c === "`") { i++; readTemplate({ text: "" }); prev = "`"; continue; }
    const top = stack[stack.length - 1];
    if (top && c === "{") top.depth++;
    if (top && c === "}") {
      if (top.depth === 0) { stack.pop(); i++; readTemplate(top); prev = "`"; continue; }
      top.depth--;
    }
    if (!/\s/.test(c)) prev = c;
    i++;
  }
  return out;
}

test("화면 JS·HTML의 사용자 글자에 이전 용어가 남지 않는다", () => {
  const dir = "board/static/js";
  const found = [];
  for (const file of fs.readdirSync(dir).filter((f) => f.endsWith(".js"))) {
    for (const lit of literals(fs.readFileSync(path.join(dir, file), "utf8"))) {
      if (HANGUL.test(lit) && OLD.test(lit)) found.push(`${file}: ${lit.slice(0, 80)}`);
    }
  }
  const html = fs.readFileSync("board/static/index.html", "utf8");
  for (const [, label] of html.matchAll(/aria-label="([^"]*)"/g)) if (OLD.test(label)) found.push(`index.html: ${label}`);
  assert.deepEqual(found, []);
});

test("검사기는 주석 속 이전 용어는 무시하고 문자열 속 이전 용어는 잡는다", () => {
  assert.deepEqual(literals('// 노트\nconst a = "x"; /* 태그 */'), ["x"]);
  const hits = (src) => literals(src).filter((l) => HANGUL.test(l) && OLD.test(l));
  assert.deepEqual(hits('el("h2", { textContent: `note ${n}개` }); el("p", { className: "note" });'), ["note ${}개"]);
  // ${} 안의 코드 이름(note.x)과 정규식 속 백틱은 글자가 아니다. 중첩 템플릿의 글자는 잡는다.
  assert.deepEqual(hits('a.replace(/[`]/g, "x"); t = `수정 ${f(note.at)}`; u = `${a ? `노트 ${b}` : ""} 끝`;'), ["노트 ${}"]);
});

test("목록·상세 화면은 Notebook·Sticky Memo·Page Flags로 보인다", async () => {
  const id = "a".repeat(24);
  const env = await setup("#/list");
  env.pending.shift().resolve(ok({ posts: [{ id, title: "TCP", author: "me", tags: [], comment_count: 2, created_at: "2026-12-11T00:00:00.000Z" }] }));
  await tick(); await tick();
  assert.equal(all(env.root, (n) => n.tag === "h1")[0].textContent, "Notebook 목록");
  assert.equal(byClass(env.root, "post-tabs")[0].getAttribute("aria-label"), "Page Flags로 Notebook 거르기");
  assert.ok(byClass(env.root, "post-tab").some((b) => b.textContent === "Page Flags 없음 1"));
  assert.match(byClass(env.root, "post-row-meta")[0].textContent, /Sticky Memo 2/);

  const detail = await setup(`#/posts/${id}`);
  detail.pending.shift().resolve(ok({ id, title: "TCP", author: "me", tags: [], created_at: "2026-12-11T00:00:00.000Z",
    updated_at: null, body: "b", body_html: "<p>b</p>", comments: [] }));
  await tick(); await tick();
  const text = detail.root.textContent;
  assert.match(text, /Sticky Memo 0개/);
  assert.ok(all(detail.root, (n) => n.tag === "label" && n.textContent === "새 Sticky Memo").length === 1);
  assert.ok(all(detail.root, (n) => n.tag === "button" && n.textContent === "Sticky Memo 남기기").length === 1);
});
