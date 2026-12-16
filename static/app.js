// ===== 공통 =====
const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
// 지원금 표시: "연 최대 N원 × 최대 M년" (기간 2년 이상일 때만 뒤를 붙임). 금액이 없으면 null
const won = (n, years) => (n || n === 0) && n !== ""
  ? "연 최대 " + Number(n).toLocaleString("ko-KR") + "원" + (years > 1 ? ` × 최대 ${years}년` : "") : null;
let currentPostId = null;
let allPosts = [];          // 서버에서 받은 전체 목록 (필터는 화면에서 처리)
let currentFilter = "all";  // all | apply | auto | loan | etc

// 신청 필요 / 자동 지급 배지 (값이 없으면 신청 필요로 취급)
const TYPE_LABEL = { auto: "자동 지급", apply: "신청 필요", loan: "대출", etc: "기타" };
// 기타(금액 없는 행사·현물 등)는 서버가 etc로 표시 → 결과 화면 기타 칸과 같은 기준
const typeOf = (p) => (p.etc ? "etc" : TYPE_LABEL[p.apply_type] ? p.apply_type : "apply");
function applyBadge(p) {
  const t = typeOf(p);
  return `<span class="badge ${t}">${TYPE_LABEL[t]}</span>`;
}

// 관리자 모드: /admin 페이지 + 키 확인을 통과했을 때만 등록·삭제 버튼 표시
const IS_ADMIN_PAGE = document.body.dataset.admin === "true";
let adminKey = sessionStorage.getItem("adminKey") || "";  // 탭을 닫으면 사라짐

async function api(url, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (adminKey) headers["X-Admin-Key"] = adminKey;  // 관리자 API 인증 헤더
  const res = await fetch(url, { headers, ...options });
  if (!res.ok) {
    const err = new Error(`${res.status} ${url}`);
    err.status = res.status;
    err.detail = (await res.json().catch(() => ({}))).error;  // 서버가 보낸 안내 문구 (있으면)
    throw err;
  }
  return res.json();
}

// 태그 칩: 지역(sido) + category + tags(쉼표 구분)
const HIDDEN_TAGS = new Set(["온통청년"]);   // 출처 표시용 태그: DB에만 두고 화면엔 안 보임 (source_id로 관리)
function tagChips(p) {
  const chips = [];
  if (p.sido) chips.push(`<span class="tag region">${esc(p.sido)}</span>`);
  if (p.category) chips.push(`<span class="tag">${esc(p.category)}</span>`);
  (p.tags || "").split(",").map((t) => t.trim()).filter((t) => t && !HIDDEN_TAGS.has(t))
    .forEach((t) => chips.push(`<span class="tag">${esc(t)}</span>`));
  return chips.join("");
}

// ===== 탭 =====
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-" + btn.dataset.tab));
  });
});

