// AI 매니저: 요청하면 에이전트가 유형을 나누고 도구를 골라 쓰며 답해요 (POST /api/agent/run)
// 답 아래에 요청 유형, 사용한 도구, 확인하지 못한 것, 근거를 보여 줘요.
// 이 화면에서 주고받은 질문과 답은 저장하지 않아요. 새로고침하면 사라져요 (실행 로그는 tool_logs에 남아요).

const EXAMPLES = [
  "로그인 방식 뭐로 정했지?",
  "PR 리뷰 규칙이 어떻게 바뀌었어?",
  "이번 스프린트 목표랑 지난 Try 뭐였지?",
  "배포할 때 지키기로 한 규칙은?",
];

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const button = document.getElementById("ask-btn");
const answers = document.getElementById("answers");

function sourceItem(source) {
  const [head, ...body] = source.text.split("\n");
  return el("li", { class: "source" },
    el("a", { href: source.url, class: "source-head" },
      el("span", { class: "source-num" }, `[${source.number}]`),
      head),
    el("p", { class: "muted clamp" }, body.join(" ")));
}

function toolBadge(tool) {
  const label = tool.calls > 1 ? `${tool.name} ×${tool.calls}` : tool.name;
  return el("span", { class: `tool-badge${tool.failed ? " failed" : ""}`, title: tool.failed ? `${tool.failed}번 실패` : "성공" },
    `${tool.failed ? "✗" : "✓"} ${label}`);
}

function answerCard(question) {
  const meta = el("div", { class: "run-meta" });
  const body = el("p", { class: "answer-text muted" }, "요청을 살펴보는 중이에요…");
  const details = el("div", { class: "answer-card" });
  const card = el("article", { class: "card answer-card" },
    el("p", { class: "question" }, `Q. ${question}`), meta, body, details);
  return { card, meta, body, details };
}

function showResult(view, res) {
  setChildren(view.meta,
    el("span", { class: "type-badge" }, res.type_label),
    el("span", { class: "muted" }, res.reason));
  view.body.textContent = res.answer;
  view.body.classList.remove("muted");

  const parts = [];
  parts.push(el("div", { class: "tool-list" },
    el("span", { class: "source-title" }, "사용한 도구"),
    ...(res.tools_used.length ? res.tools_used.map(toolBadge) : [el("span", { class: "muted" }, "없음")]),
    res.hit_limit ? el("span", { class: "muted" }, "(반복 한도에 닿아서 멈췄어요)") : null));
  if (res.failures.length) {
    parts.push(el("p", { class: "source-title" }, "확인하지 못한 것"),
      el("ul", { class: "failure-list error-text" },
        ...res.failures.map((f) => el("li", {}, `${f.tool}: [${f.code}] ${f.message}`))));
  }
  if (res.sources.length) {
    parts.push(el("p", { class: "source-title" }, "근거"),
      el("ul", { class: "source-list" }, ...res.sources.map(sourceItem)));
  }
  setChildren(view.details, ...parts);
}

async function ask(message) {
  const view = answerCard(message);
  answers.prepend(view.card);
  button.disabled = true;
  try {
    showResult(view, await api("/api/agent/run", { method: "POST", body: { message } }));
  } catch (err) {
    view.body.textContent = err.message;
    view.body.classList.add("error-text");
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  input.value = "";
  ask(question);
});

input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    form.requestSubmit();
  }
});

setChildren(document.getElementById("examples"),
  ...EXAMPLES.map((q) => el("button", { type: "button", class: "chip", onclick: () => ask(q) }, q)));
