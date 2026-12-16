// 홈 피드 "더보기": 다음 20개를 GET /feed/more 로 받아 목록 아래에 붙입니다.
// 서버가 HTML 조각을 주고, 다음 커서는 응답 헤더 X-Next-Cursor 에 담깁니다 (비어 있으면 더 없음).
(() => {
const list = document.querySelector(".news-list");
const items = document.getElementById("news-items");
const button = document.getElementById("more-btn");
if (!list || !button) return;

button.addEventListener("click", async () => {
  const params = new URLSearchParams({
    tab: list.dataset.tab, sort: list.dataset.sort, coin: list.dataset.coin, cursor: button.dataset.cursor,
  });
  button.disabled = true;
  button.textContent = "불러오는 중…";
  try {
    const res = await fetch(`/feed/more?${params}`);
    if (!res.ok) throw new Error(res.status);
    items.insertAdjacentHTML("beforeend", await res.text());   // 우리 서버가 Jinja로 이스케이프한 HTML
    const next = res.headers.get("X-Next-Cursor");
    if (next) {
      button.dataset.cursor = next;
      button.textContent = "더보기";
      button.disabled = false;
    } else {
      button.remove();
    }
  } catch (err) {
    button.textContent = "다시 시도";
    button.disabled = false;
  }
});
})();
