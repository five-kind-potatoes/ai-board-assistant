// 회고 쓰기·고치기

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
  updateCount();
}

if (editId) {
  membersReady.then(loadForEdit).catch((err) => toast(err.message, true));
}
