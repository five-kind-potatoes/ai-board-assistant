// 화면 라우팅: 주소의 # 경로에 맞는 화면을 그린다.
import { renderAsk } from "./ask.js";
import { assistantWidget } from "./assistant.js";
import { renderConcept } from "./concept.js";
import { app, showError } from "./dom.js";
import { renderEdit, renderNew } from "./editor.js";
import { renderGraph } from "./graph.js";
import { renderGuide } from "./guide.js";
import { renderDetail, renderList } from "./posts.js";
import { renderSettings } from "./settings.js";
import { isCurrent, nextView } from "./view.js";

export async function route() {
  const token = nextView();
  const hash = location.hash || "#/";
  const detail = hash.match(/^#\/posts\/([^/]+)$/);
  const edit = hash.match(/^#\/posts\/([^/]+)\/edit$/);
  const concept = hash.match(/^#\/assistant\/concepts\/([^/]+)$/);
  // 화면 종류를 CSS에 알린다(상세만 가운데 좁은 읽기 폭).
  app.dataset.view = detail ? "detail" : edit ? "edit" : concept ? "concept"
    : { "#/new": "new", "#/assistant": "assistant", "#/ask": "ask", "#/settings": "settings", "#/list": "list" }[hash] ?? "graph";
  for (const link of document.querySelectorAll("header nav a")) {
    if (link.getAttribute("href") === hash) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  try {
    if (detail) await renderDetail(decodeURIComponent(detail[1]), token, assistantWidget);
    else if (edit) await renderEdit(decodeURIComponent(edit[1]), token);
    else if (concept) await renderConcept(decodeURIComponent(concept[1]), token);
    else if (hash === "#/new") renderNew(token);
    else if (hash === "#/assistant") await renderGuide(token);
    else if (hash === "#/ask") renderAsk();
    else if (hash === "#/settings") await renderSettings(token);
    else if (hash === "#/list") await renderList(token);
    else await renderGraph(token);
  } catch (err) {
    if (isCurrent(token)) showError(err);
  }
}

window.addEventListener("hashchange", route);
route();
