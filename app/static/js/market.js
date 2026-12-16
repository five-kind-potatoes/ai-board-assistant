// 마켓 탭: 시세표 갱신 + TradingView 차트 위젯 전환.
(() => {
const POLL_MS = 5000;                 // 서버 캐시가 3초라서 5초 주기면 매번 새 값에 가깝습니다.
const rowsEl = document.getElementById("market-rows");
const statusEl = document.getElementById("market-status");
if (!rowsEl) return;

const rows = new Map([...rowsEl.querySelectorAll("tr")].map((tr) => [tr.dataset.symbol, tr]));
const lastPrice = new Map();          // 가격이 바뀐 칸만 잠깐 깜빡이게 하려고 직전 값을 기억

// 업비트 표기 관례: 100원 미만 코인은 소수점 둘째 자리까지 (예: 도지 64.5원)
function formatPrice(p) {
  return p.toLocaleString("ko-KR", { maximumFractionDigits: p < 100 ? 2 : 0 });
}

function formatVolume(krw) {
  return `${Math.round(krw / 1e8).toLocaleString("ko-KR")}억`;
}

function signClass(n) {
  return n > 0 ? "up" : n < 0 ? "down" : "";
}

function render(data) {
  for (const t of data.tickers) {
    const tr = rows.get(t.symbol);
    if (!tr) continue;
    const cls = signClass(t.change_pct);
    const priceEl = tr.querySelector(".price");
    priceEl.textContent = formatPrice(t.price);
    priceEl.className = `num price ${cls}`;
    const changeEl = tr.querySelector(".change");
    changeEl.textContent = `${t.change_pct > 0 ? "+" : ""}${t.change_pct.toFixed(2)}%`;
    changeEl.className = `num change ${cls}`;
    tr.querySelector(".volume").textContent = formatVolume(t.volume_krw_24h);

    const prev = lastPrice.get(t.symbol);
    if (prev !== undefined && prev !== t.price) {
      priceEl.classList.add(t.price > prev ? "flash-up" : "flash-down");
      setTimeout(() => priceEl.classList.remove("flash-up", "flash-down"), 600);
    }
    lastPrice.set(t.symbol, t.price);
  }
  const time = new Date(data.fetched_at).toLocaleTimeString("ko-KR", { hour12: false });
  statusEl.textContent = data.stale
    ? `업비트 연결이 잠시 끊겼어요. ${time} 시세를 보여주는 중`
    : `업비트 기준 · ${time} 갱신 · 5초마다 자동 갱신`;
}

async function poll() {
  if (document.hidden) return;        // 다른 탭을 보고 있을 땐 호출하지 않음
  try {
    const res = await fetch("/api/market/tickers");
    const data = await res.json();
    if (!res.ok) throw new Error(data.message || res.statusText);
    render(data);
  } catch (err) {
    statusEl.textContent = `시세를 불러오지 못했어요: ${err.message}`;
  }
}

// ---------- TradingView 차트 ----------
// 공식 임베드 코드는 <div container><div widget/><div copyright/><script src=...>{설정 JSON}</script></div> 형태입니다.
// 스크립트가 widget div를 iframe으로 바꿔 버리므로, 코인을 바꿀 때는 tv-frame 안을 통째로 새로 만듭니다.
// 약관: copyright(TradingView 표기/링크)는 지우면 안 되므로 매번 같이 다시 넣습니다.
const frame = document.getElementById("tv-frame");

function el(tag, props = {}, children = []) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function loadChart(tr) {
  const symbol = tr.dataset.symbol;
  const link = el("a", {
    href: `https://kr.tradingview.com/symbols/${symbol}KRW/?exchange=UPBIT`,
    rel: "noopener nofollow", target: "_blank", textContent: `${symbol}KRW 차트 제공: TradingView`,
  });
  const script = el("script", {
    src: "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js",
    async: true,
    textContent: JSON.stringify({
      autosize: true,                 // tv-frame 크기에 맞춤
      symbol: tr.dataset.tv,          // 예: UPBIT:BTCKRW
      interval: "60",                 // 1시간 봉 (위젯 안에서 바꿀 수 있음)
      timezone: "Asia/Seoul",
      theme: "light",
      style: "1",                     // 캔들
      locale: "kr",
      allow_symbol_change: false,     // 코인 전환은 왼쪽 시세표로만
      save_image: false,
      calendar: false,
      support_host: "https://www.tradingview.com",
    }),
  });
  frame.replaceChildren(el("div", { className: "tradingview-widget-container" }, [
    el("div", { className: "tradingview-widget-container__widget" }),
    el("div", { className: "tradingview-widget-copyright" }, [link]),
    script,
  ]));

  const name = tr.querySelector(".coin-name").textContent;
  document.getElementById("chart-title").replaceChildren(
    name, " ", el("span", { className: "muted", textContent: `${symbol}/KRW` }));

  rows.forEach((r) => r.classList.toggle("selected", r === tr));
  const url = new URL(location.href);
  url.searchParams.set("coin", symbol);
  history.replaceState(null, "", url);  // 새로고침해도 보던 코인 유지
}

rowsEl.addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (tr) loadChart(tr);
});
rowsEl.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr")) {
    e.preventDefault();
    loadChart(e.target);
  }
});

const initial = rows.get(new URLSearchParams(location.search).get("coin")) || rowsEl.querySelector("tr");
loadChart(initial);
poll();
setInterval(poll, POLL_MS);
document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
})();
