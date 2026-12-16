// 학습 가이드: 상태는 마지막 퀴즈 질문에 대한 판단이고, 학습 점수(100점, 구간 점수 평균)는 따로 보인다.
// 서버의 학습 우선순위(점수 낮은 순)를 그대로 사용해 다음 행동과 상태 근거를 보여 준다.
import { api } from "./api.js";
import { app, el, setLoading } from "./dom.js";
import { scoreColor, svgEl, validLinks } from "./graph.js";
import { FIT_MAX, LABEL_SIDES, NODE_BOX, centerId, fitScale, importanceSize, labelBox, layoutGraph, linkCounts, placeLabels } from "./graph_layout.js";
import { renderMath } from "./math.js";
import { markdownBlock } from "./posts.js";
import { isCurrent } from "./view.js";

export const STATUS = { unchecked: "미확인", checked: "최근 퀴즈 이해함", review: "다시 볼 것" };
export const VERDICT = { understood: "이해함", partial: "부분 이해", not_yet: "아직 아님" };
export const EDITED = "확인 후 수정됨";
// 서버 점수는 정밀 값이고 화면은 정수로 반올림한다(.5는 올림, Math.round). 상태 라벨과 섞지 않는다.
export const scoreText = (score) => `${Math.round(score)}점`;
export { scoreColor }; // 학습 온도 색(graph.js): 홈·가이드·개념 상세 그래프가 같은 색을 쓴다
const pct = (n) => Number(n.toFixed(2));
const tempMark = (score) => {
  const node = el("span", { className: "guide-temp-mark", "aria-hidden": "true" });
  node.style.setProperty("--guide-temp", scoreColor(score));
  return node;
};
const average = (notes) => notes.reduce((sum, n) => sum + n.score, 0) / notes.length; // 정밀 값 평균, 표시는 scoreText
// 점 지름 = 중요도(노트: 범주 안 유효 연결 수, 태그: 노트 수). 이전 순위 크기 15/12/9/8/7px의 범위를 그대로 쓴다.
const GUIDE_DOT = { min: 7, max: 15, step: 2 };
// 가이드 그래프 노드 레이블 상자(px): 폭은 JS가 캡션에 직접 넣고, 높이는 두 줄(말줄임), 점과의 간격 6px.
const LABEL = { height: 36, gap: 6 };
const ORDER_BOX = { width: 100, height: 30 }; // 왼쪽 아래 '점수 낮은 순' 표시 자리: 레이블이 덮지 않게 비운다

export const noteLink = (id, title) => el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: title });
export const conceptHref = (id) => `#/assistant/concepts/${encodeURIComponent(id)}`;
export const label = (text) => el("p", { className: "assistant-label", textContent: text });
export const alert = (message) => el("p", { className: "error", role: "alert", textContent: message });

// 상태 요약·다음 학습의 범위(2026-12-16 사용자 요청): 지금 열린 그래프 범위. name은 화면 표기, notes는 읽기 이름의 '…노트 N개' 앞말.
const ALL_SCOPE = { name: "전체 Notebook", notes: "전체 Notebook" };
const scopeOf = (category) => (!category || category.id === "all" ? ALL_SCOPE
  : category.id === "untagged" ? { name: "Page Flags 없음", notes: "Page Flags 없는 Notebook" }
    : { name: `${category.label} Page Flag`, notes: `${category.label} Page Flag Notebook` });

function statusOverview(notes, scope = ALL_SCOPE) {
  // 노트 학습 점수의 산술 평균을 온도로 보인다. 노트가 없으면 평균을 만들지 않는다(0·50으로 채우지 않음).
  const avg = notes.length ? average(notes) : null;
  const ring = el("div", { className: "guide-share-ring" },
    el("strong", { textContent: avg === null ? "—" : scoreText(avg) }),
    el("span", { textContent: "평균 학습 온도" }));
  ring.setAttribute("role", "img");
  ring.setAttribute("aria-label", avg === null ? "Notebook 0개, 학습 점수 평균 없음"
    : `${scope.notes} ${notes.length}개의 학습 점수 평균 ${scoreText(avg)}(100점 만점, 낮을수록 붉고 높을수록 푸름)`);
  ring.style.setProperty("--guide-share", `${pct(avg ?? 0)}%`);
  if (avg !== null) ring.style.setProperty("--guide-temp", scoreColor(avg));
  const marker = avg === null ? null : el("span", { className: "guide-temp-marker", "aria-hidden": "true" });
  marker?.style.setProperty("--guide-share", `${pct(avg)}%`);
  const scale = el("div", { className: "guide-temp-scale" },
    el("div", { className: "guide-temp-bar", "aria-hidden": "true" }, marker),
    el("div", { className: "guide-temp-ticks" }, ...["0", "50", "100"].map((t) => el("span", { className: "guide-temp-tick", textContent: t }))),
    el("div", { className: "guide-temp-ends" }, el("span", { textContent: "낮음 · 붉음" }), el("span", { textContent: "높음 · 푸름" })));
  scale.setAttribute("role", "img");
  scale.setAttribute("aria-label", "학습 온도 범례: 0점 붉음, 50점 중간색, 100점 푸름");
  return el("section", { className: "guide-status-overview", "aria-label": "학습 상태 요약" },
    el("div", { className: "guide-section-heading" },
      el("h2", { textContent: "현재 확인 상태" }),
      el("span", { className: "meta", textContent: `${scope.name} · Notebook ${notes.length}개` })),
    el("div", { className: "guide-status-visual" }, ring, scale),
    el("p", { className: "meta guide-temp-note", textContent: "온도는 Notebook 학습 점수(0~100) 평균입니다. 실제 온도가 아닙니다." }));
}

