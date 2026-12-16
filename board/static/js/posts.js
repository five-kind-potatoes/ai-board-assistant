// 글 목록과 상세(본문·댓글·수정 링크·삭제).
import { api, postUrl } from "./api.js";
import { app, el, formatDate, formValues, setLoading, tags } from "./dom.js";
import { renderMermaid } from "./mermaid.js";
import { renderMath } from "./math.js";
import { isCurrent, rememberEditPosition, takeNoteHeading } from "./view.js";

export async function renderList(token) {
  const { posts } = await api("/api/posts");
  if (!isCurrent(token)) return;
  if (posts.length === 0) {
    app.replaceChildren(el("h1", { textContent: "Notebook 목록" }),
      el("div", { className: "post-list-scroll" },
        el("p", { className: "card", textContent: "아직 Notebook이 없습니다. 상단 'Notebook 작성'으로 첫 Notebook을 작성해 보세요." })));
    return;
  }
  const row = (p) => el("li", { className: "card" },
    el("a", { className: "post-row", href: `#/posts/${encodeURIComponent(p.id)}` },
      el("span", { className: "post-title", textContent: p.title }),
      el("div", { className: "post-row-meta" },
        el("span", { textContent: p.author }),
        el("time", { dateTime: p.created_at, textContent: formatDate(p.created_at) }),
        el("span", { textContent: `Sticky Memo ${p.comment_count}` })),
      tags(p.tags)));
  // 태그 탭: 전체 + 글에 저장된 태그(이름 순) + 태그 없음(있을 때만). 받은 목록을 화면 안에서 거르고(추가 요청 없음),
  // 탭은 다시 만들지 않고 목록만 바꿔 누른 버튼의 키보드 포커스를 지킨다.
  const names = [...new Set(posts.flatMap((p) => p.tags))].sort((a, b) => a.localeCompare(b));
  const filters = [{ label: "전체", match: () => true }, ...names.map((t) => ({ label: t, match: (p) => p.tags.includes(t) }))];
  if (posts.some((p) => !p.tags.length)) filters.push({ label: "Page Flags 없음", match: (p) => !p.tags.length });
  const list = el("ul", { className: "posts" });
  // 의미 검색(RAG 색인) 결과가 있으면 그 글만 점수 순으로(base), 없으면 받은 목록 전체. 태그 탭은 base 안에서 거른다.
  let base = posts, searching = false, active = filters[0];
  const counts = filters.map(() => el("span", { className: "post-tab-count" }));
  const buttons = filters.map((f, i) => {
    const button = el("button", { type: "button", className: "post-tab" }, f.label, " ", counts[i]);
    button.addEventListener("click", () => { active = f; show(); });
    return button;
  });
  function show() {
    filters.forEach((f, i) => { counts[i].textContent = String(base.filter(f.match).length); });
    for (const [i, b] of buttons.entries()) b.setAttribute("aria-pressed", String(filters[i] === active));
    const shown = base.filter(active.match);
    list.replaceChildren(...(shown.length ? shown.map(row)
      : [el("li", { className: "posts-empty meta", textContent: searching ? "검색 결과가 없습니다." : "이 Page Flag의 Notebook이 없습니다." })]));
  }
  const bar = el("div", { className: "post-tabs" }, ...buttons);
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "Page Flags로 Notebook 거르기");
  const updateFade = () => {
    const remaining = (bar.scrollWidth || 0) - (bar.clientWidth || 0);
    bar.style.setProperty("--fade-left", (bar.scrollLeft || 0) > 1 ? "transparent" : "black");
    bar.style.setProperty("--fade-right", remaining - (bar.scrollLeft || 0) > 1 ? "transparent" : "black");
  };
  bar.addEventListener("scroll", updateFade);
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(updateFade);
    observer.observe(bar);
  } else window.addEventListener("resize", updateFade);
  show();
  const search = searchForm(posts, token, (found) => {
    searching = found !== null;
    base = found ?? posts;
    show();
  });
  const reset = el("button", { type: "button", className: "post-list-reset", textContent: "Notebook 목록" });
  reset.addEventListener("click", () => { search.reset(); active = filters[0]; show(); });
  app.replaceChildren(el("h1", {}, reset), el("div", { className: "post-controls" }, bar, search.form),
    el("div", { className: "post-list-scroll" }, list));
  updateFade();
}