// ===== 화면1: 목록 =====
async function loadPosts() {
  try {
    const q = ($("#search")?.value || "").trim();   // 검색어가 있으면 서버에서 키워드로 거름
    const params = new URLSearchParams(q ? { q } : {});
    // 상세필터에서 고른 값만 붙임 (빈 칸은 조건 없음)
    ["gender", "age", "sido", "sigungu", "category", "status", "income"].forEach((k) => {
      const v = $("#b-" + k).value;
      if (v && v !== "전체") params.set(k, v);
    });
    const data = await api("/api/posts" + (params.toString() ? "?" + params : ""));
    allPosts = Array.isArray(data) ? data : data.posts || [];
    page = 1;                      // 검색·필터가 바뀌면 첫 페이지부터
    renderPosts();
  } catch (e) {
    $("#post-list").innerHTML = `<li class="muted">목록 불러오기 실패: ${esc(e.message)}</li>`;
  }
}
// 페이지 나누기: 받아 온 목록을 화면에서 PAGE_SIZE개씩 잘라 보여줌
let PAGE_SIZE = 20;   // '몇 건씩 보기'(20/50/100)로 바뀜
let page = 1;
$("#page-size").addEventListener("change", (e) => {
  PAGE_SIZE = Number(e.target.value);
  page = 1;
  renderPosts();
});
function renderPosts() {
  const posts = allPosts.filter((p) =>
    currentFilter === "all" || typeOf(p) === currentFilter);
  $("#list-empty").classList.toggle("hidden", posts.length > 0);
  $("#list-empty").textContent = ($("#search").value || "").trim() ? "검색 결과가 없음" : "등록된 정책이 없음";
  const pages = Math.max(1, Math.ceil(posts.length / PAGE_SIZE));
  page = Math.min(page, pages);
  renderPager(pages, posts.length);
  $("#post-list").innerHTML = posts.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((p) => `
    <li class="post-item" data-id="${p.id}">
      <span class="post-title">${applyBadge(p)}${esc(p.title)}</span>
      <span class="tags">${tagChips(p)}</span>
    </li>`).join("");
}
// 페이지 버튼: 이전 · 현재 앞뒤 2쪽 · 다음 (첫·마지막 쪽은 항상 표시)
function renderPager(pages, total) {
  if (pages <= 1) { $("#pager").innerHTML = ""; return; }
  const nums = [...new Set([1, page - 2, page - 1, page, page + 1, page + 2, pages])]
    .filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b);
  const btn = (n, label, disabled) =>
    `<button type="button" class="page-btn${n === page && !label ? " active" : ""}" data-page="${n}"${disabled ? " disabled" : ""}${n === page && !label ? ' aria-current="page"' : ""}>${label || n}</button>`;
  let html = btn(page - 1, "이전", page === 1), prev = 0;
  nums.forEach((n) => { if (n - prev > 1) html += '<span class="page-gap">…</span>'; html += btn(n); prev = n; });
  html += btn(page + 1, "다음", page === pages);
  $("#pager").innerHTML = html + `<span class="page-total">총 ${total.toLocaleString("ko-KR")}건</span>`;
}
$("#pager").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-page]");
  if (!b || b.disabled) return;
  page = Number(b.dataset.page);
  renderPosts();
  window.scrollTo({ top: 0, behavior: "smooth" });   // 맨 위로 (목록은 고정 헤더 바로 아래에서 시작)
});
// 키워드 검색: 입력을 멈추고 0.3초 뒤에 서버에 요청 (글자마다 요청하지 않게)
let searchTimer = null;
$("#search").addEventListener("input", () => {
  $("#search-bottom").value = $("#search").value;   // 아래 검색창도 같은 값
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadPosts, 300);
});
// 목록 아래 검색창: 입력하면 위 검색창에 옮겨 같은 방식으로 검색, 검색 버튼·Enter는 결과 맨 위로 이동
$("#search-bottom").addEventListener("input", () => {
  $("#search").value = $("#search-bottom").value;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadPosts, 300);
});
function bottomSearchGo() {
  clearTimeout(searchTimer);
  loadPosts();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("#search-bottom").addEventListener("keydown", (e) => { if (e.key === "Enter") bottomSearchGo(); });
$("#search-bottom-btn").addEventListener("click", bottomSearchGo);
// 필터 버튼 (전체 / 신청 필요 / 자동 지급)
document.querySelectorAll(".filter").forEach((btn) => {
  btn.addEventListener("click", () => {
    currentFilter = btn.dataset.filter;
    document.querySelectorAll(".filter").forEach((b) => b.classList.toggle("active", b === btn));
    page = 1;
    renderPosts();
  });
});
// 상세필터 버튼: 패널 열고 닫기. 값이 바뀌면 바로 목록 다시 불러옴
$("#btn-detail-filter").addEventListener("click", () => {
  const open = $("#board-filter").classList.toggle("hidden") === false;
  $("#btn-detail-filter").classList.toggle("active", open);
  $("#btn-detail-filter").setAttribute("aria-expanded", open);
});
$("#board-filter").addEventListener("change", (e) => {
  if (e.target.id === "b-sido") fillSigungu("b");
  loadPosts();
});
$("#board-filter").addEventListener("input", (e) => {
  if (e.target.type !== "number") return;   // 숫자칸은 입력 멈춘 뒤 0.3초에 반영
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadPosts, 300);
});
$("#board-filter").addEventListener("reset", () => setTimeout(() => { fillSigungu("b"); loadPosts(); }));
$("#post-list").addEventListener("click", (e) => {
  const li = e.target.closest(".post-item");
  if (li) openDetail(li.dataset.id);
});

// ===== 화면3: 상세 모달 =====
async function openDetail(id) {
  currentPostId = id;
  try {
    const data = await api(`/api/posts/${id}`);
    const p = data.post || data;
    $("#d-applytype").innerHTML = applyBadge(p);
    $("#d-title").textContent = p.title;
    $("#d-tags").innerHTML = tagChips(p);
    const age = p.age_min && p.age_max ? `만 ${p.age_min} ~ ${p.age_max}세`
      : p.age_max ? `만 ${p.age_max}세 이하` : p.age_min ? `만 ${p.age_min}세 이상` : "";
    const rows = [["기관", p.agency], ["지역", [p.sido, p.sigungu].filter(Boolean).join(" ")], ["나이", age], ["신청기간", p.apply_period]];
    $("#d-info").innerHTML = rows.filter(([, v]) => v).map(([k, v]) => `<li><b>${k}</b>${esc(v)}</li>`).join("");
    $("#d-body").textContent = p.body || "";
    const amount = p.apply_type === "loan" && p.support_amount
      ? "대출 한도 " + Number(p.support_amount).toLocaleString("ko-KR") + "원"  // 대출은 받는 돈이 아님
      : won(p.support_amount, p.support_years);
    $("#d-amount").textContent = amount || "현물·기타 지원";  // 금액이 없는 정책은 성격으로 표기
    $("#d-type").textContent = p.support_type || "";
    const link = $("#d-link");
    link.textContent = p.apply_type === "auto" ? "안내 페이지 ↗" : "신청 링크 ↗";  // 자동 지급은 신청 대신 안내
    if (p.apply_url) { link.href = p.apply_url; link.classList.remove("disabled"); }
    else { link.removeAttribute("href"); link.classList.add("disabled"); }
    renderComments(data.comments || p.comments || []);
    $("#d-ask").value = "";
    $("#d-ask-answer").classList.add("hidden");
    $("#detail-modal").classList.remove("hidden");
  } catch (e) {
    alert("상세 불러오기 실패: " + e.message);
  }
}
function renderComments(comments) {
  $("#d-comments").innerHTML = comments.length
    ? comments.map((c) => `<li><b>${esc(c.author)}</b> ${esc(c.content)}<span class="c-meta">${esc(c.created_at)}</span></li>`).join("")
    : `<li class="muted">첫 댓글을 남겨보세요</li>`;
}
$("#comment-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api(`/api/posts/${currentPostId}/comments`, {
      method: "POST",
      body: JSON.stringify({ author: $("#c-author").value, content: $("#c-content").value }),
    });
    $("#c-content").value = "";
    openDetail(currentPostId);
  } catch (err) {
    alert("댓글 등록 실패: " + err.message);
  }
});

