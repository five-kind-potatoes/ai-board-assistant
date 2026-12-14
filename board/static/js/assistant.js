// 노트 상세의 AI 질문 패널: RAG 검색 없이 AI 일반 설명만 보인다(/api/explain, 현재 글 제목·태그는 서버가 해석 힌트로 넣는다). 설명은 서버가 렌더링한 answer_html을 게시글과 같은 방식으로 보인다.
// 노트 근거 답변·참고 글·근거 부족 표시는 상단 탭의 학습 가이드(guide.js, /api/study/ask)가 맡는다.
import { api, postUrl } from "./api.js";
import { el, formValues } from "./dom.js";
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
    result.replaceChildren(el("p", { className: "meta", textContent: "AI 설명을 만드는 중입니다…" }));
    const values = formValues(form);
    const question = values.question.trim(); // 저장할 Q는 입력란의 이후 값이 아니라 이 답변을 만든 질문(서버도 trim한다)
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
    }
  });
  return el("div", { className: "assistant-widget" }, form, result);
}

function saveNoteAction(postId, note, label, onSaved) {
  const status = el("p", { className: "meta", role: "status" });
  const save = el("button", { type: "button", className: "assistant-save-note", textContent: label });
  if (note.length > 5000) {
    save.disabled = true;
    status.textContent = "질문과 설명을 합친 note가 길이 제한(5000자)을 넘었습니다.";
  }
  save.addEventListener("click", async () => {
    save.disabled = true;
    status.textContent = "AI 작성자로 저장하는 중…";
    try {
      await api(`${postUrl(postId)}/comments`, { method: "POST",
        body: JSON.stringify({ author: "AI", body: note }) });
      status.textContent = "AI 작성자 note를 저장했습니다.";
      if (onSaved) await onSaved();
    } catch (err) {
      status.className = "error";
      status.textContent = err.message;
      save.disabled = false;
    }
  });
  return el("div", { className: "assistant-save-action" }, save, status);
}

function generalView(data, { postId, onSaved, question }) {
  const general = el("section", { className: "assistant-general" },
    el("p", { className: "assistant-label", textContent: "AI 설명" }),
    markdownBlock(data.answer_html));
  const note = `Q: ${question}\n\nA : ${data.answer}`; // 사용자가 정한 저장 원문 형식(두 문단)
  if (postId) {
    general.append(el("p", { className: "meta", textContent: "내용을 확인한 뒤 저장하면 작성자는 AI로 표시됩니다." }),
      saveNoteAction(postId, note, "AI 설명을 note로 저장", onSaved));
  }
  return general;
}