function nextStudy(notes, scope = ALL_SCOPE) {
  const next = notes[0]; // 서버 학습 우선순위(점수 낮은 순) 첫 노트
  if (!next) return el("section", { className: "guide-next is-compact" },
    label("다음 학습"), el("h2", { textContent: "첫 Notebook부터 시작하세요" }),
    el("p", { className: "meta", textContent: "Notebook을 작성하면 이곳에 다음 학습 항목을 제안합니다." }),
    el("a", { className: "guide-next-link", href: "#/new", textContent: "Notebook 작성하기 →" }));
  const guidance = next.status === "review"
    ? "Notebook을 다시 읽고, 기억나는 내용을 먼저 설명한 뒤 퀴즈로 확인해 보세요."
    : next.status === "unchecked"
      ? "Notebook을 덮고 핵심을 떠올려 본 뒤 퀴즈로 확인해 보세요."
      : "이미 확인한 Notebook입니다. 시간을 두고 다시 떠올려 보세요.";
  return el("section", { className: "guide-next is-compact" },
    label(`다음 학습 · ${scope.name}`),
    el("div", { className: "guide-next-title" }, tempMark(next.score),
      el("h2", { textContent: next.title })),
    el("p", { className: "guide-next-state", textContent: `${STATUS[next.status]}${next.updated_after_check ? ` · ${EDITED}` : ""} · 학습 점수 ${scoreText(next.score)}` }),
    el("p", { className: "guide-next-guidance", textContent: guidance }),
    el("a", { className: "guide-next-link", href: conceptHref(next.id), textContent: "개념 열기 →" }));
}

// 그래프 범주(2026-12-16 사용자 확정): 노트에 저장된 태그마다 하나 + 태그 없는 노트 '태그 없음'(간선 없는 별도 범주, 마지막).
// 태그 온도 = 속한 노트 학습 점수 평균. 태그 사이 선은 같은 노트에 함께 붙은 두 태그만(쌍마다 한 번), 유사도는 쓰지 않는다.
export function tagCategories(notes) {
  const groups = new Map(); // 저장된 태그 문자열 그대로. 노트는 서버 학습 우선순위 순이라 범주 안 순서도 그대로다.
  const pairs = new Set();
  for (const n of notes) {
    const tags = [...new Set(n.tags)];
    for (const tag of tags) groups.set(tag, [...(groups.get(tag) ?? []), n]);
    tags.sort().forEach((a, i) => tags.slice(i + 1).forEach((b) => pairs.add(JSON.stringify([a, b]))));
  }
  const tagId = (tag) => `tag:${tag}`;
  const list = [...groups].map(([tag, members]) => ({ id: tagId(tag), label: tag, members, score: average(members),
    aria: `${tag} Page Flag` }));
  list.sort((a, b) => a.score - b.score || b.members.length - a.members.length || a.label.localeCompare(b.label));
  const untagged = notes.filter((n) => !n.tags.length);
  if (untagged.length) list.push({ id: "untagged", label: "Page Flags 없음", members: untagged, score: average(untagged), aria: "Page Flags 없음" });
  const links = [...pairs].map((p) => { const [a, b] = JSON.parse(p); return { source: tagId(a), target: tagId(b) }; });
  return { categories: list, links };
}

