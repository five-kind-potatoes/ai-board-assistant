// 회고 목록: 최신순, 작성자로 걸러 보기

const filterBox = document.getElementById("filter");
const postList = document.getElementById("post-list");
let selectedAuthor = new URLSearchParams(location.search).get("author") || "";
let sprintNumbers = {};

function renderFilter(members) {
  const chip = (id, label) => el("button", {
    type: "button",
    class: `chip${selectedAuthor === id ? " selected" : ""}`,
    "aria-pressed": String(selectedAuthor === id),
    onclick: () => {
      selectedAuthor = id;
      const url = id ? `/posts?author=${id}` : "/posts";
      history.replaceState(null, "", url);
      renderFilter(members);
      loadPosts(members);
    },
  }, label);
  filterBox.replaceChildren(chip("", "전체"), ...members.map((m) => chip(m.id, m.name)));
}

async function loadPosts(members) {
  const memberOf = memberLookup(members);
  const query = selectedAuthor ? `?author_id=${selectedAuthor}` : "";
  const posts = await api(`/api/posts${query}`);

  if (!posts.length) {
    postList.replaceChildren(el("li", { class: "card muted empty-board" },
      selectedAuthor ? "이 팀원이 쓴 회고가 아직 없어요." : "아직 회고가 없어요. 첫 회고를 남겨 보세요 🌱"));
    return;
  }

  postList.replaceChildren(...posts.map((post) =>
    el("li", {},
      el("a", { href: `/posts/${post.id}`, class: "card post-item" },
        el("div", { class: "post-item-head" },
          el("strong", { class: "post-title" }, post.title),
          post.comment_count ? el("span", { class: "comment-count" }, `💬 ${post.comment_count}`) : null),
        el("p", { class: "post-preview" }, post.preview),
        el("div", { class: "post-meta" },
          sprintBadge(sprintNumbers, post.sprint_id),
          authorChip(memberOf(post.author_id)),
          el("span", { class: "muted" }, formatDateTime(post.created_at)),
          tagList(post.tags)),
      ))));
}

Promise.all([membersReady, loadSprintNumbers()]).then(([members, numbers]) => {
  sprintNumbers = numbers;
  if (selectedAuthor && !members.some((m) => m.id === selectedAuthor)) selectedAuthor = "";
  renderFilter(members);
  return loadPosts(members);
}).catch((err) => toast(err.message, true));
