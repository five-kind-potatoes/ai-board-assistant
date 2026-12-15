// 회고 쓰기·고치기, AI로 점검 (에이전트가 비슷한 글을 찾고, 제목과 태그를 추천해요. 저장은 사람이 해요)

const postForm = document.getElementById("post-form");
const editId = postForm.dataset.postId; // 비어 있으면 새 글
const contentCount = document.getElementById("content-count");
let dirty = false;

function updateCount() {
  contentCount.textContent = `${postForm.elements.content.value.length}/5000`;
}

postForm.addEventListener("input", () => { dirty = true; updateCount(); });

postForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!getMe()) {
    toast("오른쪽 위 '나는'에서 내 이름을 먼저 골라 주세요.", true);
    return;
  }
  const body = { ...Object.fromEntries(new FormData(postForm)), author_id: getMe() };
  body.tags = body.tags.split(",").map((t) => t.trim().replace(/^#/, "")).filter(Boolean);
  try {
    const saved = editId
      ? await api(`/api/posts/${editId}`, { method: "PUT", body })
      : await api("/api/posts", { method: "POST", body });
    dirty = false;
    location.href = `/posts/${saved.id}`;
  } catch (err) {
    toast(err.message, true);
  }
});

window.addEventListener("beforeunload", (e) => {
  if (dirty) e.preventDefault();
});

async function loadForEdit() {
  const post = await api(`/api/posts/${editId}`);
  if (post.author_id !== getMe()) {
    postForm.replaceChildren(el("p", { class: "muted" }, "내가 쓴 회고만 고칠 수 있어요."));
    return;
  }
  postForm.elements.title.value = post.title;
  postForm.elements.content.value = post.content;
  postForm.elements.tags.value = (post.tags || []).join(", ");
  updateCount();
}

if (editId) {
  membersReady.then(loadForEdit).catch((err) => toast(err.message, true));
}


// ---------- AI로 점검 ----------

const checkButton = document.getElementById("check-btn");
const reviewBox = document.getElementById("ai-review");

function relatedItem(post) {
  return el("li", { class: "source" },
    el("a", { href: post.url, class: "source-head", target: "_blank" }, post.title),
    el("span", { class: "muted small" }, `${post.author} · ${post.date}`,
      post.score !== undefined ? ` · 유사도 ${post.score}` : ""),
    tagList(post.tags));
}

function fillTitle(title) {
  postForm.elements.title.value = title;
  dirty = true;
  toast("추천 제목을 넣었어요.");
}

function fillTags(tags) {
  postForm.elements.tags.value = tags.join(", ");
  dirty = true;
  toast("추천 태그를 넣었어요.");
}

function showReview(res) {
  const review = res.draft_review;
  const parts = [el("h2", {}, "🤖 AI 점검 결과")];
  if (!review) {  // 초안 점검이 아닌 유형으로 나뉘었거나 형식이 맞지 않을 때는 답만 보여 줘요
    parts.push(el("p", { class: "answer-text" }, res.answer), toolList(res), failureList(res));
    setChildren(reviewBox, ...parts);
    return;
  }
  parts.push(
    el("div", { class: "run-meta" }, el("span", { class: `type-badge verdict-${review.verdict}` }, review.verdict_label)),
    el("p", { class: "answer-text" }, res.answer));

  if (review.recommendation === "comment" && review.comment_post) {
    parts.push(el("p", { class: "suggest" }, "💬 새 글 대신 ",
      el("a", { href: `${review.comment_post.url}#comment-form`, target: "_blank" }, `'${review.comment_post.title}'`),
      "에 댓글로 남기는 걸 추천해요."));
  } else {
    parts.push(el("p", { class: "suggest" }, "📝 새 글로 올려도 좋아요."));
  }
  if (review.suggested_title) {
    parts.push(el("div", { class: "row suggest" },
      el("span", {}, `추천 제목: ${review.suggested_title}`),
      el("button", { type: "button", class: "btn small-btn", onclick: () => fillTitle(review.suggested_title) }, "제목 바꾸기")));
  }
  if (review.suggested_tags.length) {
    parts.push(el("div", { class: "row suggest" },
      el("span", {}, "추천 태그: "), tagList(review.suggested_tags),
      el("button", { type: "button", class: "btn small-btn", onclick: () => fillTags(review.suggested_tags) }, "추천 태그 넣기")));
  }
  if (review.related.length) {
    parts.push(el("p", { class: "source-title" }, "관련 글"),
      el("ul", { class: "source-list" }, ...review.related.map(relatedItem)));
  }
  parts.push(toolList(res), failureList(res));
  setChildren(reviewBox, ...parts);
}

checkButton.addEventListener("click", async () => {
  const title = postForm.elements.title.value.trim();
  const content = postForm.elements.content.value.trim();
  if (!content) {
    toast("점검할 내용을 먼저 써 주세요.", true);
    return;
  }
  checkButton.disabled = true;
  reviewBox.hidden = false;
  setChildren(reviewBox, el("p", { class: "muted" }, "AI 매니저가 비슷한 글을 찾아보는 중이에요… (10~20초)"));
  try {
    showReview(await api("/api/agent/run", {
      method: "POST",
      body: { message: "이 회고 초안을 새 글로 올려도 될까? 비슷한 글이 있는지 보고, 제목과 태그도 추천해 줘",
              draft: { title, content } },
    }));
  } catch (err) {
    setChildren(reviewBox, el("p", { class: "error-text" }, err.message));
  } finally {
    checkButton.disabled = false;
  }
});
