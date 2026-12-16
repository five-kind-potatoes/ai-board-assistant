// 글쓰기: POST /api/posts 로 저장하고 상세 화면으로 이동
(() => {
const form = document.getElementById("post-form");
const errorBox = document.getElementById("post-error");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorBox.hidden = true;
  const data = Object.fromEntries(new FormData(form));
  try {
    const res = await fetch("/api/posts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    const body = await res.json();
    if (!res.ok) throw new Error(body.message || `저장 실패 (${res.status})`);
    location.href = `/posts/${body.id}`;
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  }
});

// "AI로 점검" (과제 10. 통합 시나리오): 초안을 Agent에 보내 중복·관련 글·제목·태그·시세 확인 결과를 받습니다.
const checkBtn = document.getElementById("ai-check-btn");
const checkBox = document.getElementById("ai-check-result");
const LEVEL = { high: "높음", medium: "보통", low: "낮음" };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function row(label, valueNode) {
  const div = el("div", "check-row");
  div.appendChild(el("b", "", label));
  div.appendChild(typeof valueNode === "string" ? el("span", "", valueNode) : valueNode);
  return div;
}

function renderCheck(r) {
  checkBox.replaceChildren();
  if (r.status !== "ok" || !r.check) {
    checkBox.appendChild(el("p", "error", r.answer));
  } else {
    const c = r.check;
    checkBox.appendChild(row("중복 가능성", `${LEVEL[c.duplicate_level] || c.duplicate_level} — ${c.recommendation || ""}`));
    checkBox.appendChild(row("제안", (c.suggestion === "comment" ? "기존 글에 댓글로 남기기" : "새 글로 올리기") +
      (c.suggestion_reason ? ` (${c.suggestion_reason})` : "")));

    if (c.related_posts.length) {
      const list = el("ul");
      for (const p of c.related_posts) {
        const li = el("li");
        const a = el("a", "", `#${p.post_id} ${p.title}`);
        a.href = `/posts/${p.post_id}`;
        a.target = "_blank";
        li.appendChild(a);
        li.appendChild(el("span", "muted", ` · 유사도 ${p.similarity}`));
        list.appendChild(li);
      }
      checkBox.appendChild(row("관련 글", list));
    }
    if (c.improved_title) {
      const wrap = el("span", "", c.improved_title + " ");
      const apply = el("button", "pill-btn small", "제목에 적용");
      apply.type = "button";
      apply.addEventListener("click", () => { form.elements.title.value = c.improved_title; });
      wrap.appendChild(apply);
      checkBox.appendChild(row("추천 제목", wrap));
    }
    if (c.tags.length) {
      const wrap = el("span", "", c.tags.map((t) => `#${t}`).join(" ") + " ");
      const apply = el("button", "pill-btn small", "태그에 적용");
      apply.type = "button";
      apply.addEventListener("click", () => { form.elements.tags.value = c.tags.join(", "); });
      wrap.appendChild(apply);
      checkBox.appendChild(row("추천 태그", wrap));
    }
    if (c.price_check) checkBox.appendChild(row("시세 확인", c.price_check));
    if (r.answer) checkBox.appendChild(row("요약", r.answer));
  }
  checkBox.appendChild(el("p", "muted", `사용한 tool: ${r.used_tools.join(", ") || "없음"}` +
    (r.status !== "ok" ? ` · 중단 이유: ${r.reason}` : "")));
  checkBox.hidden = false;
}

checkBtn.addEventListener("click", async () => {
  const data = Object.fromEntries(new FormData(form));
  checkBtn.disabled = true;
  checkBox.replaceChildren(el("p", "muted", "점검 중… 비슷한 글 검색 → 관련 글 확인 → 제목·태그 추천"));
  checkBox.hidden = false;
  try {
    const res = await fetch("/api/agent/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "check_draft", draft: { title: data.title, body: data.body } }),
    });
    const body = await res.json();
    if (!res.ok) checkBox.replaceChildren(el("p", "error", body.message || `점검 실패 (${res.status})`));
    else renderCheck(body);
  } catch (err) {
    checkBox.replaceChildren(el("p", "error", "서버에 연결하지 못했습니다."));
  } finally {
    checkBtn.disabled = false;
  }
});
})();
