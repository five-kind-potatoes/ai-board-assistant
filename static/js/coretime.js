// 코어타임: 오늘의 주제 입력과 지난 주제 목록

const ctForm = document.getElementById("ct-form");
const ctList = document.getElementById("ct-list");
const ctUpdated = document.getElementById("ct-updated");
const today = todayString();
let memberNames = {};

function formatTime(iso) {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// 오전 10:00 ~ 오후 11:00, 30분 단위 시간 선택지
const CORE_TIMES = [];
for (let h = 10; h <= 23; h++) {
  for (const m of ["00", "30"]) CORE_TIMES.push(`${String(h).padStart(2, "0")}:${m}`);
}
CORE_TIMES.pop(); // 23:30 빼기

// "14:30" → "오후 2:30"
function formatTimeKo(value) {
  const [h, m] = value.split(":").map(Number);
  const ampm = h < 12 ? "오전" : "오후";
  const hour12 = h % 12 === 0 ? 12 : h % 12;
  return `${ampm} ${hour12}:${String(m).padStart(2, "0")}`;
}

function fillTimeOptions(select) {
  select.replaceChildren(el("option", { value: "" }, "시간 선택"));
  for (const value of CORE_TIMES) select.append(el("option", { value }, formatTimeKo(value)));
}

function nameOf(memberId) {
  return memberNames[memberId] || "알 수 없음";
}

function showUpdated(item) {
  ctUpdated.textContent = item.saved
    ? `마지막 수정: ${nameOf(item.updated_by)} · ${formatTime(item.updated_at)}`
    : "아직 오늘 주제가 없어요";
}

async function loadToday() {
  const item = await api(`/api/core-times/${today}`);
  ctForm.elements.time.value = CORE_TIMES.includes(item.time) ? item.time : "";
  ctForm.elements.topic.value = item.topic;
  ctForm.elements.note.value = item.note;
  showUpdated(item);
}

async function loadList() {
  const items = await api("/api/core-times?limit=30");
  if (!items.length) {
    ctList.replaceChildren(el("li", { class: "muted" }, "아직 기록된 코어타임이 없어요."));
    return;
  }
  ctList.replaceChildren(...items.map((item) =>
    el("li", { class: `ct-item${item.date === today ? " is-today" : ""}` },
      el("div", { class: "ct-date" },
        formatKoreanDate(item.date),
        item.date === today ? el("span", { class: "badge" }, "오늘") : null),
      el("div", { class: "ct-body" },
        item.time ? el("span", { class: "ct-time" }, `🕑 ${formatTimeKo(item.time)}`) : null,
        el("strong", {}, item.topic),
        item.note ? el("p", { class: "ct-note" }, item.note) : null,
        el("span", { class: "muted small" }, `${nameOf(item.updated_by)} 감자가 적었어요`)),
    )));
}

ctForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!getMe()) {
    toast("오른쪽 위 '나는'에서 내 이름을 먼저 골라 주세요.", true);
    return;
  }
  const body = { ...Object.fromEntries(new FormData(ctForm)), member_id: getMe() };
  try {
    const saved = await api(`/api/core-times/${today}`, { method: "PUT", body });
    showUpdated(saved);
    toast("오늘의 코어타임을 저장했어요 ☕");
    await loadList();
  } catch (err) {
    toast(err.message, true);
  }
});

document.getElementById("ct-date").textContent = formatKoreanDate(today);
fillTimeOptions(ctForm.elements.time);
membersReady.then((members) => {
  memberNames = Object.fromEntries(members.map((m) => [m.id, m.name]));
  return Promise.all([loadToday(), loadList()]);
}).catch((err) => toast(err.message, true));
