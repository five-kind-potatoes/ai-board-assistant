// 독립 Agent 탭(#/agent): 질문 하나로 서버의 생각→행동→판단 루프를 실행한다. 서버 응답 글자는 textContent로만 넣고,
// 링크는 서버가 이번 실행의 도구 결과 Notebook ID로 만든 actions(첫 하나)·sources(답변 근거)만 쓴다(화면에서 링크를 지어내지 않는다).
import { api } from "./api.js";
import { app, el, setLoading } from "./dom.js";
import { isCurrent } from "./view.js";

const STOPPED = { llm_limit: "단계 한도에 도달해 지금까지의 근거로 마쳤습니다.", llm_error: "AI 응답 오류로 중단했습니다." };

function stepView(s) {
  const input = s.input && Object.keys(s.input).length ? ` ${JSON.stringify(s.input)}` : "";
  const lines = [s.thought && `생각: ${s.thought}`, `행동: ${s.action}${input}`, `관찰: ${s.observation} (${s.status})`,
    s.judgment && `판단: ${s.judgment}`].filter(Boolean);
  return el("li", { className: `agent-step is-${s.status}` }, ...lines.map((line) => el("p", { textContent: line })));
}

// 답의 "- "·"• "·"* " 줄은 목록 항목, 나머지 줄은 문단이다. 빈 줄은 건너뛰고 목록을 끊지 않는다. 글자는 textContent로만.
const BULLET = /^\s*[-•*]\s+/;
function answerView(text) {
  const box = el("div", { className: "agent-answer" });
  let list = null;
  for (const line of text.split("\n").filter((l) => l.trim())) {
    if (BULLET.test(line)) {
      if (!list) box.append(list = el("ul"));
      list.append(el("li", { textContent: line.replace(BULLET, "").trim() }));
    } else {
      list = null;
      box.append(el("p", { textContent: line.trim() }));
    }
  }
  return box;
}

function view(data) {
  const parts = [];
  // 도구 실패는 근거 부족과 다르다: 실패면 오류 목록만 보인다.
  if (data.grounded === false && !data.errors?.length) parts.push(el("p", { className: "agent-ungrounded", textContent: "근거 부족" }));
  if (data.errors?.length) {
    parts.push(el("ul", { className: "agent-errors", role: "alert" },
      ...data.errors.map((e) => el("li", { textContent: `${e.tool}: ${e.message}` }))));
  }
  if (STOPPED[data.stopped]) parts.push(el("p", { className: "meta", textContent: STOPPED[data.stopped] }));
  if (data.answer) parts.push(answerView(data.answer));
  const action = data.actions?.[0]; // 추천 이동은 가장 관련 높은 하나뿐
  if (action) {
    parts.push(el("div", { className: "agent-actions" },
      el("a", { className: "agent-action is-primary", href: action.href, textContent: action.label })));
    // 범용 학습 팁·점수 안내는 추천 답(진짜 솔루션)과 섞지 않고 고정 문구의 작은 보조 블록으로 둔다.
    parts.push(el("aside", { className: "agent-tips", ariaLabel: "학습 팁" },
      el("p", { textContent: "학습 팁" }),
      el("p", { textContent: "약한 구간을 다시 읽기 → 책을 덮고 설명해 보기 → 그 구간 퀴즈로 확인하기" }),
      el("p", { textContent: "점수는 최근 퀴즈 판단 기준이며 숙달 증명이 아닙니다." })));
  }
  const sources = data.sources ?? [];
  if (sources.length) {
    parts.push(el("aside", { className: "agent-sources", ariaLabel: "답변 근거 Notebook" },
      el("p", { textContent: "답변 근거 Notebook" }), el("ul", {}, ...sources.map((s) =>
        el("li", {}, el("a", { href: `#/posts/${encodeURIComponent(s.id)}`, textContent: s.title }))))));
  }
  const steps = data.steps ?? [];
  parts.push(el("details", { className: "agent-trace" },
    el("summary", { textContent: `개발자용 실행 기록 (생각 → 행동 → 관찰 → 판단) · ${steps.length}단계` }),
    el("ol", { className: "agent-steps" }, ...steps.map(stepView))));
  return parts;
}

export function renderAgent(token) {
  const question = el("textarea", { id: "agent-question", required: true, maxLength: 1000, rows: 3,
    placeholder: "예: 어떤 공부를 시작해볼까 · TCP 3-way handshake가 뭐야? · Network 공부 순서와 핵심 개념을 알려 줘" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "Agent 실행" });
  const result = el("section", { className: "agent-result", "aria-live": "polite" });
  const form = el("form", { className: "editor-form agent-form" },
    el("label", { htmlFor: "agent-question", textContent: "질문" }), question, submit);
  let busy = false; // 이미 시작된 제출은 버튼 상태만으로 막지 못한다
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    setLoading(submit, true);
    result.replaceChildren(el("p", { className: "meta", textContent: "Agent가 생각하고 도구를 실행하는 중… (AI 응답 최대 4번)" }));
    try {
      const data = await api("/api/agent/run", { method: "POST", body: JSON.stringify({ question: question.value.trim() }) });
      if (isCurrent(token)) result.replaceChildren(...view(data));
    } catch (error) {
      if (isCurrent(token)) result.replaceChildren(el("p", { className: "error", role: "alert", textContent: error.message }));
    } finally {
      busy = false;
      setLoading(submit, false);
    }
  });
  app.replaceChildren(el("div", { className: "agent-page" }, el("h1", { textContent: "AI Agent" }),
    el("p", { className: "meta", textContent: "Agent가 학습 상태·구간 이해도·Notebook 검색 도구를 스스로 골라 답하고 관련 Notebook으로 안내합니다. 읽기만 하고 저장하지 않습니다." }),
    form, result));
}
