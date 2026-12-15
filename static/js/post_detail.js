// 회고 상세: 본문, 댓글, AI 요약 (에이전트가 get_post로 글을 열어 본문과 댓글 흐름을 정리해요)

const postBox = document.getElementById("post");
const postId = postBox.dataset.postId;
const commentList = document.getElementById("comment-list");
const commentForm = document.getElementById("comment-form");
const summaryBox = document.getElementById("ai-summary");
let memberOf = null;
let post = null;
let sprintNumbers = {};

function renderPost() {
  const mine = post.author_id === getMe();
  const edited = post.updated_at && post.updated_at !== post.created_at;

  setChildren(postBox,
    el("header", { class: "post-head" },
      el("h1", {}, post.title),
      el("div", { class: "post-meta" },
        sprintBadge(sprintNumbers, post.sprint_id),
        authorChip(memberOf(post.author_id)),
        el("span", { class: "muted" }, formatDateTime(post.created_at) + (edited ? " (수정됨)" : "")),
        tagList(post.tags)),
    ),
    el("div", { class: "post-content" }, post.content),
    el("div", { class: "row post-actions" },
      el("button", { type: "button", class: "btn", id: "summary-btn", onclick: summarize }, "🤖 AI 요약"),
      mine ? el("a", { href: `/posts/${postId}/edit`, class: "btn" }, "고치기") : null,
      mine ? el("button", { type: "button", class: "btn danger", onclick: deletePost }, "삭제") : null),
  );
}

async function summarize() {
  const button = document.getElementById("summary-btn");
  button.disabled = true;
  summaryBox.hidden = false;
  setChildren(summaryBox, el("p", { class: "muted" }, "AI 매니저가 글과 댓글을 읽는 중이에요…"));
  try {
    const res = await api("/api/agent/run", {
      method: "POST",
      body: { message: "이 글의 본문과 댓글 흐름을 정리해 줘", post_id: postId },
    });
    setChildren(summaryBox,
      el("h2", {}, "🤖 AI 요약"),
      el("p", { class: "answer-text" }, res.answer),
      toolList(res),
      failureList(res));
  } catch (err) {
    setChildren(summaryBox, el("p", { class: "error-text" }, err.message));
  } finally {
    button.disabled = false;
  }
}

function renderComments() {
  const comments = post.comments;
  document.getElementById("comment-title").textContent = `댓글 ${comments.length}`;
  if (!comments.length) {
    commentList.replaceChildren(el("li", { class: "muted" }, "첫 댓글을 남겨 보세요."));
    return;
  }
  commentList.replaceChildren(...comments.map((c) =>
    el("li", { class: "comment" },
      el("div", { class: "comment-head" },
        authorChip(memberOf(c.author_id)),
        el("span", { class: "muted small" }, formatDateTime(c.created_at)),
        c.author_id === getMe()
          ? el("button", { type: "button", class: "icon-btn", "aria-label": "댓글 삭제",
              onclick: () => deleteComment(c) }, "✕")
          : null),
      el("p", { class: "comment-content" }, c.content),
    )));
}

async function load() {
  post = await api(`/api/posts/${postId}`);
  document.title = `${post.title} · 감자밭 협업 AI 매니저`;
  renderPost();
  renderComments();
}

async function deletePost() {
  if (!confirm("이 회고를 지울까요? 달린 댓글도 함께 지워져요.")) return;
  try {
    await api(`/api/posts/${postId}?author_id=${getMe()}`, { method: "DELETE" });
    location.href = "/posts";
  } catch (err) {
    toast(err.message, true);
  }
}

async function deleteComment(comment) {
  if (!confirm("이 댓글을 지울까요?")) return;
  try {
    await api(`/api/comments/${comment.id}?author_id=${getMe()}`, { method: "DELETE" });
    post.comments = post.comments.filter((c) => c.id !== comment.id);
    renderComments();
  } catch (err) {
    toast(err.message, true);
  }
}

commentForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!getMe()) {
    toast("오른쪽 위 '나는'에서 내 이름을 먼저 골라 주세요.", true);
    return;
  }
  const content = commentForm.elements.content.value;
  try {
    const comment = await api(`/api/posts/${postId}/comments`, {
      method: "POST",
      body: { author_id: getMe(), content },
    });
    post.comments.push(comment);
    commentForm.reset();
    renderComments();
  } catch (err) {
    toast(err.message, true);
  }
});

Promise.all([membersReady, loadSprintNumbers()]).then(([members, numbers]) => {
  memberOf = memberLookup(members);
  sprintNumbers = numbers;
  return load();
}).catch((err) => {
  postBox.replaceChildren(el("p", { class: "muted" }, err.message));
});

// "나는 OO"를 바꾸면 고치기·삭제 버튼을 다시 그려요
document.addEventListener("me-changed", () => {
  if (post) { renderPost(); renderComments(); }
});
