// 오늘 기록하기: 에너지, 오늘의 한마디, 할 일

const form = document.getElementById("record-form");
const needMe = document.getElementById("need-me");
const energyPicker = document.getElementById("energy-picker");
const messageInput = document.getElementById("message");
const messageCount = document.getElementById("message-count");
const todoList = document.getElementById("todo-list");
const todoInput = document.getElementById("todo-input");
const saveState = document.getElementById("save-state");

const today = todayString();
let state = { energy: null, message: "", todos: [] };
let dirty = false; // 저장하지 않은 변경이 있는지
let loadedFor = ""; // 지금 화면에 불러온 팀원 id

function setDirty(value) {
  dirty = value;
  saveState.textContent = dirty ? "저장하지 않은 변경이 있어요" : "";
  saveState.classList.toggle("warn", dirty);
}

function renderEnergy() {
  energyPicker.replaceChildren(...Object.entries(ENERGY_LEVELS).map(([value, level]) => {
    const n = Number(value);
    return el("button", {
      type: "button",
      role: "radio",
      "aria-checked": String(state.energy === n),
      class: `energy-option${state.energy === n ? " selected" : ""}`,
      onclick: () => { state.energy = n; setDirty(true); renderEnergy(); },
    },
      el("span", { class: "mini-potato" }, level.face),
      el("span", { class: "energy-label" }, `${n} · ${level.label}`),
    );
  }));
}

function renderMessage() {
  messageInput.value = state.message;
  messageCount.textContent = `${state.message.length}/100`;
}

function renderTodos() {
  todoList.replaceChildren(...state.todos.map((todo, i) =>
    el("li", { class: `todo${todo.done ? " done" : ""}` },
      el("label", {},
        (() => {
          const box = el("input", { type: "checkbox" });
          box.checked = todo.done;
          box.addEventListener("change", () => {
            todo.done = box.checked;
            setDirty(true);
            renderTodos();
          });
          return box;
        })(),
        el("span", {}, todo.text),
      ),
      el("button", {
        type: "button",
        class: "icon-btn",
        "aria-label": `${todo.text} 삭제`,
        onclick: () => { state.todos.splice(i, 1); setDirty(true); renderTodos(); },
      }, "✕"),
    )));

  if (!state.todos.length) {
    todoList.append(el("li", { class: "muted empty" }, "아직 할 일이 없어요. 아래에 적어 보세요."));
  }

  const rate = achievementRate(state.todos);
  const doneCount = state.todos.filter((t) => t.done).length;
  document.getElementById("rate-text").textContent =
    rate === null ? "" : `${state.todos.length}개 중 ${doneCount}개 완료 · ${rate}%`;
  document.getElementById("rate-bar").style.width = `${rate || 0}%`;
}

function render() {
  renderEnergy();
  renderMessage();
  renderTodos();
}

function addTodo() {
  const text = todoInput.value.trim();
  if (!text) return;
  if (state.todos.length >= 30) {
    toast("할 일은 30개까지 적을 수 있어요.", true);
    return;
  }
  state.todos.push({ text, done: false });
  todoInput.value = "";
  setDirty(true);
  renderTodos();
}

async function load(memberId, members) {
  if (!memberId) {
    form.hidden = true;
    needMe.hidden = false;
    loadedFor = "";
    return;
  }
  const record = await api(`/api/records/${memberId}/${today}`);
  state = { energy: record.energy, message: record.message, todos: record.todos };
  loadedFor = memberId;

  const member = members.find((m) => m.id === memberId);
  document.getElementById("today-name").textContent = member ? member.name : "";
  document.getElementById("today-date").textContent = formatKoreanDate(today);
  needMe.hidden = true;
  form.hidden = false;
  setDirty(false);
  if (!record.saved) saveState.textContent = "아직 오늘 기록이 없어요";
  render();
}

messageInput.addEventListener("input", () => {
  state.message = messageInput.value;
  messageCount.textContent = `${state.message.length}/100`;
  setDirty(true);
});

todoInput.addEventListener("keydown", (e) => {
  // 한글 입력 중(조합 중) Enter는 무시해야 마지막 글자가 두 번 들어가지 않아요
  if (e.key === "Enter" && !e.isComposing) {
    e.preventDefault();
    addTodo();
  }
});
document.getElementById("todo-add").addEventListener("click", addTodo);

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (state.energy === null) {
    toast("오늘 에너지를 골라 주세요.", true);
    return;
  }
  const button = document.getElementById("save-btn");
  button.disabled = true;
  try {
    const saved = await api(`/api/records/${loadedFor}/${today}`, { method: "PUT", body: state });
    state = { energy: saved.energy, message: saved.message, todos: saved.todos };
    setDirty(false);
    render();
    toast("오늘 기록을 저장했어요 🌱");
  } catch (err) {
    toast(err.message, true);
  } finally {
    button.disabled = false;
  }
});

window.addEventListener("beforeunload", (e) => {
  if (dirty) e.preventDefault();
});

membersReady.then((members) => {
  load(getMe(), members).catch((err) => toast(err.message, true));

  document.addEventListener("me-changed", (e) => {
    if (dirty && !confirm("저장하지 않은 변경이 있어요. 다른 사람으로 바꿀까요?")) {
      // 선택을 원래대로 되돌려요
      localStorage.setItem(ME_KEY, loadedFor);
      document.getElementById("me-select").value = loadedFor;
      return;
    }
    load(e.detail, members).catch((err) => toast(err.message, true));
  });
});
