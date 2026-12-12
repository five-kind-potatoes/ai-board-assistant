// 감자밭 메인 화면 (1단계: 프로젝트 정보와 팀원 감자)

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

function renderField(members) {
  const field = document.getElementById("field");
  const me = getMe();
  field.replaceChildren(...members.map((m) =>
    el("div", { class: `potato${m.id === me ? " is-me" : ""}` },
      el("div", { class: "potato-body", style: { background: m.color } },
        el("span", { class: "potato-face" }, "• ᴗ •")),
      el("div", { class: "potato-name" }, m.name),
    )));
}

renderBanner().catch((err) => toast(err.message, true));
membersReady.then(renderField);
document.addEventListener("me-changed", () => membersReady.then(renderField));