// 상세 팝업 질문: 이 글 하나만 읽고 답함 (검색 없음)
$("#d-ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#d-ask").value.trim();
  if (!q) return;
  const out = $("#d-ask-answer"), btn = e.target.querySelector("button"), id = currentPostId;
  out.textContent = "답변 만드는 중…";
  out.classList.remove("hidden");
  btn.disabled = true;
  try {
    const data = await api(`/api/posts/${id}/ask`, { method: "POST", body: JSON.stringify({ message: q, profile: lastProfile }) });
    if (id === currentPostId) out.textContent = data.answer;   // 그새 다른 글을 열었으면 버림
  } catch (err) {
    out.textContent = "답변 실패: " + err.message;
  } finally {
    btn.disabled = false;
  }
});
$("#d-ask").addEventListener("keydown", (e) => {   // Enter 전송, Shift+Enter 줄바꿈
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#d-ask-form").requestSubmit(); }
});

// ===== 정책 등록 =====
// ===== 관리자 =====
function setAdminUI(on) {
  if (!IS_ADMIN_PAGE) return;
  $("#btn-new").classList.toggle("hidden", !on);
  $("#d-delete").classList.toggle("hidden", !on);
  $("#admin-box").classList.toggle("hidden", on);
}
async function checkAdmin(key) {
  adminKey = key;
  try {
    await api("/api/admin/check");
    sessionStorage.setItem("adminKey", key);
    setAdminUI(true);
    return true;
  } catch {
    adminKey = "";
    sessionStorage.removeItem("adminKey");
    setAdminUI(false);
    return false;
  }
}
if (IS_ADMIN_PAGE) {
  $("#admin-login").addEventListener("click", async () => {
    if (!(await checkAdmin($("#admin-key").value))) alert("관리자 키가 틀림");
  });
  if (adminKey) checkAdmin(adminKey);  // 새로고침해도 같은 탭이면 유지
  $("#btn-new").addEventListener("click", () => $("#new-modal").classList.remove("hidden"));
  $("#d-delete").addEventListener("click", async () => {
    if (!confirm("이 정책과 댓글을 삭제할까요?")) return;
    try {
      await api(`/api/posts/${currentPostId}`, { method: "DELETE" });
      $("#detail-modal").classList.add("hidden");
      loadPosts();
    } catch (err) {
      alert("삭제 실패: " + err.message);
    }
  });
}
$("#new-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {};
  new FormData(e.target).forEach((v, k) => {
    if (v === "") return;
    body[k] = ["age_min", "age_max", "support_amount"].includes(k) ? Number(v) : v;
  });
  try {
    await api("/api/posts", { method: "POST", body: JSON.stringify(body) });
    e.target.reset();
    $("#new-modal").classList.add("hidden");
    loadPosts();
  } catch (err) {
    alert("등록 실패: " + err.message);
  }
});

// 정책 등록 화면 'AI로 점검': 비슷한 기존 글·중복 판단·추천 제목·태그
$("#new-check").addEventListener("click", async () => {
  const f = new FormData($("#new-form"));
  const out = $("#new-check-result");
  out.classList.remove("hidden", "md");
  if (!f.get("title").trim()) { out.textContent = "정책명을 먼저 입력해 주세요"; return; }
  out.textContent = "점검 중...";
  try {
    const data = await api("/api/agent/run", { method: "POST", body: JSON.stringify({
      message: "", draft: { title: f.get("title"), sido: f.get("sido"), body: f.get("body") } }) });
    out.innerHTML = renderMarkdown(data.answer || "답을 받지 못함");
    out.classList.add("md");
    renderToolsUsed(out, data.tools_used);
  } catch (err) {
    out.textContent = err.detail || `점검 실패 (${err.message})`;
  }
});

// 모달 닫기 (X 버튼, 바깥 클릭)
document.querySelectorAll(".modal").forEach((m) => {
  m.addEventListener("click", (e) => {
    if (e.target === m || e.target.hasAttribute("data-close")) m.classList.add("hidden");
  });
});

// ===== 화면2-1: 나 얼마 받아? 계산 (자동 지급 / 신청 시) =====
// 대출이거나 금액이 없으면 합계에서 뺌 (서버 is_cash와 같은 기준)
const isCash = (p) => !!p.support_amount && !(p.support_type || "").includes("대출");

