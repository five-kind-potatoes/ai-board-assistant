// 설정 화면: 프로젝트 정보와 팀원 관리

const projectForm = document.getElementById("project-form");
const memberForm = document.getElementById("member-form");
const memberList = document.getElementById("member-list");

async function loadProject() {
  const project = await api("/api/project");
  for (const name of ["topic", "description", "start_date", "presentation_date"]) {
    projectForm.elements[name].value = project[name] || "";
  }
}

projectForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(projectForm));
  try {
    await api("/api/project", { method: "PUT", body });
    toast("프로젝트 정보를 저장했어요.");
  } catch (err) {
    toast(err.message, true);
  }
});

function memberRow(m) {
  const nameInput = el("input", { value: m.name, maxlength: "20", "aria-label": "이름" });
  const colorInput = el("input", { type: "color", value: m.color, "aria-label": "감자 색" });

  const save = async () => {
    try {
      await api(`/api/members/${m.id}`, {
        method: "PUT",
        body: { name: nameInput.value, color: colorInput.value },
      });
      toast("저장했어요.");
      await refreshMembers();
    } catch (err) {
      toast(err.message, true);
    }
  };

  const remove = async () => {
    if (!confirm(`${m.name} 감자를 밭에서 뺄까요?`)) return;
    try {
      await api(`/api/members/${m.id}`, { method: "DELETE" });
      toast(`${m.name} 감자를 뺐어요.`);
      await refreshMembers();
    } catch (err) {
      toast(err.message, true);
    }
  };

  return el("li", { class: "row" },
    el("span", { class: "dot", style: { background: m.color } }),
    nameInput, colorInput,
    el("span", { class: "muted small", title: "구글 로그인 이메일 (서버 .env의 MEMBER_EMAILS에서 정해요)" },
      m.email || "로그인 이메일 없음"),
    el("button", { class: "btn", type: "button", onclick: save }, "저장"),
    el("button", { class: "btn danger", type: "button", onclick: remove }, "삭제"),
  );
}

async function refreshMembers() {
  const members = await loadMembers();
  memberList.replaceChildren(...members.map(memberRow));
}

memberForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(memberForm));
  try {
    await api("/api/members", { method: "POST", body });
    memberForm.reset();
    toast(`${body.name} 감자를 심었어요 🌱`);
    await refreshMembers();
  } catch (err) {
    toast(err.message, true);
  }
});

loadProject().catch((err) => toast(err.message, true));
membersReady.then((members) => memberList.replaceChildren(...members.map(memberRow)));
