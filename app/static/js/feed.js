// 홈 피드 (뉴스룸)
// 1) "더보기": 다음 20개를 GET /feed/more 로 받아 목록 아래에 붙입니다.
//    서버가 HTML 조각을 주고, 다음 커서는 응답 헤더 X-Next-Cursor 에 담깁니다 (비어 있으면 더 없음).
// 2) "새 소식 N개 보기": 60초마다 GET /feed/new_count 로 맨 위 글보다 새 글이 있는지 확인합니다.
//    탭이 안 보일 때(다른 탭으로 갔을 때)는 쉬고, 돌아오면 한 번 바로 확인합니다.
(() => {
const list = document.querySelector(".news-list");
const items = document.getElementById("news-items");
if (!list) return;

function filterParams(extra) {
  return new URLSearchParams({ tab: list.dataset.tab, coin: list.dataset.coin, ...extra });
}

// ---------- 더보기 ----------
const moreBtn = document.getElementById("more-btn");
if (moreBtn) {
  moreBtn.addEventListener("click", async () => {
    const params = filterParams({ sort: list.dataset.sort, cursor: moreBtn.dataset.cursor });
    moreBtn.disabled = true;
    moreBtn.textContent = "불러오는 중…";
    try {
      const res = await fetch(`/feed/more?${params}`);
      if (!res.ok) throw new Error(res.status);
      items.insertAdjacentHTML("beforeend", await res.text());   // 우리 서버가 Jinja로 이스케이프한 HTML
      const next = res.headers.get("X-Next-Cursor");
      if (next) {
        moreBtn.dataset.cursor = next;
        moreBtn.textContent = "더보기";
        moreBtn.disabled = false;
      } else {
        moreBtn.remove();
      }
    } catch (err) {
      moreBtn.textContent = "다시 시도";
      moreBtn.disabled = false;
    }
  });
}

// ---------- 새 소식 알림 ----------
const pill = document.getElementById("new-pill");
if (!pill) return;                       // 많이 본 순 정렬에서는 알림을 쓰지 않습니다
const POLL_MS = 60 * 1000;

async function checkNew() {
  if (document.hidden) return;
  try {
    const res = await fetch(`/feed/new_count?${filterParams({ after: list.dataset.top })}`);
    if (!res.ok) return;
    const { count } = await res.json();
    pill.querySelector("b").textContent = count > 50 ? "50+" : count;
    pill.hidden = count === 0;
  } catch (err) {
    // 네트워크 오류는 조용히 넘기고 다음 주기에 다시 확인합니다
  }
}

pill.addEventListener("click", async () => {
  pill.disabled = true;
  try {
    const res = await fetch(`/feed/new?${filterParams({ after: list.dataset.top })}`);
    if (!res.ok) throw new Error(res.status);
    const html = await res.text();
    list.dataset.top = res.headers.get("X-Top-Key") || list.dataset.top;
    // 새 글을 맨 위에 붙이되, 지금 읽던 위치가 밀리지 않게 늘어난 높이만큼 스크롤을 보정합니다
    const before = items.offsetHeight;
    items.insertAdjacentHTML("afterbegin", html);
    window.scrollBy(0, items.offsetHeight - before);
    pill.hidden = true;
    // 그다음 새 글 쪽으로 부드럽게 올라가서 보여 줍니다 (새 글은 잠깐 연한 파랑으로 표시)
    const fresh = [...items.querySelectorAll(".news-item")].slice(0, (html.match(/class="news-item"/g) || []).length);
    fresh.forEach((el) => el.classList.add("is-new"));
    list.scrollIntoView({ behavior: "smooth", block: "start" });
    document.querySelector(".news-list .empty")?.remove();
  } catch (err) {
    // 실패하면 알림을 그대로 두고 다음에 다시 누를 수 있게 합니다
  } finally {
    pill.disabled = false;
  }
});

setInterval(checkNew, POLL_MS);
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkNew(); });
})();
