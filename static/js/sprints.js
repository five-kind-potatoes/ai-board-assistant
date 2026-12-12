// 스프린트: 목표·기간·역할, 팀 회고(KPT), 지난 스프린트 Try 실천 체크

const chipsBox = document.getElementById("sprint-chips");
const view = document.getElementById("sprint-view");
const formCard = document.getElementById("sprint-form-card");
const sprintForm = document.getElementById("sprint-form");
const deleteBtn = document.getElementById("sprint-delete");

let members = [];
let memberOf = null;
let sprints = [];
let selectedId = "";
let editingId = ""; // 고치는 중인 스프린트 (비어 있으면 새로 만들기)
let editingRetro = false;
const today = todayString();

// "YYYY-MM-DD" 두 날짜 사이의 일수
function daysBetween(from, to) {
  const toDate = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  return Math.round((toDate(to) - toDate(from)) / 86400000);
}

function statusOf(sprint) {
  if (sprint.start_date > today) {
    return { key: "upcoming", label: `${daysBetween(today, sprint.start_date)}일 뒤 시작` };
  }
  if (sprint.end_date < today) return { key: "done", label: "끝남" };
  const left = daysBetween(today, sprint.end_date);
  return { key: "current", label: left === 0 ? "진행 중 · 오늘 마지막 날" : `진행 중 · ${left}일 남음` };
}

function shortDate(s) {
  const [, m, d] = s.split("-").map(Number);
  return `${m}/${d}`;
}

// ---------- 칩 ----------

function renderChips() {
  chipsBox.replaceChildren(...sprints.map((s) => {
    const current = statusOf(s).key === "current";
    return el("button", {
      type: "button",
      role: "tab",
      "aria-selected": String(s.id === selectedId),
      class: `chip${s.id === selectedId ? " selected" : ""}${current ? " is-current" : ""}`,
      onclick: () => { selectedId = s.id; editingRetro = false; render(); },
    }, `S${s.number}${current ? " 🏃" : ""}`);
  }));
}

// ---------- 선택한 스프린트 ----------

function infoCard(sprint) {
  const status = statusOf(sprint);
  return el("section", { class: `card sprint-info status-${status.key}` },
    el("div", { class: "sprint-info-head" },
      el("div", {},
        el("p", { class: "muted" },
          `스프린트 ${sprint.number} · ${formatKoreanDate(sprint.start_date)} ~ ${formatKoreanDate(sprint.end_date)}`),
        el("h2", { class: "sprint-goal" }, sprint.goal)),
      el("span", { class: `status-badge ${status.key}` }, status.label)),
    sprint.note ? el("p", { class: "sprint-note" }, sprint.note) : null,
    sprint.roles.length
      ? el("ul", { class: "role-list" }, ...sprint.roles.map((r) =>
          el("li", {}, authorChip(memberOf(r.member_id)), el("span", { class: "muted" }, r.role))))
      : el("p", { class: "muted" }, "아직 정한 역할이 없어요."),
    el("div", { class: "row post-actions" },
      el("button", { type: "button", class: "btn", onclick: () => openForm(sprint) }, "고치기")),
  );
}

function tryCheckCard(sprint) {
  const prev = sprints.find((s) => s.number === sprint.number - 1);
  if (!prev || !prev.tries.length) return null;

  return el("section", { class: "card" },
    el("h2", {}, `🎯 지난 스프린트(S${prev.number})의 Try, 실천했나요?`),
    el("ul", { class: "try-list" }, ...prev.tries.map((t, i) => {
      const choice = (value, label) => el("button", {
        type: "button",
        class: `try-btn${t.done === value ? " selected" : ""}`,
        "aria-pressed": String(t.done === value),
        // 이미 고른 걸 다시 누르면 "아직"으로 되돌려요
        onclick: () => checkTry(prev, i, t.done === value ? null : value),
      }, label);
      return el("li", { class: `try-item done-${t.done}` },
        el("span", { class: "try-text" }, t.text),
        el("div", { class: "try-choices" }, choice(true, "했어요 👍"), choice(false, "못 했어요")));
    })),
  );
}

function retroCard(sprint) {
  const sections = [
    ["Keep", "잘한 점, 계속할 것", sprint.retro.keep],
    ["Problem", "아쉬운 점, 문제", sprint.retro.problem],
    ["Try", "다음 스프린트에 해 볼 것", sprint.tries.map((t) => t.text)],
  ];

  if (editingRetro) {
    const form = el("form", { class: "form" },
      el("p", { class: "muted" }, "한 줄에 하나씩 적어 주세요. Try는 다음 스프린트에서 실천했는지 체크해요."),
      el("div", { class: "kpt-grid" }, ...sections.map(([name, hint, items]) =>
        el("label", { class: `kpt kpt-${name.toLowerCase()}` },
          el("strong", {}, name),
          (() => {
            const ta = el("textarea", { name: name.toLowerCase(), rows: "6", placeholder: hint });
            ta.value = items.join("\n");
            return ta;
          })()))),
      el("div", { class: "row" },
        el("button", { type: "submit", class: "btn primary" }, "회고 저장"),
        el("button", { type: "button", class: "btn", onclick: () => { editingRetro = false; render(); } }, "취소")),
    );
    form.addEventListener("submit", (e) => { e.preventDefault(); saveRetro(sprint, form); });
    return el("section", { class: "card" }, el("h2", {}, "📋 팀 회고"), form);
  }

  const empty = sections.every(([, , items]) => !items.length);
  return el("section", { class: "card" },
    el("div", { class: "todo-head" },
      el("h2", {}, "📋 팀 회고"),
      el("button", { type: "button", class: "btn", onclick: () => { editingRetro = true; render(); } },
        empty ? "회고 쓰기" : "고치기")),
    empty
      ? el("p", { class: "muted" }, "스프린트가 끝나면 함께 회고를 남겨 보세요.")
      : el("div", { class: "kpt-grid" }, ...sections.map(([name, , items]) =>
          el("div", { class: `kpt kpt-${name.toLowerCase()}` },
            el("strong", {}, name),
            items.length
              ? el("ul", {}, ...items.map((text) => el("li", {}, text)))
              : el("p", { class: "muted" }, "없음")))),
  );
}

