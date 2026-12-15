// 모든 화면에서 같이 쓰는 코드: API 호출, "나는 OO" 선택, 알림

const ME_KEY = "potato.me";

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "요청에 실패했어요.");
  return data;
}

function toast(message, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 2500);
}

function getMe() {
  return localStorage.getItem(ME_KEY) || "";
}

// 에너지 1~5에 맞는 감자 표정과 이름 (감자밭 메인에서도 같이 써요)
const ENERGY_LEVELS = {
  1: { face: "x _ x", label: "방전" },
  2: { face: "- _ -", label: "지침" },
  3: { face: "• _ •", label: "보통" },
  4: { face: "• ᴗ •", label: "좋음" },
  5: { face: "^ ᴗ ^", label: "최고" },
};

// 브라우저 기준 오늘 날짜를 YYYY-MM-DD로
function todayString() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// "14:30" → "오후 2:30"
function formatTimeKo(value) {
  const [h, m] = value.split(":").map(Number);
  return `${h < 12 ? "오전" : "오후"} ${h % 12 === 0 ? 12 : h % 12}:${String(m).padStart(2, "0")}`;
}

function formatKoreanDate(dateStr) {
  const [y, m, d] = dateStr.split("-").map(Number);
  const day = "일월화수목금토"[new Date(y, m - 1, d).getDay()];
  return `${m}월 ${d}일 (${day})`;
}

// ISO 시간 → "12월 12일 14:05"
function formatDateTime(iso) {
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}월 ${d.getDate()}일 ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// 팀원 목록 → { id: 팀원 } (삭제된 팀원은 "알 수 없음"으로)
function memberLookup(members) {
  const map = Object.fromEntries(members.map((m) => [m.id, m]));
  return (id) => map[id] || { id, name: "알 수 없음", color: "#cccccc" };
}

function authorChip(member) {
  return el("span", { class: "author" },
    el("span", { class: "dot", style: { background: member.color } }), member.name);
}

// 스프린트 id → 번호 ("S2" 배지를 붙일 때 써요)
async function loadSprintNumbers() {
  const sprints = await api("/api/sprints");
  return Object.fromEntries(sprints.map((s) => [s.id, s.number]));
}

function sprintBadge(sprintNumbers, sprintId) {
  const number = sprintId && sprintNumbers[sprintId];
  return number ? el("span", { class: "sprint-badge" }, `S${number}`) : null;
}

// 회고 글 태그 → "#태그" 칩들 (태그가 없으면 null)
function tagList(tags) {
  if (!tags || !tags.length) return null;
  return el("span", { class: "tag-list" }, ...tags.map((t) => el("span", { class: "tag" }, `#${t}`)));
}

// 에이전트가 사용한 도구 → 배지 (✓ 성공 / ✗ 실패, 여러 번 부르면 ×횟수)
function toolBadge(tool) {
  const label = tool.calls > 1 ? `${tool.name} ×${tool.calls}` : tool.name;
  return el("span", { class: `tool-badge${tool.failed ? " failed" : ""}`, title: tool.failed ? `${tool.failed}번 실패` : "성공" },
    `${tool.failed ? "✗" : "✓"} ${label}`);
}

function toolList(res) {
  return el("div", { class: "tool-list" },
    el("span", { class: "source-title" }, "사용한 도구"),
    ...(res.tools_used.length ? res.tools_used.map(toolBadge) : [el("span", { class: "muted" }, "없음")]),
    res.hit_limit ? el("span", { class: "muted" }, "(반복 한도에 닿아서 멈췄어요)") : null);
}

function failureList(res) {
  if (!res.failures.length) return null;
  return el("ul", { class: "failure-list error-text" },
    ...res.failures.map((f) => el("li", {}, `확인하지 못함 · ${f.tool}: [${f.code}] ${f.message}`)));
}

function achievementRate(todos) {
  if (!todos.length) return null;
  return Math.round((todos.filter((t) => t.done).length / todos.length) * 100);
}

function formatDDay(dDay) {
  if (dDay === null || dDay === undefined) return "";
  if (dDay > 0) return `D-${dDay}`;
  if (dDay === 0) return "D-DAY";
  return `D+${-dDay}`;
}

// 태그 이름, 속성, 자식으로 요소를 만들어요. 글자는 textContent로 넣어서 안전해요.
function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "style") Object.assign(node.style, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(child));
  }
  return node;
}

// node의 자식을 바꿔요. null/undefined는 건너뛰어요.
// (replaceChildren에 null을 그대로 넘기면 "null"이라는 글자가 들어가요)
function setChildren(node, ...children) {
  node.replaceChildren(...children.filter((c) => c !== null && c !== undefined));
}

async function loadMeSelect() {
  const select = document.getElementById("me-select");
  const members = await api("/api/members");
  select.replaceChildren(el("option", { value: "" }, "누구?"));
  for (const m of members) select.append(el("option", { value: m.id }, m.name));

  // 저장된 팀원이 지워졌으면 선택을 풀어요
  if (!members.some((m) => m.id === getMe())) localStorage.removeItem(ME_KEY);
  select.value = getMe();
  select.classList.toggle("empty", !getMe());
  return members;
}

document.getElementById("me-select").addEventListener("change", (e) => {
  localStorage.setItem(ME_KEY, e.target.value);
  e.target.classList.toggle("empty", !e.target.value);
  document.dispatchEvent(new CustomEvent("me-changed", { detail: e.target.value }));
});

const membersReady = loadMeSelect().catch((err) => {
  toast(err.message, true);
  return [];
});