function renderEstimateBox(kind, box) {
  $(`#est-${kind}-total`).textContent = box.total
    ? "연 최대 " + box.total.toLocaleString("ko-KR") + "원"
      + (box.ended_total ? ` (신청마감: ${box.ended_total.toLocaleString("ko-KR")}원)` : "")  // 합계 중 이미 마감된 금액
    : "0원";
  estPosts[kind] = box.posts;
  renderEstList(kind);
}
// 칸별 목록 한 줄 (금액 표시 방식만 칸마다 다름)
const EST_ITEM = {
  cash: (p) => p.amount_check ? '<span class="badge check">금액 직접 확인</span>'
    : isCash(p) ? won(p.support_amount, p.support_years) : esc(p.support_type || "현물·기타"),
  loan: (p) => p.support_amount ? "한도 " + Number(p.support_amount).toLocaleString("ko-KR") + "원" : "",
  etc: (p) => esc(p.support_type || ""),
};
const estPosts = { auto: [], apply: [], loan: [], etc: [] };   // 계산 결과 원본 (칸 안 검색은 이걸 거름)

// 칸 안 검색: 숫자(예: 500000, 50만, 1,000원)면 지원금액이 그 이상인 정책을 금액 적은 순으로,
// 글자면 제목에 들어간 정책을 먼저, 내용(본문·태그)에만 있는 정책을 그다음에 보여 줌
function parseAmount(q) {
  const m = q.replace(/[,\s원]/g, "").match(/^(\d+(?:\.\d+)?)(억|천만|백만|만|천)?$/);
  if (!m) return null;
  const unit = { 억: 1e8, 천만: 1e7, 백만: 1e6, 만: 1e4, 천: 1e3 }[m[2]] || 1;
  return Math.round(Number(m[1]) * unit);
}
function searchEstPosts(posts, q) {
  q = q.trim();
  if (!q) return posts;
  const amount = parseAmount(q);
  if (amount !== null) {
    return posts.filter((p) => Number(p.support_amount) >= amount)
      .sort((a, b) => Number(a.support_amount) - Number(b.support_amount));
  }
  const words = q.toLowerCase().split(/\s+/);
  const scored = [];
  posts.forEach((p) => {
    const title = (p.title || "").toLowerCase();
    const content = [p.body, p.tags, p.support_type, p.agency].join(" ").toLowerCase();
    if (!words.every((w) => title.includes(w) || content.includes(w))) return;   // 모든 낱말이 어딘가엔 있어야 함
    scored.push({ p, score: words.filter((w) => title.includes(w)).length });     // 제목에 든 낱말이 많을수록 위
  });
  return scored.sort((a, b) => b.score - a.score).map((x) => x.p);   // 점수 같으면 원래 순서 유지
}
function renderEstList(kind) {
  const q = document.querySelector(`.est-search[data-kind="${kind}"]`).value;
  const posts = searchEstPosts(estPosts[kind], q);
  const fmt = kind === "loan" ? EST_ITEM.loan : kind === "etc" ? EST_ITEM.etc : EST_ITEM.cash;
  $(`#est-${kind}-count`).textContent = q.trim() ? `검색 결과 ${posts.length}건 / 전체 ${estPosts[kind].length}건` : "";
  $(`#est-${kind}-list`).innerHTML = posts.length
    ? posts.map((p) => `
      <li data-id="${p.id}">
        <span>${esc(p.title)}${checkBadges(p)}</span>
        <span class="amt">${fmt(p)}</span>
      </li>`).join("")
    : `<li class="muted">${q.trim() ? "검색 결과 없음" : "해당 정책 없음"}</li>`;
}
document.querySelectorAll(".est-search").forEach((inp) =>
  inp.addEventListener("input", () => renderEstList(inp.dataset.kind)));
// 결과 목록 배지: 상태 판정 불가 → 공고 확인 필요 / 소득 판정 불가(모름·상한 미상) → 소득 조건 확인 필요
function checkBadges(p) {
  let html = "";
  if (p.apply_end && p.apply_end < new Date().toISOString().slice(0, 10))
    return `<span class="badge ended">${esc(p.apply_end)} 마감</span>`;
  if (p.status_check === "unknown" && p.special_check !== "need") html += '<span class="badge check">공고 확인 필요 · 합계 제외</span>';
  if (p.special_check === "need") html += `<span class="badge check">${esc(p.special_need.replaceAll(",", "·"))} 대상 · 합계 제외</span>`;
  if (p.income_check === "unknown") html += '<span class="badge check">소득 조건 확인 필요</span>';
  return html;
}

