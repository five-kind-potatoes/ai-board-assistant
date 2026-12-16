// AI 도우미 팝업: 질문을 POST /api/agent/run 으로 보내고 답변, 참고 게시글, 사용한 tool을 보여 줍니다.
(() => {
const toggle = document.getElementById("chat-toggle");
const panel = document.getElementById("chat-panel");
const closeBtn = document.getElementById("chat-close");
const form = document.getElementById("chat-form");
const input = document.getElementById("chat-input");
const log = document.getElementById("chat-log");
if (!toggle) return;

// 대화 기록용 세션 ID: 탭을 닫으면 사라지는 sessionStorage에 둡니다 (서버는 최근 5턴만 30분 기억)
function sessionId() {
  let id = sessionStorage.getItem("agent-session");
  if (!id) {
    id = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2)).slice(0, 32);
    sessionStorage.setItem("agent-session", id);
  }
  return id;
}

// 상세 화면이면 그 글 ID를 함께 보냅니다 ("이 글 댓글 요약해줘")
function currentPostId() {
  const el = document.querySelector("[data-post-id]");
  return el ? Number(el.dataset.postId) : null;
}

function setOpen(open) {
  panel.hidden = !open;
  toggle.setAttribute("aria-expanded", String(open));
  if (open) input.focus();
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;      // textContent: 답변 속 HTML이 실행되지 않게
  return node;
}

function addMessage(text, who) {
  const div = el("div", `msg ${who}`, text);
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
  return div;
}

function addAnswer(r) {
  const div = addMessage(r.answer, r.status === "ok" ? "bot" : "bot stopped");
  if (r.posts && r.posts.length) {                       // 참고 게시글 (작성일 포함: 과거 글이라는 표시)
    const list = el("ul", "msg-refs");
    for (const p of r.posts) {
      const li = el("li");
      const a = el("a", "", `#${p.id} ${p.title}`);
      a.href = p.url;
      li.appendChild(a);
      if (p.created_at) li.appendChild(el("span", "muted", ` · ${p.created_at.slice(0, 10)}`));
      list.appendChild(li);
    }
    div.appendChild(list);
  }
  const meta = [];
  if (r.request_type_label) meta.push(`유형: ${r.request_type_label}`);
  meta.push(`사용한 tool: ${r.used_tools.length ? r.used_tools.join(", ") : "없음"}`);
  if (r.status !== "ok") meta.push(`중단 이유: ${r.reason}`);
  div.appendChild(el("div", "msg-meta", meta.join(" · ")));
  log.scrollTop = log.scrollHeight;
}

toggle.addEventListener("click", () => setOpen(panel.hidden));
closeBtn.addEventListener("click", () => setOpen(false));
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  addMessage(question, "user");
  input.value = "";
  const button = form.querySelector("button");
  button.disabled = true;
  const waiting = addMessage("생각하는 중… (tool을 고르고 실행합니다)", "bot muted");
  try {
    const res = await fetch("/api/agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, session_id: sessionId(), post_id: currentPostId() }),
    });
    const body = await res.json();
    waiting.remove();
    if (!res.ok) addMessage(body.message || `오류 (${res.status})`, "bot stopped");
    else addAnswer(body);
  } catch (err) {
    waiting.remove();
    addMessage("서버에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.", "bot stopped");
  } finally {
    button.disabled = false;
    input.focus();
  }
});
})();
