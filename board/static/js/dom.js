// 공용 DOM 도구. 사용자 입력은 textContent로만 넣는다.
export const app = document.getElementById("app");

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  node.append(...children.filter((c) => c != null));
  return node;
}

export function formatDate(iso) {
  return new Date(iso).toLocaleString("ko-KR");
}

export function tags(list) {
  return el("div", {}, ...list.map((t) => el("span", { className: "tag", textContent: t })));
}

export function formValues(form) {
  return Object.fromEntries(new FormData(form).entries());
}

// AI 응답 대기: 호출한 버튼에 회전 표시(aria-busy)와 비활성 상태(aria-disabled)를 두고, 끝나면(성공·실패) 푼다.
// 새로 disabled를 걸지 않는다: 누른 버튼이 disabled가 되면 키보드 포커스가 body로 빠진다. 중복 실행은 호출 쪽 가드가 막는다.
export function setLoading(button, on) {
  for (const name of ["aria-busy", "aria-disabled"]) {
    if (on) button.setAttribute(name, "true");
    else button.removeAttribute(name);
  }
}

export function showError(err) {
  app.replaceChildren(el("p", { className: "error", textContent: err.message }));
}
