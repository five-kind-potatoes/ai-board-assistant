// 감자밭 메인: 프로젝트·스프린트·코어타임 요약과 팀원 감자들

const today = todayString();

async function renderBanner() {
  const banner = document.getElementById("project-banner");
  const project = await api("/api/project");

  if (!project.topic) {
    banner.replaceChildren(
      el("p", {}, "아직 프로젝트 정보가 없어요. "),
      el("a", { href: "/settings", class: "btn primary" }, "프로젝트 정보 입력하기"),
    );
    return;
  }

  setChildren(banner,
    el("div", { class: "banner-main" },
      el("p", { class: "muted" }, "우리 프로젝트"),
      el("h1", {}, project.topic),
      project.description ? el("p", {}, project.description) : null,
    ),
    project.d_day !== null
      ? el("div", { class: "dday" },
          el("strong", {}, formatDDay(project.d_day)),
          el("span", { class: "muted" }, `발표 ${project.presentation_date}`))
      : null,
  );
}

function daysLeft(endDate) {
  const [y, m, d] = endDate.split("-").map(Number);
  const [ty, tm, td] = today.split("-").map(Number);
  return Math.round((new Date(y, m - 1, d) - new Date(ty, tm - 1, td)) / 86400000);
}

async function renderSprintCard() {
  const card = document.getElementById("sprint-card");
  const sprint = await api("/api/sprints/current");
  if (!sprint) {
    card.replaceChildren(
      el("p", { class: "mini-label" }, "🏃 현재 스프린트"),
      el("p", { class: "muted" }, "진행 중인 스프린트가 없어요."),
      el("a", { href: "/sprints", class: "mini-link" }, "스프린트 만들기 →"));
    return;
  }
  const left = daysLeft(sprint.end_date);
  card.replaceChildren(
    el("p", { class: "mini-label" }, `🏃 스프린트 ${sprint.number}`,
      el("span", { class: "status-badge current" }, left === 0 ? "오늘 마지막 날" : `${left}일 남음`)),
    el("a", { href: "/sprints", class: "mini-title" }, sprint.goal),
    el("p", { class: "muted small" },
      `${formatKoreanDate(sprint.start_date)} ~ ${formatKoreanDate(sprint.end_date)}`));
}

async function renderCoreTimeCard() {
  const card = document.getElementById("coretime-card");
  const item = await api(`/api/core-times/${today}`);
  if (!item.saved) {
    card.replaceChildren(
      el("p", { class: "mini-label" }, "☕ 오늘의 코어타임"),
      el("p", { class: "muted" }, "아직 오늘 코어타임이 없어요."),
      el("a", { href: "/coretime", class: "mini-link" }, "스크럼에서 정하고 적기 →"));
    return;
  }
  setChildren(card,
    el("p", { class: "mini-label" }, "☕ 오늘의 코어타임",
      item.time ? el("span", { class: "ct-time" }, `🕑 ${formatTimeKo(item.time)}`) : null),
    el("a", { href: "/coretime", class: "mini-title" }, item.topic),
    item.note ? el("p", { class: "muted small clamp" }, item.note) : null);
}

function potato(member, record, isMe) {
  const name = el("div", { class: "potato-name" }, member.name);
  const href = `/members/${member.id}`;

  if (!record) {
    // 아직 오늘 기록이 없으면 흙 속에 숨어 있어요
    return el("a", { href, class: `potato hiding${isMe ? " is-me" : ""}`,
                     "aria-label": `${member.name}: 아직 오늘 기록 전` },
      el("div", { class: "sprout", "aria-hidden": "true" }, "🌱"),
      el("div", { class: "potato-hole" },
        el("div", { class: "potato-body", style: { background: member.color } },
          el("span", { class: "potato-face" }, "- . -"))),
      name,
      el("div", { class: "potato-stat muted-light" }, "아직 기록 전"));
  }

  const level = ENERGY_LEVELS[record.energy];
  const rate = achievementRate(record.todos);
  const done = record.todos.filter((t) => t.done).length;
  return el("a", { href, class: `potato energy-${record.energy}${isMe ? " is-me" : ""}`,
                   "aria-label": `${member.name}: 에너지 ${record.energy} ${level.label}` },
    el("div", { class: "bubble-slot" },
      record.message
        ? el("div", { class: "bubble", title: record.message },
            el("span", { class: "bubble-text" }, record.message))
        : null),
    el("div", { class: "potato-body", style: { background: member.color } },
      el("span", { class: "potato-face" }, level.face)),
    name,
    el("div", { class: "potato-stat" },
      `⚡${record.energy} ${level.label}`,
      rate !== null ? ` · 할 일 ${done}/${record.todos.length}` : ""));
}

async function renderField(members) {
  const records = await api(`/api/records?date=${today}`);
  const recordOf = Object.fromEntries(records.map((r) => [r.member_id, r]));
  const me = getMe();

  document.getElementById("field").replaceChildren(
    ...members.map((m) => potato(m, recordOf[m.id], m.id === me)));

  const cta = document.getElementById("my-cta");
  if (me && !recordOf[me]) {
    cta.replaceChildren(el("a", { href: "/today", class: "card cta" },
      "🌱 아직 오늘 기록을 안 했어요. 오늘 기록하러 가기 →"));
  } else {
    cta.replaceChildren();
  }
}

renderBanner().catch((err) => toast(err.message, true));
renderSprintCard().catch((err) => toast(err.message, true));
renderCoreTimeCard().catch((err) => toast(err.message, true));
membersReady.then(renderField).catch((err) => toast(err.message, true));
document.addEventListener("me-changed", () => membersReady.then(renderField));
