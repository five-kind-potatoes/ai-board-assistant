// 홈 노트 그래프: 저장된 글을 점으로 보여 주고 점에서 상세로 이동한다. AI 추천 연결(시험 적용)에 따라 배치한다.
// 점 색은 학습 가이드와 같은 학습 점수 온도다(점수 숫자는 홈에 보이지 않는다).
import { api } from "./api.js";
import { app, el } from "./dom.js";
import { centerId, fitScale, importanceSize, layoutGraph, linkCounts, pivotPoint, zoomBy } from "./graph_layout.js";
import { isCurrent } from "./view.js";

const SVG_NS = "http://www.w3.org/2000/svg";
export const LINK_NOTE = "선: AI 추천 연결 (내용 유사도)";
// 홈 점 지름: 연결 0개는 기존 8px, 호버 확대(1.25배)해도 배치 상자의 점 자리(16px) 안에 들게 12px까지.
const HOME_DOT = { min: 8, max: 12, step: 1.5 };

// 세 그래프(홈·가이드·개념 상세)가 함께 쓰는 SVG 요소 생성.
export function svgEl(tag, attrs, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

const px = (v) => `${v.toFixed(1)}px`;

// 학습 온도(실제 온도 아님): 학습 점수 0 붉음 → 50 중간색 → 100 푸름. 색 토큰은 :root(--color-score-*), 구간마다 선형 혼합.
const pct = (n) => Number(n.toFixed(2));
export function scoreColor(score) {
  const s = Math.max(0, Math.min(100, score));
  return `color-mix(in srgb, color-mix(in srgb, var(--color-score-low), var(--color-score-mid) ${pct(Math.min(100, s * 2))}%), var(--color-score-high) ${pct(Math.max(0, (s - 50) * 2))}%)`;
}

export function validLinks(data) {
  if (!Array.isArray(data?.links) || typeof data.min_score !== "number") throw new Error("invalid links");
  return data;
}

export async function renderGraph(token) {
  // 연결은 글 목록과 함께 요청하고 둘 다 받은 뒤 한 번만 배치한다(재배치로 점이 튀지 않게).
  // 연결을 못 받으면 선 없이 밀어내기만으로 펼친다.
  const postsRequest = api("/api/posts");
  const linksRequest = api("/api/graph/links").then(validLinks).catch(() => null);
  // 학습 점수를 못 받으면 점만 온도 없이 그린다.
  const scoresRequest = api("/api/study/status").then((d) => new Map(d.notes.map((n) => [n.id, n.score]))).catch(() => new Map());
  const { posts } = await postsRequest;
  const linkData = await linksRequest;
  const scores = await scoresRequest;
  if (!isCurrent(token)) return;
  const intro = el("div", { className: "graph-intro" },
    el("h1", { className: "home-title", textContent: "Note it. Own it." }),
    el("p", { className: "home-note", textContent: "임시 화면입니다." }));
  const graphMeta = el("div", { className: "graph-meta" },
    el("p", { className: "graph-count", textContent: `Notebook ${posts.length}개` }),
    el("p", { className: "graph-help", textContent: posts.length
      ? "점을 클릭해 글을 엽니다. 키보드는 Tab → Enter."
      : "아직 Notebook이 없습니다. 첫 Notebook을 작성해 보세요." }));
  const left = el("div", { className: "home-left" }, intro,
    el("a", { className: "home-create", href: "#/new" },
      el("span", { className: "home-create-icon" }),
      el("span", { textContent: posts.length ? "새 Notebook 작성" : "첫 Notebook 작성" })));

  const shown = new Set(posts.map((p) => p.id));
  const links = (linkData?.links ?? []).filter((l) => shown.has(l.source) && shown.has(l.target));
  const minScore = linkData?.min_score ?? 1;
  // 표시된 노트 사이 유효한 연결이 가장 많은 노트를 원점(피봇)에 둔다. 동점·연결 없음은 id 오름차순 첫 노트.
  const ids = posts.map((p) => p.id), degree = linkCounts(ids, links);
  const { positions } = layoutGraph(ids, links, minScore, centerId(ids, (id) => degree.get(id)), { spread: true }); // 중심 둘레 방향이 반원에 쏠리지 않게

  // 목록 순서(=Tab 순서)는 그대로 두고 위치만 정한다. 점 중심이 (left, top)에 온다.
  const nodes = posts.map((p) => {
    const score = scores.get(p.id);
    const link = el("a", { className: typeof score === "number" ? "node has-temp" : "node", href: `#/posts/${encodeURIComponent(p.id)}`, title: `${p.title} — ${p.author}` },
      el("span", { className: "dot" }),
      el("span", { className: "label", textContent: p.title }));
    if (typeof score === "number") link.style.setProperty("--guide-temp", scoreColor(score));
    link.setAttribute("aria-label", p.title); // 첫 노드 밖 제목은 호버·포커스 때만 보여(visibility) 읽기 이름을 따로 둔다
    const item = el("li", {}, link);
    // 점 크기 = 중요도(표시된 노트 사이 유효 연결 수). li에 두어 점 중심 오프셋(CSS)도 같은 값을 쓴다.
    item.style.setProperty("--graph-dot-size", `${importanceSize(degree.get(p.id), HOME_DOT)}px`);
    return { id: p.id, link, item };
  });
  const list = el("ul", { className: "graph-area" }, ...nodes.map((n) => n.item));
  list.setAttribute("aria-label", `Notebook ${posts.length}개`);
  // 그래프 층은 화면 전체(position: fixed)라 오른쪽 영역에 갇히지 않고 화면 가장자리에서만 잘린다.
  const canvas = el("div", { className: "graph-canvas" }, list);
  const area = el("div", { className: "graph-fit" }); // 맞춤 배율과 피봇의 기준이 되는 오른쪽 영역(빈 자리, 여백 안쪽)

  let lineEls = [];
  if (links.length) {
    // AI 추천 연결(시험 적용): 점 중심끼리 선. 점수가 기준값에 가까울수록 희미하다(0.30~0.60).
    lineEls = links.map(({ source, target, score }) => {
      const strength = Math.max(0, Math.min(1, (score - minScore) / (1 - minScore)));
      return { source, target, line: svgEl("line", { "stroke-opacity": (0.3 + 0.3 * strength).toFixed(2) }) };
    });
    canvas.prepend(svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" }, ...lineEls.map((l) => l.line)));
    graphMeta.append(el("p", { className: "graph-link-note", textContent: LINK_NOTE }));
  }

  // 피봇(오른쪽 영역 가운데에서 위·왼쪽으로 조금)에 원점을 그린다. 배치는 다시 계산하지 않고,
  // 오른쪽 영역 크기(맞춤 배율)와 휠 확대 배율로 점 사이 거리만 바꾼다.
  let zoom = 1;
  const draw = () => {
    const rect = area.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const viewportWidth = window.innerWidth;
    const pivot = pivotPoint(rect, viewportWidth, window.innerHeight, app.getBoundingClientRect().top);
    const scale = fitScale(positions, rect.width, rect.height) * zoom;
    const screen = new Map([...positions].map(([id, p]) => [id, { x: pivot.x + scale * p.x, y: pivot.y + scale * p.y }]));
    for (const { id, link, item } of nodes) {
      const { x, y } = screen.get(id);
      item.style.left = px(x);
      item.style.top = px(y);
      // 화면에 보이는 가로 위치에 따른 청색→보라 글로우
      link.style.setProperty("--node-position", `${Math.round(Math.max(0, Math.min(1, x / viewportWidth)) * 100)}%`);
    }
    for (const { source, target, line } of lineEls) {
      const a = screen.get(source), b = screen.get(target);
      for (const [k, v] of [["x1", a.x], ["y1", a.y], ["x2", b.x], ["y2", b.y]]) line.setAttribute(k, v.toFixed(1));
    }
  };
  // 그래프 층을 먼저 두어 왼쪽 콘텐츠·안내가 그 위에 그려진다(점이 그 뒤로 가려지는 것은 허용).
  const stage = el("section", { className: "home-stage" }, canvas, left, el("div", { className: "home-visual" }, graphMeta, el("div", { className: "graph" }, area)));
  // 홈 화면 어디서든 페이지 스크롤 대신 그래프를 확대·축소한다(트랙패드 핀치는 ctrlKey 휠).
  stage.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoom = zoomBy(zoom, e.deltaY, e.ctrlKey);
    draw();
  }, { passive: false });
  stage.setAttribute("aria-label", "Notebook 홈");
  app.replaceChildren(stage);
  draw();
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => (isCurrent(token) ? draw() : observer.disconnect()));
    observer.observe(area);
    observer.observe(stage); // 뷰포트 크기(피봇 10%)가 바뀌어도 다시 그린다
  }
}
