// AI 매니저: 요청하면 에이전트가 유형을 나누고 도구를 골라 쓰며 답해요 (POST /api/agent/run)
// 답 아래에 요청 유형, 사용한 도구, 확인하지 못한 것, 근거를 보여 줘요.
// 이 화면에서 주고받은 질문과 답은 저장하지 않아요. 새로고침하면 사라져요 (실행 로그는 tool_logs에 남아요).

const EXAMPLES = [
  "로그인 방식 뭐로 정했지?",
  "PR 리뷰 규칙이 어떻게 바뀌었어?",
  "이번 스프린트 목표랑 지난 Try 뭐였지?",
  "PR 리뷰 규칙 바꾼 글 댓글 흐름 정리해 줘",
  "지난주 많이 나온 주제 정리해 줘",
];

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const button = document.getElementById("ask-btn");
const answers = document.getElementById("answers");

function sourceItem(source) {
  const [head, ...body] = source.text.split("\n");
  return el("li", { class: "source" },
    el("a", { href: source.url, class: "source-head", ...(source.url.startsWith("http") && !source.url.startsWith(location.origin) ? { target: "_blank", rel: "noopener" } : {}) },
      el("span", { class: "source-num" }, `[${source.number}]`),
      head),
    el("p", { class: "muted clamp" }, body.join(" ")));
}

function postLink(post) {
  return el("li", { class: "source" },
    el("a", { href: post.url, class: "source-head" }, post.title),
    el("span", { class: "muted small" }, `${post.author} · ${post.date}`, post.score ? ` · 유사도 ${post.score}` : ""));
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

  const parts = [toolList(res), failureList(res)];
  const review = res.draft_review;
  if (review) {
    parts.push(el("p", { class: "muted" }, `판단: ${review.verdict_label} · 추천 제목: ${review.suggested_title} · 추천 태그: ${review.suggested_tags.map((t) => "#" + t).join(" ")}`));
  }
  const posts = review ? review.related : res.opened_posts;
  if (posts.length) {
    parts.push(el("p", { class: "source-title" }, review ? "관련 글" : "열어 본 글"),
      el("ul", { class: "source-list" }, ...posts.map(postLink)));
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

// 데일리 브리핑: 이번 스프린트, 리뷰 기다리는 PR, 멈춘 이슈, 지난 Try, 코어타임 주제 제안
document.getElementById("briefing-btn").addEventListener("click", () => ask("오늘 브리핑 해 줘"));

setChildren(document.getElementById("examples"),
  ...EXAMPLES.map((q) => el("button", { type: "button", class: "chip", onclick: () => ask(q) }, q)));
