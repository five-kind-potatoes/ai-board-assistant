// 노트에 질문하기(#/ask): 과제 AI 도우미 필수 요건(질문 입력·근거 답변·참고 게시글)을 맡는다. /api/study/ask 그대로.
// 학습 가이드 하단의 접힌 영역에서 옮겨 왔다(가이드는 관심사 방향만 보인다).
import { api } from "./api.js";
import { app, el, formValues, setLoading } from "./dom.js";
import { STATUS, alert, label, noteLink } from "./guide.js";
import { renderMath } from "./math.js";
import { markdownBlock } from "./posts.js";

export function renderAsk() {
  app.replaceChildren(el("section", { className: "ask-page" },
    el("h1", { textContent: "노트에 질문하기" }),
    el("p", { className: "meta", textContent: "내 노트에서 근거를 찾아 답하고 참고한 글을 보여 줍니다. 근거가 부족하면 그렇다고 답합니다." }),
    askForm()));
}

function askForm() {
  const result = el("section", { className: "assistant-result guide-ask-result" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "질문하기" });
  const form = el("form", { className: "editor-form assistant-form guide-ask" },
    el("label", { htmlFor: "guide-question", textContent: "노트 내용·학습 상태 질문" }),
    el("textarea", { id: "guide-question", name: "question", required: true, maxLength: 1000, rows: 3 }),
    submit);
  let busy = false;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    submit.disabled = true;
    setLoading(submit, true);
    result.replaceChildren(el("p", { className: "meta", textContent: "노트에서 근거를 찾는 중입니다…" }));
    try {
      const data = await api("/api/study/ask", { method: "POST", body: JSON.stringify(formValues(form)) });
      result.replaceChildren(...answerView(data));
      await renderMath(result);
    } catch (err) {
      result.replaceChildren(alert(err.message));
    } finally {
      busy = false;
      submit.disabled = false;
      setLoading(submit, false);
    }
  });
  return el("div", {}, form, result);
}

function answerView(data) {
  const answer = data.grounded
    ? [el("div", { className: "assistant-answer" }, label("노트 근거 답변"), markdownBlock(data.answer_html)),
      el("h2", { textContent: "참고 글" }),
      el("ul", { className: "assistant-sources" }, ...data.sources.map((s) =>
        el("li", {}, noteLink(s.id, s.title),
          s.status ? el("span", { className: "guide-status", textContent: STATUS[s.status] }) : null)))]
    : [el("div", { className: "assistant-ungrounded", role: "status" }, label("근거 부족"), markdownBlock(data.answer_html))];
  // AI 제안은 노트 출처가 아니므로 링크를 붙이지 않는다.
  const suggestion = el("section", { className: "guide-suggestion" }, label("AI 제안 기준 · 노트 내용 아님"),
    data.goal_suggestion_html ? markdownBlock(data.goal_suggestion_html)
      : el("p", { className: "meta", textContent: data.suggestion_error || "AI 제안이 없습니다." }));
  return [...answer, suggestion];
}
