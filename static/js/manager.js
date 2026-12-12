// AI 매니저: 질문하면 감자밭 기록을 근거로 답해요 (POST /api/manager/ask)
// 이 화면에서 주고받은 질문과 답은 저장하지 않아요. 새로고침하면 사라져요.

const EXAMPLES = [
  "로그인 방식 뭐로 정했지?",
  "PR 리뷰 규칙이 어떻게 바뀌었어?",
  "지난 스프린트 Try가 뭐였지?",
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

function answerCard(question) {
  const body = el("p", { class: "answer-text muted" }, "기록을 찾아보는 중이에요…");
  const sources = el("div");
  const card = el("article", { class: "card answer-card" },
    el("p", { class: "question" }, `Q. ${question}`), body, sources);
  return { card, body, sources };
}

async function ask(question) {
  const view = answerCard(question);
  answers.prepend(view.card);
  button.disabled = true;
  try {
    const res = await api("/api/manager/ask", { method: "POST", body: { question } });
    view.body.textContent = res.answer;
    view.body.classList.remove("muted");
    if (res.sources.length) {
      setChildren(view.sources,
        el("p", { class: "source-title" }, "근거"),
        el("ul", { class: "source-list" }, ...res.sources.map(sourceItem)));
    }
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