// 시도별 시군구 (행정구역 코드 순서). 세종은 시군구 없음 → '전체'만
// 인천은 2026.7.1 개편 반영(제물포구·영종구·서해구·검단구), 군위군은 2023.7 대구로 편입
const SIGUNGU = {
  서울: "종로구 중구 용산구 성동구 광진구 동대문구 중랑구 성북구 강북구 도봉구 노원구 은평구 서대문구 마포구 양천구 강서구 구로구 금천구 영등포구 동작구 관악구 서초구 강남구 송파구 강동구",
  부산: "중구 서구 동구 영도구 부산진구 동래구 남구 북구 해운대구 사하구 금정구 강서구 연제구 수영구 사상구 기장군",
  대구: "중구 동구 서구 남구 북구 수성구 달서구 달성군 군위군",
  인천: "제물포구 영종구 미추홀구 연수구 남동구 부평구 계양구 서해구 검단구 강화군 옹진군",
  광주: "동구 서구 남구 북구 광산구",
  대전: "동구 중구 서구 유성구 대덕구",
  울산: "중구 남구 동구 북구 울주군",
  경기: "수원시 성남시 의정부시 안양시 부천시 광명시 평택시 동두천시 안산시 고양시 과천시 구리시 남양주시 오산시 시흥시 군포시 의왕시 하남시 용인시 파주시 이천시 안성시 김포시 화성시 광주시 양주시 포천시 여주시 연천군 가평군 양평군",
  강원: "춘천시 원주시 강릉시 동해시 태백시 속초시 삼척시 홍천군 횡성군 영월군 평창군 정선군 철원군 화천군 양구군 인제군 고성군 양양군",
  충북: "청주시 충주시 제천시 보은군 옥천군 영동군 증평군 진천군 괴산군 음성군 단양군",
  충남: "천안시 공주시 보령시 아산시 서산시 논산시 계룡시 당진시 금산군 부여군 서천군 청양군 홍성군 예산군 태안군",
  전북: "전주시 군산시 익산시 정읍시 남원시 김제시 완주군 진안군 무주군 장수군 임실군 순창군 고창군 부안군",
  전남: "목포시 여수시 순천시 나주시 광양시 담양군 곡성군 구례군 고흥군 보성군 화순군 장흥군 강진군 해남군 영암군 무안군 함평군 영광군 장성군 완도군 진도군 신안군",
  경북: "포항시 경주시 김천시 안동시 구미시 영주시 영천시 상주시 문경시 경산시 의성군 청송군 영양군 영덕군 청도군 고령군 성주군 칠곡군 예천군 봉화군 울진군 울릉군",
  경남: "창원시 진주시 통영시 사천시 김해시 밀양시 거제시 양산시 의령군 함안군 창녕군 고성군 남해군 하동군 산청군 함양군 거창군 합천군",
  제주: "제주시 서귀포시",
};
// 시도가 바뀌면 시군구 목록을 '전체' + 해당 시군구로 다시 채움
// prefix: "e"('나 얼마 받아?' 탭) | "b"(게시판 상세필터)
function fillSigungu(prefix = "e") {
  const list = (SIGUNGU[$(`#${prefix}-sido`).value] || "").split(" ").filter(Boolean);
  $(`#${prefix}-sigungu`).innerHTML = ["전체", ...list].map((n) => `<option value="${n}">${n}</option>`).join("");
  $(`#${prefix}-sigungu`).disabled = !list.length;
}
$("#e-sido").addEventListener("change", () => fillSigungu("e"));

// 필수 입력 6개 (하나라도 비면 계산 안 함)
let lastProfile = null;
let lastScope = null;    // 마지막 계산 결과 정책 id 목록  // 마지막으로 계산한 조건 {gender, age, sido, category, status, income}
const ESTIMATE_FIELDS = [["#e-gender", "성별"], ["#e-age", "나이(만)"], ["#e-sido", "시도"], ["#e-category", "분야"],
                         ["#e-status", "현재 상태"], ["#e-income-mode", "중위소득"]];

// 중위소득 '직접 입력'을 고르면 % 입력칸 표시
$("#e-income-mode").addEventListener("change", () => {
  $("#e-income-wrap").classList.toggle("hidden", $("#e-income-mode").value !== "input");
});
// 필수 항목 + (직접 입력이면) 중위소득 % 칸까지 검사
function activeFields() {
  return $("#e-income-mode").value === "input"
    ? [...ESTIMATE_FIELDS, ["#e-income", "중위소득 %"]] : ESTIMATE_FIELDS;
}

