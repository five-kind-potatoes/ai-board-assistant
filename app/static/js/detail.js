// 게시글 상세: 호재/악재 반응, 댓글 작성, 공유, "요약 보기"(AI 도우미 팝업으로 질문)
(() => {
const detail = document.querySelector(".detail");
const postId = detail.dataset.postId;

async function postJson(url, data) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.message || `요청 실패 (${res.status})`);
  return body;
}

// 반응: POST /api/posts/<id>/reactions
document.querySelectorAll(".react-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    try {
      const reactions = await postJson(`/api/posts/${postId}/reactions`, { type: btn.dataset.type });
      document.querySelectorAll(".react-btn").forEach((b) => {
        b.querySelector("b").textContent = reactions[b.dataset.type];
      });
      btn.classList.add("pressed");
    } catch (err) {
      alertInline(err.message);
    }
  });
});

// 댓글: POST /api/posts/<id>/comments
const form = document.getElementById("comment-form");
const errorBox = document.getElementById("comment-error");
function alertInline(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorBox.hidden = true;
  const data = Object.fromEntries(new FormData(form));
  try {
    await postJson(`/api/posts/${postId}/comments`, data);
    location.hash = "comments";
    location.reload();
  } catch (err) {
    alertInline(err.message);
  }
});

// 공유: 주소 복사
document.getElementById("share-btn").addEventListener("click", async (event) => {
  try {
    await navigator.clipboard.writeText(location.href.split("#")[0]);
    event.target.textContent = "주소 복사됨";
  } catch {
    event.target.textContent = "복사 실패";
  }
});

// AI 요약: 예전 스텁 대신 AI 도우미 팝업을 열고 "이 글 요약" 질문을 보냅니다.
// 팝업(main.js)이 이 화면의 data-post-id를 함께 보내므로, Agent가 이 글을 기준으로 답합니다.
document.getElementById("ai-btn").addEventListener("click", () => {
  const panel = document.getElementById("chat-panel");
  const input = document.getElementById("chat-input");
  const form = document.getElementById("chat-form");
  if (!panel || !input || !form) return;
  if (panel.hidden) document.getElementById("chat-toggle").click();
  input.value = "이 글과 댓글을 요약하고 관련 소식도 알려줘";
  form.requestSubmit();
});
})();
