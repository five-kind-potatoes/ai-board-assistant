// 감자 개인 페이지: 오늘의 감자, 최근 14일 요약, 기록 타임라인, 회고 목록

const page = document.getElementById("member-page");
const memberId = page.dataset.memberId;
const today = todayString();
const RECENT_DAYS = 14;

// 오늘부터 n일 전 날짜 (YYYY-MM-DD)
function daysAgo(n) {
  const [y, m, d] = today.split("-").map(Number);
  const date = new Date(y, m - 1, d - n);
  const pad = (v) => String(v).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function headerCard(member, todayRecord, role) {
  const level = todayRecord ? ENERGY_LEVELS[todayRecord.energy] : null;
  return el("section", { class: "card member-head" },
    el("div", { class: `potato ${todayRecord ? `energy-${todayRecord.energy}` : "hiding-static"}` },
      el("div", { class: "potato-body big", style: { background: member.color } },
        el("span", { class: "potato-face" }, level ? level.face : "- . -"))),
    el("div", { class: "member-head-text" },
      el("h1", {}, `${member.name} 감자`),
      role ? el("p", { class: "muted" }, `이번 스프린트 역할 · ${role}`) : null,
      todayRecord
        ? el("p", { class: "member-today" },
            el("span", { class: "energy-pill" }, `⚡${todayRecord.energy} ${level.label}`),
            todayRecord.message ? `“${todayRecord.message}”` : "")
        : el("p", { class: "muted" }, "🌱 아직 오늘 기록 전이에요")));
}

function statTile(label, value, sub) {
  return el("div", { class: "stat" },
    el("p", { class: "stat-label" }, label),
    el("p", { class: "stat-value" }, value),
    sub ? el("p", { class: "stat-sub muted" }, sub) : null);
}

function summaryTiles(recent) {
  const avgEnergy = recent.length
    ? (recent.reduce((sum, r) => sum + r.energy, 0) / recent.length).toFixed(1) : "–";
  const rates = recent.map((r) => achievementRate(r.todos)).filter((v) => v !== null);
  const avgRate = rates.length ? `${Math.round(rates.reduce((a, b) => a + b, 0) / rates.length)}%` : "–";
  return el("div", { class: "stat-row" },
    statTile("평균 에너지", avgEnergy, "최근 14일, 5점 만점"),
    statTile("기록한 날", `${recent.length}일`, `최근 ${RECENT_DAYS}일 중`),
    statTile("평균 할 일 달성률", avgRate, "할 일을 적은 날 기준"));
}

function timeline(records) {
  if (!records.length) {
    return el("section", { class: "card" }, el("h2", {}, "📅 기록 타임라인"),
      el("p", { class: "muted" }, "아직 기록이 없어요."));
  }
  return el("section", { class: "card" },
    el("h2", {}, "📅 기록 타임라인"),
    el("ul", { class: "timeline" }, ...records.map((r) => {
      const level = ENERGY_LEVELS[r.energy];
      const rate = achievementRate(r.todos);
      const done = r.todos.filter((t) => t.done).length;
      return el("li", { class: "timeline-item" },
        el("div", { class: "timeline-date" }, formatKoreanDate(r.date)),
        el("div", { class: "timeline-body" },
          el("div", { class: "timeline-head" },
            el("span", { class: "energy-pill" }, `${level.face}  ⚡${r.energy} ${level.label}`),
            rate !== null ? el("span", { class: "muted small" }, `할 일 ${done}/${r.todos.length} · ${rate}%`) : null),
          r.message ? el("p", { class: "timeline-message" }, `“${r.message}”`) : null,
          r.todos.length
            ? el("details", {},
                el("summary", { class: "muted small" }, "할 일 보기"),
                el("ul", { class: "timeline-todos" }, ...r.todos.map((t) =>
                  el("li", { class: t.done ? "done" : "" }, `${t.done ? "✅" : "⬜"} ${t.text}`))))
            : null));
    })));
}

function postsCard(posts) {
  return el("section", { class: "card" },
    el("h2", {}, "📝 회고"),
    posts.length
      ? el("ul", { class: "member-posts" }, ...posts.map((p) =>
          el("li", {},
            el("a", { href: `/posts/${p.id}` }, p.title),
            el("span", { class: "muted small" },
              `${formatDateTime(p.created_at)}${p.comment_count ? ` · 💬 ${p.comment_count}` : ""}`))))
      : el("p", { class: "muted" }, "아직 쓴 회고가 없어요."));
}

async function load(members) {
  const member = members.find((m) => m.id === memberId);
  if (!member) {
    page.replaceChildren(el("section", { class: "card muted" }, "이 감자를 찾을 수 없어요."));
    return;
  }
  document.title = `${member.name} 감자 · 감자밭 협업 AI 매니저`;

  const [records, posts, sprint] = await Promise.all([
    api(`/api/members/${memberId}/records?limit=30`),
    api(`/api/posts?author_id=${memberId}`),
    api("/api/sprints/current"),
  ]);
  const recordByDate = Object.fromEntries(records.map((r) => [r.date, r]));
  const recent = records.filter((r) => r.date >= daysAgo(RECENT_DAYS - 1) && r.date <= today);
  const role = sprint && (sprint.roles.find((r) => r.member_id === memberId) || {}).role;

  setChildren(page,
    headerCard(member, recordByDate[today], role),
    summaryTiles(recent),
    timeline(records),
    postsCard(posts));
}

membersReady.then(load).catch((err) => {
  page.replaceChildren(el("section", { class: "card muted" }, err.message));
});