$("#estimate-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  // 빈 항목은 빨간 테두리 + 안내 문구
  const fields = activeFields();
  const missing = fields.filter(([sel]) => !$(sel).value);
  [...ESTIMATE_FIELDS, ["#e-income"]].forEach(([sel]) =>
    $(sel).classList.toggle("invalid", fields.some(([s]) => s === sel) && !$(sel).value));
  const errBox = $("#estimate-error");
  if (missing.length) {
    errBox.textContent = "입력 필요: " + missing.map(([, name]) => name).join(", ");
    errBox.classList.remove("hidden");
    $("#estimate-result").classList.add("hidden");
    $("#ask-area").classList.add("hidden");
    return;
  }
  errBox.classList.add("hidden");
  const q = new URLSearchParams({
    gender: $("#e-gender").value, age: $("#e-age").value, sido: $("#e-sido").value, sigungu: $("#e-sigungu").value,
    category: $("#e-category").value, status: $("#e-status").value,
    income: $("#e-income-mode").value === "unknown" ? "unknown" : $("#e-income").value,
    extra: $("#e-extra").value.trim(),
  });
  try {
    const data = await api(`/api/estimate?${q}`);
    document.querySelectorAll(".est-search").forEach((inp) => { inp.value = ""; });   // 새 결과는 검색 없이 전체부터
    renderExtra(data.extra);
    renderEstimateBox("auto", data.auto);
    renderEstimateBox("apply", data.apply);
    // 대출: 합산하지 않고 최대 한도만
    $("#est-loan-total").textContent = data.loan.max_limit
      ? "최대 대출 한도 " + data.loan.max_limit.toLocaleString("ko-KR") + "원" : "해당 없음";
    estPosts.loan = data.loan.posts;
    renderEstList("loan");
    // 기타: 금액 없는 정책 (현물·교육·서비스 등)
    $("#est-etc-total").textContent = data.etc.posts.length + "건";
    estPosts.etc = data.etc.posts;
    renderEstList("etc");
    $("#estimate-result").classList.remove("hidden");
    lastProfile = Object.fromEntries(q);            // 질문 보낼 때 맥락으로 같이 보냄
    lastScope = [...new Set(Object.values(estPosts).flat().map((p) => p.id))];   // 채팅은 이 결과 목록 안에서 먼저 답함
    $("#ask-area").classList.remove("hidden");       // 계산 후에만 질문 입력 가능
  } catch (err) {
    alert("계산 실패: " + err.message);
  }
});
// 추가 조건을 AI가 어떻게 읽었는지 보여 줌 (예: 신혼부부·임신·출산 / 외국인)
function renderExtra(extra) {
  const box = $("#est-extra");
  const parts = extra ? [...extra.special, ...(extra.foreigner ? ["외국인"] : [])] : [];
  box.textContent = !extra ? "" : extra.error ? "추가 조건을 읽지 못해 반영하지 않았음"
    : parts.length ? "추가 조건 반영: " + parts.join(", ") : "추가 조건에서 해당하는 항목을 찾지 못함";
  box.classList.toggle("hidden", !extra);
}
// 초기화: 입력을 '선택하세요'/빈값으로 되돌리고 결과·질문창 숨김
$("#estimate-reset").addEventListener("click", () => {
  $("#estimate-form").reset();  // select는 disabled selected인 '선택하세요'로 돌아감
  fillSigungu();                // 시도가 비었으니 시군구도 '전체'만 남김
  $("#e-income-wrap").classList.add("hidden");
  document.querySelectorAll("#estimate-form .invalid").forEach((el) => el.classList.remove("invalid"));
  ["#estimate-error", "#estimate-result", "#ask-area"].forEach((sel) => $(sel).classList.add("hidden"));
  document.querySelectorAll(".est-search").forEach((inp) => { inp.value = ""; });
  $("#ask-input").value = "";
  $("#ask-answer").textContent = "답변 출력";
  $("#ask-answer").classList.add("muted");
  $("#ask-answer").classList.remove("md");
  lastProfile = null;
  lastScope = null;
});
// 박스 안 정책 클릭 → 상세 모달
["#est-auto-list", "#est-apply-list", "#est-loan-list", "#est-etc-list"].forEach((sel) =>
  $(sel).addEventListener("click", (e) => {
    const li = e.target.closest("li[data-id]");
    if (li) openDetail(li.dataset.id);
  }));

// ===== 마크다운 → HTML (외부 라이브러리 없이, 먼저 esc()로 이스케이프해서 XSS 막음) =====
function mdInline(s) {
  // 백틱 코드 안은 서식 변환 안 함 (홀수 조각이 코드)
  return s.split("`").map((part, i) => {
    if (i % 2) return `<code>${part}</code>`;
    return part
      .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')  // http/https 링크만
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>")
      .replace(/\[(\d+)\](?!\()/g, '<span class="cite">$1</span>');  // [1] 출처 번호 → 배지
  }).join("");
}

function renderMarkdown(text) {
  const lines = esc(text).replace(/\r\n?/g, "\n").split("\n");
  const html = [];
  let para = [];
  const flush = () => { if (para.length) { html.push(`<p>${para.map(mdInline).join("<br>")}</p>`); para = []; } };
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => mdInline(c.trim()));
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    let m;
    if (!line.trim()) { flush(); continue; }
    if ((m = line.match(/^(#{1,3})\s+(.*)$/))) { flush(); const n = m[1].length + 2; html.push(`<h${n}>${mdInline(m[2])}</h${n}>`); continue; }  // # → h3 (답변 박스 안이라 작게)
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { flush(); html.push("<hr>"); continue; }
    if (/^&gt;\s?/.test(line)) {  // 인용 (> 는 이미 &gt; 로 이스케이프됨)
      flush(); const q = [];
      while (i < lines.length && /^&gt;\s?/.test(lines[i])) q.push(mdInline(lines[i++].replace(/^&gt;\s?/, "")));
      i--; html.push(`<blockquote>${q.join("<br>")}</blockquote>`); continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1] || "") && (lines[i + 1] || "").includes("-")) {  // 표: 헤더 + 구분줄
      flush(); const head = cells(line); i += 2; const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++]));
      i--;
      html.push(`<table><thead><tr>${head.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>` +
        rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("") + "</tbody></table>");
      continue;
    }
    const listRe = /^\s*([-*]|\d+\.)\s+(.*)$/;
    if ((m = line.match(listRe))) {  // 글머리·번호 목록 (연속된 줄을 한 목록으로)
      flush(); const tag = /\d/.test(m[1]) ? "ol" : "ul"; const items = [];
      while (i < lines.length && (m = lines[i].match(listRe)) && (/\d/.test(m[1]) ? "ol" : "ul") === tag) { items.push(`<li>${mdInline(m[2])}</li>`); i++; }
      i--; html.push(`<${tag}>${items.join("")}</${tag}>`); continue;
    }
    para.push(line);
  }
  flush();
  return html.join("");
}