const GRID_ROW = 66; // 태그 그래프 칸 배치 한 줄 높이: 가장 큰 점 15px + 위 여백 8px + 간격 6px + 레이블 두 줄 36px
const hitBox = ({ x, y, r }) => ({ left: x - 1.25 * r, top: y - 1.25 * r, right: x + 1.25 * r, bottom: y + 1.25 * r });
const boxesOverlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

// 학습 가이드 그래프: 처음에는 태그 범주 그래프, 태그를 누르면 같은 영역이 그 범주의 노트 그래프로 바뀐다(뒤로가기로 복귀).
// 노트 그래프의 선은 홈과 같은 내용 유사도 연결 중 범주 안 노트끼리만. 범주 노트 수는 자르지 않는다.
function guideGraph(notes, linkData, token, onScope = () => {}) {
  // 이전 서버(tags 없는 상태 응답)면 범주를 만들 수 없다: 서버 업데이트를 알리고 전체 노트 그래프를 보인다.
  const stale = notes.some((n) => !Array.isArray(n.tags));
  const { categories, links: tagLinks } = stale ? { categories: [], links: [] } : tagCategories(notes);
  const heading = el("h2", { id: "guide-graph-title" });
  const back = el("button", { type: "button", className: "guide-graph-back", textContent: "← Page Flags 그래프", hidden: true });
  const hint = el("p", { className: "meta guide-graph-hint" });
  const map = el("ol", { className: "graph-area guide-focus-map" });
  const svg = svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" });
  const canvas = el("div", { className: "guide-map-canvas" }, svg, map,
    el("span", { className: "guide-map-order", textContent: "점수 낮은 순" }));
  let items = [], lineEls = [], positions = new Map(), current = null, gridMode = false, centerKey = null;

  const caption = (text, score) => el("span", { className: "guide-node-caption" }, el("span", { className: "label", textContent: text }),
    el("span", { className: "guide-node-score", textContent: scoreText(score) }));
  const sized = (node, weight, score) => {
    const size = importanceSize(weight, GUIDE_DOT); // 학습 점수·우선순위는 크기가 아니라 온도 색으로만 보인다
    node.style.setProperty("--guide-dot-size", `${size}px`);
    node.style.setProperty("--guide-temp", scoreColor(score)); // 행성 온도 = 학습 점수(태그는 평균)
    return size;
  };
  const tagNode = (c, weight) => {
    const node = el("button", { type: "button", className: "node guide-map-node guide-tag-node", title: c.label },
      el("span", { className: "dot", "aria-hidden": "true" }), caption(c.label, c.score));
    node.setAttribute("aria-label", `${c.aria}, Notebook ${c.members.length}개, 평균 학습 점수 ${scoreText(c.score)}`);
    node.addEventListener("click", () => show(c));
    return { id: c.id, size: sized(node, weight, c.score), link: node };
  };
  const noteNode = (note, weight) => {
    const node = el("a", { className: `node guide-map-node status-${note.status}${note.updated_after_check ? " is-edited" : ""}`,
      href: conceptHref(note.id), title: note.title }, el("span", { className: "dot", "aria-hidden": "true" }), caption(note.title, note.score));
    // 상태 글자는 캡션에 쓰지 않는다: 읽기 이름(aria-label)으로 전한다.
    node.setAttribute("aria-label", `${note.title}, ${STATUS[note.status]}${note.updated_after_check ? `, ${EDITED}` : ""}, 학습 점수 ${scoreText(note.score)}`);
    return { id: note.id, size: sized(node, weight, note.score), link: node };
  };

  // category: null이면 태그 범주 그래프, 아니면 그 범주(또는 이전 서버의 전체 노트)의 노트 그래프.
  function show(category) {
    const from = current;
    current = category;
    const members = category ? category.members : [];
    const visible = new Set(members.map((n) => n.id));
    let links, minScore;
    if (category) {
      links = (linkData?.links ?? []).filter((l) => visible.has(l.source) && visible.has(l.target));
      minScore = linkData?.min_score ?? 0;
    } else {
      links = tagLinks.map((l) => ({ ...l, score: 1 }));
      minScore = 0;
    }
    // 가이드는 연결 기준값보다 낮은 바닥(0.6)으로 당기는 힘을 정한다: 점수 순 거리는 그대로 두되 차이를 줄여
    // 서로 연결된 세 노트가 일직선이 아니라 삼각형으로 읽히게 한다(홈은 기준값 그대로).
    // 범주 안 노트 연결의 거리 계산은 기존 가이드 그래프 값을 유지한다. 노트가 많아지면 재평가한다.
    // 중요도가 가장 큰 노드를 영역 가운데(원점)에 둔다: 노트는 범주 안 유효한 연결 수, 태그는 태그 선 수가 아니라
    // 그 태그를 가진 실제 노트 수. 동점은 id 오름차순. 회전은 원점 기준이라 가운데가 유지되고, 칸 배치도 가운데 자리를 따로 둔다(arrange).
    const ids = (category ? members : categories).map((n) => n.id);
    const degree = linkCounts(ids, links), size = new Map(categories.map((c) => [c.id, c.members.length]));
    const weight = category ? (id) => degree.get(id) : (id) => size.get(id); // 중심·점 크기가 같은 중요도를 쓴다
    items = category ? members.map((n) => noteNode(n, weight(n.id))) : categories.map((c) => tagNode(c, weight(c.id)));
    const center = centerKey = centerId(ids, weight);
    // 노트 그래프는 중심 둘레 방향이 반원에 쏠리지 않게 퍼뜨린다(spread). 태그 그래프는 이름이 늘 보여 기존 배치·레이블 검사를 그대로 쓴다.
    ({ positions } = layoutGraph(ids, links, category ? Math.min(minScore || 1, 0.6) : minScore, center, { spread: Boolean(category) }));
    lineEls = links.map(({ source, target, score }) => {
      const strength = category ? Math.max(0, Math.min(1, (score - minScore) / Math.max(0.001, 1 - minScore))) : 0.5;
      // 가이드는 발광하는 큰 점 사이의 짧은 선이라 홈(0.30~0.60)보다 진하게 둔다.
      return { source, target, line: svgEl("line", { "stroke-opacity": (0.55 + 0.3 * strength).toFixed(2) }) };
    });
    svg.replaceChildren(...lineEls.map((e) => e.line));
    map.replaceChildren(...items.map((entry) => el("li", {}, entry.link)));
    items.forEach((entry, i) => { entry.item = map.children[i]; entry.caption = entry.link.children[1]; });
    map.className = `graph-area guide-focus-map${category ? "" : " is-tags"}`;
    map.setAttribute("aria-label", category ? `${category.label} Notebook ${members.length}개, 학습 점수 낮은 순`
      : `Page Flags ${categories.length}개, 평균 학습 점수 낮은 순`);
    heading.textContent = category ? `${category.label} · Notebook ${members.length}개` : "Page Flags별 Notebook";
    hint.textContent = category
      ? "점: Notebook(학습 점수 온도) · 선: AI 추천 연결(내용 유사도), 이 범주 안 Notebook끼리만 · 점을 누르면 개념 상세"
      : "점: Page Flag(속한 Notebook 학습 점수 평균 온도) · 선: 같은 Notebook에 함께 붙은 Page Flags · Page Flag를 누르면 그 Notebook들을 봅니다";
    back.hidden = !category || stale;
    canvas.style.minHeight = "";
    gridMode = false;
    onScope(category); // 상태 요약·다음 학습을 이 범위로 바꾼다(태그 범주 그래프 = 전체)
    draw();
    if (category && !stale) back.focus();
    else if (from) items.find((entry) => entry.id === from.id)?.link.focus();
  }
  back.addEventListener("click", () => show(null));

  // 노트 그래프(2026-12-16 배치 개편): 힘 배치를 회전 없이 한 배율로 그린다. 제목은 첫 노드만 늘 보이고 나머지는 호버·포커스 때
  // 다른 요소 위에 어두운 바탕으로 뜨므로, 숨은 레이블은 장애물로 보지 않는다.
  // 맞춤 배율에서 누름 영역(지름 = 점 지름 × 2)이 겹치거나 첫 제목이 다른 점을 가리면, 가로 폭은 두고 그래프 높이를 늘려 배율을 키운다.
  // 폭이 모자라 첫 제목 자리를 끝내 못 찾으면 누름 영역 기준의 가장 작은 높이를 쓰고 첫 제목은 뒤에 그려지는 점들 아래에 둔다(점·클릭 유지).
  // 폭이 모자라 누름 영역 자체를 뗄 수 없으면 아래 국소 조정 폴백을 쓴다.
  function arrangeNotes(rect, label) {
    const { width: bw, height: bh, dotY } = NODE_BOX;
    const pts = items.map(({ id, size }) => ({ ...positions.get(id), hit: size }));
    let need = 0;
    pts.forEach((p, i) => pts.forEach((q, j) => {
      const d = Math.hypot(p.x - q.x, p.y - q.y);
      if (j > i) need = Math.max(need, d ? (p.hit + q.hit) / d : Infinity);
    }));
    const widthScale = Math.min(FIT_MAX, ...pts.map((p) => (p.x ? (rect.width / 2 - bw / 2) / Math.abs(p.x) : Infinity)));
    const heightFor = (target) => Math.max(rect.height, Math.ceil(2 * Math.max(...pts.map((p) => (p.y < 0 ? dotY - target * p.y : bh - dotY + target * p.y)))));
    // rel: 중심(영역 가운데) 기준 화면 좌표. 레이블 자리: 영역 안이고 다른 점(호버 확대)을 가리지 않는 첫 쪽. 늘 보이는 첫 제목은 순서 표시도 피한다.
    const place = (rel, height) => {
      const points = rel.map(({ x, y }, i) => ({ x: rect.width / 2 + x, y: height / 2 + y, r: items[i].size / 2 }));
      const corner = { left: 0, top: height - ORDER_BOX.height, right: ORDER_BOX.width, bottom: height };
      const inside = (b) => b.left >= 0 && b.top >= 0 && b.right <= rect.width && b.bottom <= height;
      let firstClear = true;
      const placed = points.map((p, i) => {
        const box = (side) => labelBox(p, p.r, side, label);
        const clear = (b) => points.every((q, j) => j === i || !boxesOverlap(b, hitBox(q))) && (i > 0 || !boxesOverlap(b, corner));
        const side = LABEL_SIDES.find((s) => inside(box(s)) && clear(box(s)));
        if (!side && i === 0) firstClear = false;
        return { side: side ?? LABEL_SIDES.find((s) => inside(box(s))) ?? "below" };
      });
      return { points, placed, firstClear, height };
    };
    const scaled = (scale) => items.map(({ id }) => ({ x: scale * positions.get(id).x, y: scale * positions.get(id).y }));
    const layoutAt = (height) => place(scaled(fitScale(positions, rect.width, height)), height);
    let chosen;
    if (need > widthScale) {
      // 폭이 모자라 어떤 높이로도 한 배율로는 누름 영역을 뗄 수 없다: 폭이 허용하는 가장 큰 배율로 그린 뒤 겹친 쌍만 서로 밀어 떼고
      // (중심 고정, 가로는 레이블이 들어가는 범위 안), 늘어난 세로만큼 높이를 키운다. 칸 배치로 바꾸지 않아 겹치지 않은 노드는 그대로다.
      const rel = scaled(widthScale), ci = items.findIndex((entry) => entry.id === centerKey), xMax = rect.width / 2 - bw / 2;
      for (let pass = 0; pass < 500; pass++) {
        let moved = false;
        for (let i = 0; i < rel.length; i++) {
          for (let j = i + 1; j < rel.length; j++) {
            const dx = rel[j].x - rel[i].x, dy = rel[j].y - rel[i].y, d = Math.hypot(dx, dy), gap = items[i].size + items[j].size - d;
            if (gap <= 0) continue;
            moved = true;
            // 처음엔 서로 잇는 방향으로, 가로 끝에 막혀 맴돌면(100회 뒤) 세로로만 민다(높이는 늘릴 수 있다).
            const [ux, uy] = pass < 100 && d > 1e-9 ? [dx / d, dy / d] : [0, dy > 0 || (dy === 0 && j > i) ? 1 : -1];
            const share = i === ci ? 0 : j === ci ? 1 : 0.5, push = gap + 0.01; // share: i가 움직이는 몫
            rel[i].x -= ux * push * share; rel[i].y -= uy * push * share;
            rel[j].x += ux * push * (1 - share); rel[j].y += uy * push * (1 - share);
            for (const k of [i, j]) rel[k].x = Math.max(-xMax, Math.min(xMax, rel[k].x));
          }
        }
        if (!moved) break;
      }
      const height = Math.max(rect.height, Math.ceil(2 * Math.max(...rel.map((q) => (q.y < 0 ? dotY - q.y : bh - dotY + q.y)))));
      chosen = place(rel, height);
    } else {
      const base = need;
      chosen = layoutAt(heightFor(base));
      for (let target = base; !chosen.firstClear && target < widthScale;) {
        target = Math.min(widthScale, target * 1.15);
        const tried = layoutAt(heightFor(target));
        if (tried.firstClear) chosen = tried;
      }
    }
    if (chosen.height > rect.height) canvas.style.minHeight = `${chosen.height}px`; // 크기가 바뀌면 ResizeObserver가 다시 그린다
    return chosen;
  }

  // 태그 그래프: 이름이 모두 늘 보이므로 배율을 바꿔 가며 모든 레이블이 서로·점과 겹치지 않는 배치를 찾고, 없으면 칸 배치로 바꾼다.
  function arrange(rect, label) {
    if (current) return arrangeNotes(rect, label);
    const area = { width: rect.width, height: rect.height };
    const order = [{ left: 0, top: rect.height - ORDER_BOX.height, right: ORDER_BOX.width, bottom: rect.height }];
    // 회전(15° 간격)과 배율 후보 중 레이블을 모두 놓을 수 있는 가장 큰 그림을 고른다. 회전·같은 배율은 거리·각도를
    // 바꾸지 않아 관련성 거리 의미와 삼각형 모양이 그대로다. 칸 배치(관계 없음)는 정말 놓을 수 없을 때만 쓴다.
    // 칸 배치로 한 번 바뀐 범주는 그 범주를 보는 동안 칸 배치를 유지한다: 늘린 높이로 다시 그릴 때 힘 배치로 되돌아가 점이 튀지 않게.
    if (!gridMode) {
      const candidates = [];
      for (let deg = 0; deg < 180; deg += 15) {
        const c = Math.cos((deg * Math.PI) / 180), s = Math.sin((deg * Math.PI) / 180);
        const turned = new Map([...positions].map(([id, { x, y }]) => [id, { x: x * c - y * s, y: x * s + y * c }]));
        const base = fitScale(turned, rect.width, rect.height);
        for (const m of [1, 0.86, 0.74, 0.62, 0.5]) candidates.push({ turned, scale: base * m });
      }
      candidates.sort((a, b) => b.scale - a.scale); // 같은 크기면 먼저 넣은(회전이 작은) 후보
      for (const { turned, scale } of candidates) {
        const points = items.map(({ id, size }) => {
          const p = turned.get(id);
          return { x: rect.width / 2 + scale * p.x, y: rect.height / 2 + scale * p.y, r: size / 2 };
        });
        const placed = placeLabels(points, label, area, order);
        if (placed) return { points, placed };
      }
    }
    gridMode = true;
    // 칸 배치: 한 줄에 레이블 폭만큼씩, 레이블은 점 아래. 줄 수가 영역에 들지 않으면 그래프 높이를 늘린다(노트를 빼지 않는다).
    // 중요도 중심 노드는 칸 배치에서도 영역 정가운데에 두고, 그 점(호버 확대)·아래 레이블과 닿는 칸은 비워 나머지를 기존 순서로 채운다.
    const cols = Math.max(1, Math.floor((rect.width - 16) / (label.width + 12)));
    const colW = rect.width / cols, rowStep = GRID_ROW;
    const ci = items.findIndex((entry) => entry.id === centerKey), centerR = items[ci].size / 2;
    const below = centerR + label.gap + label.height; // 가운데 점 중심에서 아래 레이블 끝까지
    // 칸 하나가 차지할 수 있는 세로 범위: 줄 위에서 8px + 가장 큰 점 지름 + 간격 + 레이블(오프셋 0 기준).
    const cellDepth = 8 + GUIDE_DOT.max + label.gap + label.height;
    let rows = Math.ceil(items.length / cols), height, rowH, cells;
    for (;; rows++) {
      // 가운데 레이블이 왼쪽 아래 순서 표시와 영역 끝을 넘지 않을 만큼은 높이를 둔다.
      height = Math.max(rect.height, rows * rowStep + ORDER_BOX.height, 2 * (below + ORDER_BOX.height));
      rowH = (height - ORDER_BOX.height) / rows;
      const mid = { left: rect.width / 2 - label.width / 2, right: rect.width / 2 + label.width / 2,
        top: height / 2 - 1.25 * centerR, bottom: height / 2 + below };
      cells = [];
      for (let c = 0; c < rows * cols; c++) {
        const x = colW * (c % cols + 0.5), top = rowH * Math.floor(c / cols);
        if (!boxesOverlap(mid, { left: x - label.width / 2, right: x + label.width / 2, top, bottom: top + cellDepth })) cells.push(c);
      }
      if (cells.length >= items.length - 1) break;
    }
    if (height > rect.height) canvas.style.minHeight = `${height}px`; // 크기가 바뀌면 ResizeObserver가 다시 그린다
    const gridArea = { width: rect.width, height };
    const corner = [{ ...order[0], top: height - ORDER_BOX.height, bottom: height }];
    const points = items.map(({ size }, i) => {
      const r = size / 2;
      if (i === ci) return { x: rect.width / 2, y: height / 2, r };
      const cell = cells[i < ci ? i : i - 1]; // 가운데 노드를 뺀 기존 순서
      return { x: colW * (cell % cols + 0.5), y: rowH * Math.floor(cell / cols) + r + 8, r };
    });
    return { points, placed: placeLabels(points, label, gridArea, corner) ?? points.map(() => ({ side: "below" })) };
  }
  function draw() {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height || !items.length) return;
    const label = { ...LABEL, width: rect.width < 450 ? 100 : 112 };
    const { points, placed } = arrange(rect, label);
    const screen = new Map();
    items.forEach(({ id, link, item, caption }, i) => {
      const { x, y } = points[i];
      screen.set(id, { x, y });
      item.style.left = `${x.toFixed(1)}px`;
      item.style.top = `${y.toFixed(1)}px`;
      caption.dataset.side = placed[i].side;
      caption.style.width = `${label.width}px`;
      link.style.setProperty("--node-position", `${Math.round(Math.max(0, Math.min(1, x / rect.width)) * 100)}%`);
    });
    for (const { source, target, line } of lineEls) {
      const from = screen.get(source), to = screen.get(target);
      for (const [key, value] of [["x1", from.x], ["y1", from.y], ["x2", to.x], ["y2", to.y]]) line.setAttribute(key, value.toFixed(1));
    }
  }
  heading.textContent = "Page Flags별 Notebook";
  const section = el("section", { className: "guide-notes" },
    el("div", { className: "guide-section-heading" }, heading, back),
    stale ? el("p", { className: "meta", role: "status", textContent:
      "서버가 이전 버전이라 Notebook의 Page Flags를 받지 못했습니다. 서버를 다시 시작(업데이트)한 뒤 새로고침해 주세요. 지금은 전체 Notebook을 보입니다." }) : null,
    notes.length ? hint : null,
    notes.length ? canvas : el("p", { className: "meta", textContent: "아직 Notebook이 없습니다." }));
  section.setAttribute("aria-labelledby", heading.id);
  function start() {
    if (notes.length) show(stale ? { id: "all", label: "전체 Notebook", members: notes } : null);
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => (isCurrent(token) ? draw() : observer.disconnect()));
      observer.observe(canvas);
    }
  }
  return { section, start };
}