// 목록 의미 검색: 기존 RAG 색인으로 뜻이 가까운 글(POST /api/rag/search). onResult(글 배열 | null=검색 해제).
// 실패하면 지금 목록을 그대로 두고 오류만 알린다. 새 검색이 시작되면 늦게 온 이전 응답은 버린다.
function searchForm(posts, token, onResult) {
  const byId = new Map(posts.map((p) => [p.id, p]));
  const input = el("input", { id: "post-search-q", name: "question", type: "search", maxLength: 1000, autocomplete: "off" });
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
  circle.setAttribute("cx", "10.5"); circle.setAttribute("cy", "10.5"); circle.setAttribute("r", "6.5");
  const handle = document.createElementNS("http://www.w3.org/2000/svg", "path");
  handle.setAttribute("d", "m16 16 5 5");
  icon.append(circle, handle);
  const submit = el("button", { type: "submit", className: "post-search-submit" }, icon);
  submit.setAttribute("aria-label", "의미 검색");
  const status = el("p", { className: "post-search-status meta" });
  status.setAttribute("role", "status");
  const form = el("form", { className: "post-search" },
    el("label", { htmlFor: input.id, textContent: "의미 검색" }),
    el("div", { className: "post-search-row" }, input, submit), status);
  form.setAttribute("role", "search");
  let seq = 0;
  const say = (text, role = "status") => { status.setAttribute("role", role); status.textContent = text; };
  const reset = () => {
    seq++;
    setLoading(submit, false);
    input.value = "";
    say("");
    onResult(null);
  };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const question = input.value.trim();
    if (!question) { say("검색어를 입력해 주세요."); return; }
    const mine = ++seq;
    setLoading(submit, true);
    say("뜻이 가까운 Notebook을 찾는 중입니다…");
    try {
      const { results } = await api("/api/rag/search", { method: "POST", body: JSON.stringify({ question }) });
      if (mine !== seq || !isCurrent(token)) return;
      const found = results.map((r) => byId.get(r.id)).filter(Boolean); // 목록을 받은 뒤 생긴 글은 다시 열면 보인다
      say(`"${question}" 의미 검색 결과 ${found.length}개 · Page Flags와 함께 거릅니다.`);
      onResult(found);
    } catch (err) {
      if (mine !== seq || !isCurrent(token)) return;
      say(`${err.message} 지금 목록을 그대로 보입니다.`, "alert");
    } finally {
      if (mine === seq) setLoading(submit, false);
    }
  });
  return { form, reset };
}

function postActions(post, token, body) {
  const status = el("p", { className: "error", role: "alert" });
  const remove = el("button", { type: "button", className: "danger", textContent: "삭제" });
  remove.addEventListener("click", async () => {
    if (!confirm(`"${post.title}" Notebook을 삭제할까요? 이 Notebook의 Sticky Memo도 함께 사라지며 되돌릴 수 없습니다.`)) return;
    remove.disabled = true;
    try {
      await api(postUrl(post.id), { method: "DELETE" });
      if (isCurrent(token)) location.hash = "#/";
    } catch (err) {
      status.textContent = err.message;
      remove.disabled = false;
    }
  });
  const edit = el("a", { href: `#/posts/${encodeURIComponent(post.id)}/edit`, textContent: "수정" });
  edit.addEventListener("click", () => rememberEditPosition(post.id, body));
  return el("div", { className: "post-actions" },
    edit,
    remove,
    status);
}

// innerHTML은 서버가 render_markdown으로 escape해 만든 HTML(게시글 body_html, AI 답변 answer_html)에만 쓴다.
export function markdownBlock(html) {
  const node = el("div", { className: "markdown" });
  node.innerHTML = html;
  return node;
}

// note 하나: 보기와 수정·삭제. ID가 없는 기존 note(flask note-ids 실행 전)는 보기만 한다.
function noteView(postId, note, token, refresh) {
  const edited = note.updated_at ? ` · 수정 ${formatDate(note.updated_at)}` : "";
  const meta = el("div", { className: "meta", textContent: `${note.author} · ${formatDate(note.created_at)}${edited}` });
  const text = markdownBlock(note.body_html); // 글 본문과 같은 서버 변환 결과. 수정 입력란에는 원문 body를 쓴다
  if (!note.id) return el("div", { className: "note" }, meta, text);

  const url = `${postUrl(postId)}/comments/${encodeURIComponent(note.id)}`;
  const status = el("p", { className: "error", role: "alert" });
  const edit = el("button", { type: "button", textContent: "수정" });
  const remove = el("button", { type: "button", className: "danger", textContent: "삭제" });
  edit.addEventListener("click", () => {
    const input = el("textarea", { id: `note-edit-${note.id}`, name: "body", required: true, maxLength: 5000, rows: 3, value: note.body });
    const save = el("button", { type: "submit", textContent: "저장" });
    const cancel = el("button", { type: "button", textContent: "취소" });
    const formStatus = el("p", { className: "error", role: "alert" });
    const form = el("form", { className: "note-edit" },
      el("label", { htmlFor: input.id, textContent: "Sticky Memo 수정" }), input,
      el("div", { className: "note-edit-actions" }, cancel, save), formStatus);
    let busy = false; // 비활성 버튼만으로는 이미 시작된 제출을 막지 못한다
    cancel.addEventListener("click", () => {
      form.replaceWith(text);
      edit.disabled = false;
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true;
      save.disabled = true;
      try {
        await api(url, { method: "PUT", body: JSON.stringify(formValues(form)) });
        if (isCurrent(token)) await refresh();
      } catch (err) {
        formStatus.textContent = err.message;
      } finally {
        busy = false;
        save.disabled = false;
      }
    });
    edit.disabled = true;
    text.replaceWith(form);
    input.focus();
  });
  remove.addEventListener("click", async () => {
    if (!confirm("이 Sticky Memo를 삭제할까요? 되돌릴 수 없습니다.")) return;
    remove.disabled = true;
    try {
      await api(url, { method: "DELETE" });
      if (isCurrent(token)) await refresh();
    } catch (err) {
      status.textContent = err.message;
      remove.disabled = false;
    }
  });
  return el("div", { className: "note" },
    el("div", { className: "note-heading" }, meta, el("div", { className: "post-actions note-actions" }, edit, remove)),
    text, status);
}

