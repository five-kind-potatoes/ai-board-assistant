// 학습 설정(#/settings): 한 사람용 학습 목적(/api/study/profile)과 관심사(/api/study/interests)를 따로 저장한다.
// 학습 가이드는 이 값을 읽어 퀴즈·방향 제안에 쓰고, 변경은 여기서만 한다. 관심사는 사용자가 직접 쓰며 노트 태그로 채우지 않는다.
import { api } from "./api.js";
import { app, el } from "./dom.js";
import { isCurrent } from "./view.js";

export const GOALS = [["interview", "기술 면접"], ["exam", "시험"], ["expand", "지식 확장"]];
const INTEREST_MAX = 12; // 서버 study.INTEREST_LIMITS와 같은 구현 기본값
const NO_GOAL = "아직 학습 목적을 고르지 않았습니다. 고르면 학습 가이드에서 퀴즈와 방향 제안을 받을 수 있습니다.";

export async function renderSettings(token) {
  const { goal: saved, interests } = await api("/api/study/profile");
  if (!isCurrent(token)) return;
  let goal = saved;
  let saving = false;
  const status = el("p", { className: "meta settings-status", role: "status", textContent: goal ? "" : NO_GOAL });
  const pills = GOALS.map(([value, text]) => {
    const pill = el("button", { type: "button", className: "guide-goal", textContent: text });
    pill.addEventListener("click", async () => {
      if (saving) return; // 버튼을 비활성화하면 키보드 포커스가 사라지므로 상태 변수로만 막는다
      saving = true;
      try {
        goal = (await api("/api/study/profile", { method: "PUT", body: JSON.stringify({ goal: value }) })).goal;
        show();
        status.className = "meta settings-status";
        status.role = "status";
        status.textContent = `학습 목적을 ${text}(으)로 저장했습니다.`;
      } catch (err) {
        status.className = "error settings-status";
        status.role = "alert";
        status.textContent = err.message;
      } finally {
        saving = false;
      }
    });
    return pill;
  });
  const show = () => GOALS.forEach(([value], i) => pills[i].setAttribute("aria-pressed", String(value === goal)));
  show();
  const group = el("div", { className: "guide-goals", role: "group" }, ...pills);
  group.setAttribute("aria-labelledby", "settings-goal-title");
  app.replaceChildren(
    el("h1", { textContent: "학습 설정" }),
    el("section", { className: "guide-section" },
      el("h2", { id: "settings-goal-title", textContent: "학습 목적" }),
      el("p", { className: "meta", textContent: "학습 가이드의 퀴즈 질문, 답변 판단, 방향 제안에 반영됩니다. 학습 상태는 목적별로 따로 기록됩니다." }),
      group, status),
    interestsSection(interests));
}

function interestsSection(initial) {
  const list = el("ol", { className: "interest-rows" });
  const status = el("p", { className: "meta interests-status", role: "status" });
  const limit = el("p", { className: "meta" });
  const add = el("button", { type: "button", className: "guide-quiz-open", textContent: "관심사 추가" });
  const save = el("button", { type: "button", className: "editor-save", textContent: "관심사 저장" });
  let next = 0;
  const update = () => {
    const full = list.children.length >= INTEREST_MAX;
    add.disabled = full;
    limit.textContent = full ? `관심사는 ${INTEREST_MAX}개까지 저장할 수 있습니다.` : "";
  };
  const row = ({ name, keywords }) => {
    const id = `interest-${next++}`;
    const nameInput = el("input", { id: `${id}-name`, name: "interest-name", value: name, maxLength: 40 });
    const keywordInput = el("input", { id: `${id}-keywords`, name: "interest-keywords", value: keywords.join(", ") });
    const remove = el("button", { type: "button", className: "guide-quiz-open", textContent: "삭제" });
    const item = el("li", { className: "interest-row" },
      el("label", { htmlFor: nameInput.id, textContent: "관심사 이름" }), nameInput,
      el("label", { htmlFor: keywordInput.id, textContent: "키워드 (선택, 쉼표로 구분)" }), keywordInput, remove);
    remove.addEventListener("click", () => { item.remove(); update(); add.focus(); });
    return item;
  };
  const show = (items) => { list.replaceChildren(...items.map(row)); update(); };
  add.addEventListener("click", () => {
    if (list.children.length >= INTEREST_MAX) return;
    const item = row({ name: "", keywords: [] });
    list.append(item);
    update();
    item.children[1].focus();
  });
  let saving = false;
  save.addEventListener("click", async () => {
    if (saving) return; // 버튼을 비활성화하면 키보드 포커스가 사라지므로 상태 변수로만 막는다
    saving = true;
    // 키워드는 쉼표로 나눠 빈 칸만 뺀다. 공백 정리·중복·상한 검사는 서버가 하고, 거부되면 입력은 그대로 둔다.
    const interests = [...list.children].map((item) => ({
      name: item.children[1].value,
      keywords: item.children[3].value.split(",").map((k) => k.trim()).filter(Boolean),
    }));
    try {
      show((await api("/api/study/interests", { method: "PUT", body: JSON.stringify({ interests }) })).interests);
      status.className = "meta interests-status";
      status.role = "status";
      status.textContent = "관심사를 저장했습니다.";
    } catch (err) {
      status.className = "error interests-status";
      status.role = "alert";
      status.textContent = err.message;
    } finally {
      saving = false;
    }
  });
  show(initial);
  return el("section", { className: "guide-section" },
    el("h2", { textContent: "관심사" }),
    el("p", { className: "meta", textContent: "학습 가이드의 전체 방향을 관심사별로 나눠 보입니다. 노트는 태그가 이름·키워드와 같거나 제목에 이름·키워드가 들어 있을 때만 그 관심사에 넣습니다. 키워드는 비워도 이름으로 맞춥니다. 노트 태그로 자동으로 채우지 않습니다." }),
    list, limit,
    el("div", { className: "interest-actions" }, add, save),
    status);
}