export async function renderGuide(token) {
  const statusRequest = api("/api/study/status");
  const linksRequest = api("/api/graph/links").then(validLinks).catch(() => null);
  const data = await statusRequest;
  const linkData = await linksRequest;
  if (!isCurrent(token)) return;
  let overview = statusOverview(data.notes), next = nextStudy(data.notes);
  // 열린 그래프 범위가 바뀌면 같은 자리의 상태 요약·다음 학습을 그 범위 노트(서버 학습 우선순위 순)로 다시 그린다.
  const graph = guideGraph(data.notes, linkData, token, (category) => {
    const scope = scopeOf(category);
    const notes = scope === ALL_SCOPE ? data.notes : category.members;
    const freshOverview = statusOverview(notes, scope), freshNext = nextStudy(notes, scope);
    overview.replaceWith(freshOverview);
    next.replaceWith(freshNext);
    overview = freshOverview;
    next = freshNext;
  });
  app.replaceChildren(el("div", { className: "guide-stage" },
    el("div", { className: "guide-overview" },
      el("div", { className: "guide-hero" },
        el("p", { className: "guide-eyebrow", textContent: "STUDY GUIDE / YOUR NOTES" }),
        el("h1", { textContent: "학습 가이드" })),
      overview,
      graph.section,
      next)));
  graph.start();
}

