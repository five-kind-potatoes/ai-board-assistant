// 노트 상세의 AI 질문 패널: RAG 검색 없이 AI 일반 설명만 보인다(/api/explain, 현재 글 제목·태그는 서버가 해석 힌트로 넣는다). 설명은 서버가 렌더링한 answer_html을 게시글과 같은 방식으로 보인다.
// 노트 근거 답변·참고 글·근거 부족 표시는 상단 탭의 학습 가이드(guide.js, /api/study/ask)가 맡는다.
import { api, postUrl } from "./api.js";
import { el, formValues, setLoading } from "./dom.js";
import { markdownBlock } from "./posts.js";
import { renderMath } from "./math.js";

export function assistantWidget({ postId = null, onSaved = null } = {}) {
  // 다른 화면으로 가면 result가 화면에서 떨어지므로 늦은 응답이 새 화면을 덮어쓰지 않는다.
  const result = el("section", { className: "assistant-result" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "질문하기" });
  const form = el("form", { className: "editor-form assistant-form" },
    el("label", { htmlFor: "assistant-question", textContent: "질문" }),
    el("textarea", { id: "assistant-question", name: "question", required: true, maxLength: 1000, rows: 3 }),
    submit);
  let busy = false; // 비활성 버튼만으로는 이미 시작된 제출을 막지 못한다
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    submit.disabled = true;
    setLoading(submit, true);
    result.replaceChildren(el("p", { className: "meta", textContent: "AI 설명을 만드는 중입니다…" }));
    const values = formValues(form);
    const question = values.question.trim(); // 초안에는 이 답변을 만든 질문을 사용한다
    try {
      // 제목·태그는 서버가 글 ID로 직접 읽는다(클라이언트 값은 믿지 않는다).
      const data = await api("/api/explain", { method: "POST", body: JSON.stringify(postId ? { ...values, post_id: postId } : values) });
      result.replaceChildren(generalView(data, { postId, onSaved, question }));
      await renderMath(result);
    } catch (err) {
      result.replaceChildren(el("p", { className: "error", role: "alert", textContent: err.message }));
    } finally {
      busy = false;
      submit.disabled = false;
      setLoading(submit, false);
    }
  });
  return el("div", { className: "assistant-widget" }, form, result);
}

function saveNoteAction(postId, note, label, onSaved) {
  const status = el("p", { className: "meta", role: "status" });
  const save = el("button", { type: "button", className: "assistant-save-note", textContent: label });
  if (note.length > 5000) {
    save.disabled = true;
    status.textContent = "Sticky Memo가 길이 제한(5000자)을 넘었습니다.";
  }
  save.addEventListener("click", async () => {
    if (save.disabled) return;
    save.disabled = true;
    status.textContent = "AI 작성자로 저장하는 중…";
    try {
      await api(`${postUrl(postId)}/comments`, { method: "POST",
        body: JSON.stringify({ author: "AI", body: note }) });
      status.textContent = "AI 작성자 Sticky Memo를 저장했습니다.";
      if (onSaved) await onSaved();
    } catch (err) {
      status.className = "error";
      status.textContent = err.message;
      save.disabled = false;
    }
  });
  return el("div", { className: "assistant-save-action" }, save, status);
}

function prepareNoteAction(postId, question, answer, onSaved) {
  const status = el("p", { className: "meta", role: "status" });
  const preview = el("div", { className: "assistant-note-preview" });
  const prepare = el("button", { type: "button", className: "assistant-save-note", textContent: "AI 설명을 Sticky Memo로 저장" });
  prepare.addEventListener("click", async () => {
    if (prepare.disabled) return;
    prepare.disabled = true;
    setLoading(prepare, true);
    status.className = "meta";
    status.textContent = "본문과 비교해 Sticky Memo 초안을 만드는 중…";
    try {
      const data = await api("/api/explain/note-draft", { method: "POST",
        body: JSON.stringify({ post_id: postId, question, answer }) });
      preview.replaceChildren(el("p", { className: "meta", textContent: "저장할 Sticky Memo 미리보기" }),
        markdownBlock(data.note_html), saveNoteAction(postId, data.note, "이 내용으로 Sticky Memo 저장", onSaved));
      await renderMath(preview);
      status.textContent = "내용을 확인한 뒤 저장해 주세요.";
    } catch (err) {
      status.className = "error";
      status.textContent = err.message;
      prepare.disabled = false;
    } finally {
      setLoading(prepare, false); // 성공하면 초안을 다시 만들지 않도록 disabled는 그대로 둔다
    }
  });
  return el("div", { className: "assistant-save-action" }, prepare, status, preview);
}

function generalView(data, { postId, onSaved, question }) {
  const general = el("section", { className: "assistant-general" },
    el("p", { className: "assistant-label", textContent: "AI 설명" }),
    markdownBlock(data.answer_html));
  if (postId) {
    general.append(el("p", { className: "meta", textContent: "본문과 비교한 Sticky Memo 초안을 확인한 뒤 저장하면 작성자는 AI로 표시됩니다." }),
      prepareNoteAction(postId, question, data.answer, onSaved));
  }
  return general;
}