export async function renderDetail(id, token, assistantWidget) {
  const target = takeNoteHeading(id); // 개념 상세의 이해도 칸에서 왔을 때만 있다
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const body = markdownBlock(post.body_html);

  // note: 글을 읽으며 남기는 짧은 기록. 저장은 기존 comments 배열과 /comments API를 그대로 쓴다.
  const refresh = () => renderDetail(id, token, assistantWidget);
  const notes = el("div", {}, ...post.comments.map((c) => noteView(id, c, token, refresh)));

  const status = el("p", { className: "error", role: "alert" });
  const form = el("form", {},
    el("label", { htmlFor: "c-body", textContent: "새 Sticky Memo" }),
    el("textarea", { id: "c-body", name: "body", required: true, maxLength: 5000, rows: 3 }),
    el("button", { type: "submit", textContent: "Sticky Memo 남기기" }),
    status);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api(`${postUrl(id)}/comments`, { method: "POST", body: JSON.stringify(formValues(form)) });
      // 같은 화면의 재조회라 화면 번호를 그대로 쓴다: 이전 DOM의 삭제 완료 이동도 계속 유효하다.
      if (isCurrent(token)) await renderDetail(id, token, assistantWidget);
    } catch (err) {
      status.textContent = err.message;
    }
  });

  const edited = post.updated_at ? ` · 수정 ${formatDate(post.updated_at)}` : "";
  const railEdit = el("a", { className: "rail-edit", href: `#/posts/${encodeURIComponent(id)}/edit`, textContent: "수정하기" });
  railEdit.addEventListener("click", () => rememberEditPosition(post.id, body));
  app.replaceChildren(
    el("article", { className: "card" },
      el("div", { className: "post-heading" },
        el("div", { className: "post-heading-copy" },
          el("h1", { textContent: post.title }),
          el("div", { className: "meta", textContent: `${post.author} · ${formatDate(post.created_at)}${edited}` }),
          tags(post.tags),
          // 이 노트의 개념 상세(구간 상태·퀴즈·관련 노트). 수정·삭제보다 앞이라 Tab 순서도 먼저다.
          el("a", { className: "post-concept-link", href: `#/assistant/concepts/${encodeURIComponent(post.id)}`, textContent: "개념 학습 열기 →" })),
        postActions(post, token, body)),
      body),
    el("section", { className: "card notes" },
      el("h2", { textContent: `Sticky Memo ${post.comments.length}개` }),
      el("p", { className: "meta", textContent: "이 글을 읽으며 떠오른 보충 설명, 질문, 정정할 점을 짧게 기록해 두는 곳입니다." }),
      notes,
      form),
    el("aside", { className: "detail-rail side-rail", ariaLabel: "글 도구" },
      el("div", { className: "side-rail-scroll" },
        railEdit,
        el("h2", { textContent: "AI에게 질문하기" }),
        assistantWidget({ postId: id, onSaved: () => isCurrent(token) ? renderDetail(id, token, assistantWidget) : null }))),
  );
  for (const root of [body, notes]) { // Mermaid ID는 모듈 전역 순번이라 본문과 note가 겹치지 않는다
    await renderMath(root);
    await renderMermaid(root);
  }
  if (target && isCurrent(token)) { // 수식·다이어그램으로 높이가 정해진 뒤 옮긴다
    const heading = target.heading === null ? null : body.querySelectorAll("h1, h2, h3, h4, h5, h6")[target.heading];
    if (heading) {
      heading.tabIndex = -1;
      heading.scrollIntoView({ block: "start" });
      heading.focus({ preventScroll: true });
    } else window.scrollTo(0, 0);
  }
}