let quizInstance = 0;
// AI 퀴즈 질문: 서버의 question_html(본문과 같은 escape된 Markdown 변환)을 넣고 수식은 로컬 KaTeX로 조판한다.
// question_html이 없는 이전 응답은 원문 글자 그대로. 조판 실패는 renderMath가 그 자리에 원문과 함께 알린다.
export function questionText(q) {
  if (!q.question_html) return el("p", { className: "guide-question", textContent: q.question });
  const node = markdownBlock(q.question_html);
  node.className = "markdown guide-question";
  renderMath(node);
  return node;
}

export function showQuiz(box, quiz, onJudged, onConflict, opts = {}) {
  const id = `guide-answer-${quiz.post.id}-${quiz.section?.index ?? 0}-${++quizInstance}`;
  const answer = el("textarea", { id, name: "answer", required: true, maxLength: 5000, rows: 4 });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "답 제출" });
  const status = el("p", { className: "error", role: "alert" });
  const result = el("div", { className: "guide-verdict-box" });
  const form = el("form", { className: "editor-form guide-answer" },
    el("label", { htmlFor: id, textContent: "내 답" }), answer, submit, status);
  let busy = false;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    // 제출 버튼을 disabled로 바꾸면 키보드 포커스가 body로 빠지므로 busy 플래그로만 중복 제출을 막는다(표시는 aria-disabled).
    setLoading(submit, true);
    status.textContent = "";
    try {
      const data = await api("/api/study/checks", { method: "POST", body: JSON.stringify({
        post_id: quiz.post.id, question: quiz.question, answer: answer.value, quiz_token: quiz.quiz_token,
        ...(quiz.section ? { section_index: quiz.section.index } : {}) }) });
      result.replaceChildren(el("div", { className: "guide-verdict", role: "status" },
        label(`AI 판단 · ${VERDICT[data.verdict]}`), markdownBlock(data.feedback_html),
        el("p", { className: "meta" }, "근거 Notebook: ", noteLink(data.post.id, data.post.title))));
      await onJudged(data.verdict, data.created_at);
    } catch (err) {
      status.textContent = err.message; // 입력한 답은 그대로 둔다
      if (err.status === 409) onConflict();
    } finally {
      busy = false;
      setLoading(submit, false);
    }
  });
  // 화면이 바뀌면 이 노드들이 떨어져 나가므로 늦은 응답이 새 화면을 덮어쓰지 않는다.
  // opts.compact(개념 상세): 안내 문구 없이 'AI 퀴즈' 제목과 오른쪽 구간 표시를 한 줄에 둔다. 가이드 메인은 기존 그대로.
  const intro = opts.compact
    ? [el("div", { className: "guide-quiz-head" }, el("p", { className: "guide-quiz-title", textContent: "AI 퀴즈" }),
        quiz.section ? el("span", { className: "guide-quiz-section", textContent:
          `구간 ${quiz.section.index + 1}/${quiz.section.total} · ${quiz.section.title}` }) : null)]
    : [label("퀴즈 · AI가 이 Notebook에서 만든 질문"),
      quiz.section ? el("p", { className: "meta", textContent:
        `구간 ${quiz.section.index + 1}/${quiz.section.total} · ${quiz.section.title} · 이 질문에 대한 판단만 기록됩니다.` }) : null];
  box.replaceChildren(...[...intro,
    questionText(quiz), form, result].filter(Boolean));
  answer.focus();
  return answer;
}

