// 독립 Agent 페이지: 요청 내용은 textContent로만 출력하고 기존 가이드·편집 화면은 변경하지 않는다.
import { api } from "./api.js";
import { app, el, setLoading } from "./dom.js";
import { isCurrent } from "./view.js";

const option = (value, label) => el("option", { value, textContent: label });

export function renderAgent(token) {
  const question = el("textarea", { id: "agent-question", required: true, maxLength: 1000, rows: 4 });
  const kind = el("select", { id: "agent-type" },
    option("auto", "자동 분류"), option("order", "학습 순서"), option("method", "공부 방법"),
    option("question", "Notebook 근거 질문"), option("duplicate", "중복 확인"), option("writing", "글쓰기 보조"));
  const notebook = el("input", { id: "agent-notebook", type: "text", placeholder: "Notebook ID (공부 방법에서 선택)", pattern: "[0-9a-f]{24}" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "Agent 실행" });
  const result = el("section", { className: "agent-result", "aria-live": "polite" });
  const form = el("form", { className: "editor-form agent-form" },
    el("label", { htmlFor: "agent-question", textContent: "질문 또는 초안" }), question,
    el("label", { htmlFor: "agent-type", textContent: "요청 유형" }), kind,
    el("label", { htmlFor: "agent-notebook", textContent: "복습할 Notebook ID (선택)" }), notebook, submit);
  let busy = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    setLoading(submit, true);
    result.replaceChildren(el("p", { className: "meta", textContent: "도구를 실행하는 중…" }));
    try {
      const payload = { question: question.value.trim(), type: kind.value || "auto" };
      if (notebook.value.trim()) payload.notebook_id = notebook.value.trim();
      const data = await api("/api/agent/run", { method: "POST", body: JSON.stringify(payload) });
      if (!isCurrent(token)) return;
      const items = (data.sources || []).map((source) => el("li", {},
        el("a", { href: `#/posts/${encodeURIComponent(source.id)}`, textContent: source.title })));
      result.replaceChildren(
        el("h2", { textContent: "Agent 답변" }), el("p", { textContent: data.answer || "결과가 없습니다." }),
        el("h3", { textContent: "참고 Notebook" }),
        items.length ? el("ul", {}, ...items) : el("p", { className: "meta", textContent: "표시할 참고 Notebook이 없습니다." }),
        el("h3", { textContent: "사용 도구" }), el("p", { textContent: data.tools.join(" → ") }),
        el("h3", { textContent: "실행 로그" }),
        el("ol", {}, ...data.log.map((step) => el("li", { textContent: `${step.tool}: ${step.status}${step.error ? ` — ${step.error}` : ""}` }))));
    } catch (error) {
      if (isCurrent(token)) result.replaceChildren(el("p", { className: "error", role: "alert", textContent: error.message }));
    } finally {
      busy = false;
      setLoading(submit, false);
    }
  });
  app.replaceChildren(el("div", { className: "agent-page" }, el("h1", { textContent: "AI Agent" }),
    el("p", { className: "meta", textContent: "학습 계획·복습·Notebook 근거 질문·중복 확인·글쓰기 보조를 시험합니다. 자동 저장하지 않습니다." }),
    form, result));
}