// ===== 답변 아래 출처 목록 + [n] 배지 말풍선 =====
let answerSources = [];  // 마지막 답변의 sources [{no, label, snippet}]
function renderSources(box, sources, answer) {
  // 답변에 실제로 인용된 번호([1], [1, 3])의 출처만 보여줌 (번호는 원래대로). 인용이 없으면 목록 숨김
  const cited = new Set([...(answer || "").matchAll(/\[([\d,\s]+)\]/g)].flatMap((m) => m[1].split(",").map((x) => x.trim())));
  sources = sources.filter((s) => cited.has(String(s.no)));
  answerSources = sources;
  if (!sources.length) return;
  const wrap = document.createElement("div");
  wrap.className = "sources";
  const h = document.createElement("div");
  h.className = "sources-title";
  h.textContent = "출처 (답변 속 번호를 누르면 해당 자료로 이동함)";
  wrap.append(h);
  const ol = document.createElement("ol");
  for (const s of sources) {  // 내용은 모두 textContent로 넣어 이스케이프됨
    const li = document.createElement("li");
    li.id = `src-${s.no}`;
    const no = document.createElement("span");
    no.className = "cite";
    no.textContent = s.no;
    const label = document.createElement("span");
    label.className = "src-label";
    label.textContent = s.label;
    const snip = document.createElement("div");
    snip.className = "src-snippet";
    snip.textContent = s.snippet || "";
    li.append(no, label, snip);
    if (s.post_id) {  // 게시판 글 출처: 누르면 그 글 상세
      li.classList.add("src-link");
      li.addEventListener("click", () => openDetail(s.post_id));
    }
    ol.append(li);
  }
  wrap.append(ol);
  box.append(wrap);
}

const citeTip = document.createElement("div");  // 말풍선 하나를 재사용함
citeTip.className = "cite-tip hidden";
document.body.append(citeTip);
function showCiteTip(el) {
  const s = answerSources.find((x) => String(x.no) === el.textContent);
  if (!s) return;
  citeTip.replaceChildren();
  const b = document.createElement("strong");
  b.textContent = `[${s.no}] ${s.label}`;
  const p = document.createElement("div");
  p.textContent = s.snippet || "";
  citeTip.append(b, p);
  citeTip.classList.remove("hidden");
  const r = el.getBoundingClientRect();
  const left = Math.max(8, Math.min(r.left + window.scrollX - 20, window.scrollX + document.documentElement.clientWidth - 348));
  citeTip.style.left = `${left}px`;
  citeTip.style.top = `${r.bottom + window.scrollY + 6}px`;
}
const ansBox = $("#ask-answer");
ansBox.addEventListener("mouseover", (e) => { const c = e.target.closest(".cite"); if (c && !c.closest(".sources")) showCiteTip(c); });
ansBox.addEventListener("mouseout", (e) => { if (e.target.closest(".cite")) citeTip.classList.add("hidden"); });
ansBox.addEventListener("click", (e) => {  // 클릭: 게시판 글 출처면 그 글 상세, PDF 출처면 말풍선 + 아래 출처로 이동·강조
  const c = e.target.closest(".cite");
  if (!c || c.closest(".sources")) return;
  const src = answerSources.find((x) => String(x.no) === c.textContent);
  if (src && src.post_id) { citeTip.classList.add("hidden"); return openDetail(src.post_id); }
  showCiteTip(c);
  const li = document.getElementById(`src-${c.textContent}`);
  if (!li) return;
  li.scrollIntoView({ behavior: "smooth", block: "center" });
  li.classList.remove("flash");
  void li.offsetWidth;  // 애니메이션 다시 시작
  li.classList.add("flash");
});
document.addEventListener("click", (e) => { if (!e.target.closest(".cite")) citeTip.classList.add("hidden"); });

// Agent가 쓴 도구 이름을 답 아래에 한 줄로 보여줌
const TOOL_NAMES = {
  rag_search: "정책 자료 검색", search_posts: "게시글 검색", get_post: "글 조회", detect_duplicate: "중복 글 찾기",
  summarize_thread: "글·댓글 요약", check_eligibility: "자격 판정", estimate_benefit: "금액 계산",
  recommend_policies: "정책 추천", get_policy_sources: "출처·링크",
  get_apply_guide: "신청 안내", find_similar_policies: "비슷한 정책 찾기",
};
function renderToolsUsed(box, tools) {
  const div = document.createElement("div");
  div.className = "tools-used muted";
  div.textContent = "사용한 도구: " + ((tools || []).map((t) => TOOL_NAMES[t] || t).join(", ") || "없음");
  box.append(div);
}