export function showQuizSession(box, session, onJudged, onConflict, opts = {}) {
  if (!session.questions) {
    showQuiz(box, session, onJudged, onConflict, opts);
    return;
  }
  const progress = el("p", { className: "meta guide-quiz-progress", role: "status", textContent: `이번 세션 확인 0/${session.questions.length}개` });
  const done = new Set();
  const answers = [];
  // opts.compact(개념 상세): 판단까지 받은 질문 블록은 숨기고(결과는 질문별 확인 기록) 남은 질문이나 완료 안내로 포커스를 옮긴다.
  // 실패·409는 onJudged가 불리지 않아 블록과 답이 그대로 남는다. 가이드 메인은 기존 그대로.
  const finish = (part) => {
    part.hidden = true;
    const next = items.findIndex((p) => !p.hidden);
    if (next >= 0) { answers[next].focus(); return; }
    const message = el("p", { className: "meta guide-quiz-done", tabIndex: -1,
      textContent: "모든 질문을 제출했습니다. 결과는 질문별 확인 기록에서 볼 수 있습니다." });
    box.append(message);
    message.focus();
  };
  const items = session.questions.map((q) => {
    const panel = el("section", { className: "guide-quiz-part" });
    answers.push(showQuiz(panel, { ...q, post: session.post }, async (verdict, at) => {
      done.add(q.section.index);
      progress.textContent = opts.compact ? `이번 세션 확인 ${done.size}/${session.questions.length}개`
        : `이번 세션 확인 ${done.size}/${session.questions.length}개 · 나머지 구간은 아직 확인하지 않았습니다.`;
      if (opts.compact) finish(panel); // 재조회를 기다리기 전에 옮겨 제출 버튼이 사라져도 포커스가 body로 빠지지 않게 한다
      await onJudged(verdict, at);
    }, onConflict, opts));
    return panel;
  });
  box.replaceChildren(
    el("p", { className: "meta", textContent:
      `이번 세션 ${items.length}개 구간의 세부 질문입니다. 어느 질문부터 풀어도 됩니다. 건너뛴 구간은 퀴즈 다시 받기로 돌아올 수 있습니다. 한 문제로 Notebook 전체를 판정하지 않습니다.` }),
    progress, ...items);
  // 각 질문은 독립 폼이다. 마지막에 첫 입력으로 포커스를 돌려 키보드 시작점을 일정하게 한다.
  answers[0].focus();
}