function render() {
  renderChips();
  const sprint = sprints.find((s) => s.id === selectedId);
  if (!sprint) {
    view.replaceChildren(el("section", { class: "card muted empty-board" },
      "아직 스프린트가 없어요. 첫 스프린트를 만들어 보세요 🏃"));
    return;
  }
  setChildren(view, infoCard(sprint), tryCheckCard(sprint), retroCard(sprint));
}

// ---------- 저장 ----------

async function reload(keepId) {
  sprints = await api("/api/sprints");
  const current = sprints.find((s) => statusOf(s).key === "current");
  selectedId = sprints.some((s) => s.id === keepId)
    ? keepId
    : (current || sprints[sprints.length - 1] || {}).id || "";
  render();
}

async function checkTry(prev, index, done) {
  try {
    await api(`/api/sprints/${prev.id}/tries/${index}`, {
      method: "PUT",
      body: { text: prev.tries[index].text, done },
    });
    await reload(selectedId);
  } catch (err) {
    toast(err.message, true);
    await reload(selectedId);
  }
}

async function saveRetro(sprint, form) {
  const lines = (name) => form.elements[name].value.split("\n");
  try {
    await api(`/api/sprints/${sprint.id}/retro`, {
      method: "PUT",
      body: { keep: lines("keep"), problem: lines("problem"), tries: lines("try") },
    });
    editingRetro = false;
    toast("팀 회고를 저장했어요 📋");
    await reload(sprint.id);
  } catch (err) {
    toast(err.message, true);
  }
}

// ---------- 만들기·고치기 폼 ----------

function openForm(sprint) {
  editingId = sprint ? sprint.id : "";
  document.getElementById("sprint-form-title").textContent =
    sprint ? `스프린트 ${sprint.number} 고치기` : "스프린트 만들기";
  deleteBtn.hidden = !sprint;

  sprintForm.elements.goal.value = sprint ? sprint.goal : "";
  sprintForm.elements.start_date.value = sprint ? sprint.start_date : "";
  sprintForm.elements.end_date.value = sprint ? sprint.end_date : "";
  sprintForm.elements.note.value = sprint ? sprint.note || "" : "";

  // 새 스프린트는 지난 스프린트의 역할을 미리 채워 줘요
  const base = sprint || sprints[sprints.length - 1];
  const roleOf = Object.fromEntries((base ? base.roles : []).map((r) => [r.member_id, r.role]));
  document.getElementById("role-inputs").replaceChildren(...members.map((m) =>
    el("label", { class: "role-input" },
      authorChip(m),
      el("input", { "data-member-id": m.id, maxlength: "30", value: roleOf[m.id] || "",
                    placeholder: "예: 백엔드, 디자인, 스크럼 마스터" }))));

  formCard.hidden = false;
  sprintForm.elements.goal.focus();
}

function closeForm() {
  formCard.hidden = true;
  editingId = "";
}

sprintForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = {
    goal: sprintForm.elements.goal.value,
    start_date: sprintForm.elements.start_date.value,
    end_date: sprintForm.elements.end_date.value,
    note: sprintForm.elements.note.value,
    roles: [...document.querySelectorAll("#role-inputs input")].map((input) => ({
      member_id: input.dataset.memberId,
      role: input.value,
    })),
  };
  try {
    const saved = editingId
      ? await api(`/api/sprints/${editingId}`, { method: "PUT", body })
      : await api("/api/sprints", { method: "POST", body });
    toast(editingId ? "스프린트를 고쳤어요." : `스프린트 ${saved.number}을 만들었어요 🏃`);
    closeForm();
    await reload(saved.id);
  } catch (err) {
    toast(err.message, true);
  }
});

deleteBtn.addEventListener("click", async () => {
  const sprint = sprints.find((s) => s.id === editingId);
  if (!sprint || !confirm(`스프린트 ${sprint.number}을 지울까요? 팀 회고도 함께 지워져요. (개인 회고 글은 남아요)`)) return;
  try {
    await api(`/api/sprints/${sprint.id}`, { method: "DELETE" });
    toast("스프린트를 지웠어요.");
    closeForm();
    await reload("");
  } catch (err) {
    toast(err.message, true);
  }
});

document.getElementById("sprint-cancel").addEventListener("click", closeForm);
document.getElementById("new-sprint").addEventListener("click", () => openForm(null));

membersReady.then((list) => {
  members = list;
  memberOf = memberLookup(list);
  // 근거 링크처럼 /sprints?id=<id>로 들어오면 그 스프린트를 열어요
  return reload(new URLSearchParams(location.search).get("id") || "");
}).catch((err) => toast(err.message, true));