// ===== 화면2: 프롬프트 → Agent (/api/agent/run) =====
$("#ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = $("#ask-input").value.trim();
  if (!q) return;
  const out = $("#ask-answer");
  out.classList.remove("muted", "md");
  out.textContent = "생각 중...";
  try {
    const data = await api("/api/agent/run", { method: "POST", body: JSON.stringify({ message: q, profile: lastProfile, scope_ids: lastScope }) });
    if (data.answer) {
      out.innerHTML = renderMarkdown(data.answer);  // renderMarkdown이 먼저 이스케이프하므로 안전함
      out.classList.add("md");
      renderSources(out, data.sources || [], data.answer);
      renderToolsUsed(out, data.tools_used);
    } else {
      out.textContent = data.result || JSON.stringify(data, null, 2);
    }
  } catch (err) {
    out.textContent = err.status === 400 && err.detail
      ? err.detail  // 입력 문제(빈 질문·300자 초과)는 서버 문구 그대로
      : `답변을 받지 못함 (${err.detail || err.message})`;
  }
});
const askCount = $("#ask-count");  // 남은 글자 수 '0 / 300'
$("#ask-input").addEventListener("input", (e) => { askCount.textContent = `${e.target.value.length} / ${e.target.maxLength}`; });

// ===== 첫 화면: 조건 6개 + 추가 조건(선택)을 한 칸씩 입력 → 다 입력하면 '나 얼마 받아?' 탭으로 넘어가 바로 계산 =====
// 선택지는 '나 얼마 받아?' 탭의 같은 항목에서 복사 (목록을 두 군데서 관리하지 않게)
document.querySelectorAll("#intro select[data-copy]").forEach((s) => { s.innerHTML = $(s.dataset.copy).innerHTML; });
const introStep = (n) => document.querySelector(`#intro .intro-step[data-step="${n}"]`);
const validAge = () => { const v = $("#i-age").value; return v !== "" && Number(v) >= 0 && Number(v) <= 120; };
// 칸별 입력 완료 조건 (지역은 시도만 고르면 됨, 시군구는 기본 '전체')
const STEP_OK = {
  1: () => !!$("#i-gender").value,
  2: validAge,
  3: () => !!$("#i-sido").value,
  4: () => !!$("#i-category").value,
  5: () => !!$("#i-status").value,
  6: () => $("#i-income-mode").value === "unknown" || ($("#i-income-mode").value === "input" && $("#i-income").value !== ""),
  7: () => true,   // 추가 조건은 선택
};
// 현재 칸이 채워졌으면 다음 칸을 아래에 하나 띄움. 마지막 칸이면 결과 화면으로
function introNext(n) {
  const ok = STEP_OK[n]();
  introStep(n).classList.toggle("done", ok);
  introStep(n).querySelectorAll("input:not(.hidden), select").forEach((el) =>
    el.classList.toggle("invalid", !ok && !el.value && !el.disabled));
  if (!ok) return;
  if (n === 7) return finishIntro();
  const next = introStep(n + 1);
  if (next.classList.contains("hidden")) {
    next.classList.remove("hidden");
    next.querySelector("select, input").focus();
    next.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}
$("#i-gender").addEventListener("change", () => introNext(1));
$("#i-age").addEventListener("keydown", (e) => { if (e.key === "Enter") introNext(2); });
introStep(2).querySelector(".step-next").addEventListener("click", () => introNext(2));
$("#i-sido").addEventListener("change", () => { fillSigungu("i"); introNext(3); });
$("#i-category").addEventListener("change", () => introNext(4));
$("#i-status").addEventListener("change", () => introNext(5));
$("#i-income-mode").addEventListener("change", () => {
  const input = $("#i-income-mode").value === "input";   // 직접 입력이면 % 칸 + 결과 보기 버튼
  $("#i-income").classList.toggle("hidden", !input);
  $("#i-income-ok").classList.toggle("hidden", !input);
  if (input) $("#i-income").focus(); else introNext(6);
});
$("#i-income").addEventListener("keydown", (e) => { if (e.key === "Enter") introNext(6); });
$("#i-income-ok").addEventListener("click", () => introNext(6));
$("#i-extra").addEventListener("keydown", (e) => { if (e.key === "Enter") introNext(7); });
$("#i-extra-ok").addEventListener("click", () => introNext(7));

// 첫 화면을 닫고 탭 화면으로 (tab: "ask" | "board")
function showMain(tab) {
  document.body.classList.remove("intro-mode");
  document.querySelector(`.tab[data-tab="${tab}"]`).click();
  window.scrollTo({ top: 0 });
}
// 첫 화면 입력값을 '나 얼마 받아?' 탭 조건의 기본값으로 넣고 바로 계산 (바꾸려면 탭에서 초기화 후 다시 입력)
function finishIntro() {
  ["gender", "age", "sido", "category", "status", "income-mode", "income", "extra"].forEach((k) => { $("#e-" + k).value = $("#i-" + k).value; });
  fillSigungu("e");
  $("#e-sigungu").value = $("#i-sigungu").value;
  $("#e-income-wrap").classList.toggle("hidden", $("#e-income-mode").value !== "input");
  showMain("ask");
  $("#estimate-form").requestSubmit();
}
if (IS_ADMIN_PAGE) showMain("board");   // 관리자 화면은 첫 화면 없이 게시판부터

loadPosts();
