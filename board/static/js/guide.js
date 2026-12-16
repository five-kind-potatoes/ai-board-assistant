// 학습 가이드: 상태는 마지막 퀴즈 질문에 대한 판단이고, 학습 점수(100점, 구간 점수 평균)는 따로 보인다.
// 서버의 학습 우선순위(점수 낮은 순)를 그대로 사용해 다음 행동과 상태 근거를 보여 준다.
import { api } from "./api.js";
import { app, el, setLoading } from "./dom.js";
import { scoreColor, svgEl, validLinks } from "./graph.js";
import { fitScale, layoutGraph, placeLabels } from "./graph_layout.js";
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
const DOT_SIZES = [15, 12, 9, 8, 7]; // 2026-12-16: 홈 8px 기준으로 절반(이전 30/24/18/16/14), 순위 강조 비율은 유지
// 가이드 그래프 노드 레이블 상자(px): 폭은 JS가 캡션에 직접 넣고, 높이는 두 줄(말줄임), 점과의 간격 6px.
const LABEL = { height: 36, gap: 6 };
const ORDER_BOX = { width: 100, height: 30 }; // 왼쪽 아래 '점수 낮은 순' 표시 자리: 레이블이 덮지 않게 비운다

export const noteLink = (id, title) => el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: title });
export const conceptHref = (id) => `#/assistant/concepts/${encodeURIComponent(id)}`;
export const label = (text) => el("p", { className: "assistant-label", textContent: text });
export const alert = (message) => el("p", { className: "error", role: "alert", textContent: message });

// 상태 요약·다음 학습의 범위(2026-12-16 사용자 요청): 지금 열린 그래프 범위. name은 화면 표기, notes는 읽기 이름의 '…노트 N개' 앞말.
const ALL_SCOPE = { name: "전체 노트", notes: "전체 노트" };
const scopeOf = (category) => (!category || category.id === "all" ? ALL_SCOPE
  : category.id === "untagged" ? { name: "태그 없음", notes: "태그 없는 노트" }
    : { name: `${category.label} 태그`, notes: `${category.label} 태그 노트` });

function statusOverview(notes, scope = ALL_SCOPE) {
  // 노트 학습 점수의 산술 평균을 온도로 보인다. 노트가 없으면 평균을 만들지 않는다(0·50으로 채우지 않음).
  const avg = notes.length ? average(notes) : null;
  const ring = el("div", { className: "guide-share-ring" },
    el("strong", { textContent: avg === null ? "—" : scoreText(avg) }),
    el("span", { textContent: "평균 학습 온도" }));
  ring.setAttribute("role", "img");
  ring.setAttribute("aria-label", avg === null ? "노트 0개, 학습 점수 평균 없음"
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
      el("span", { className: "meta", textContent: `${scope.name} · 노트 ${notes.length}개` })),
    el("div", { className: "guide-status-visual" }, ring, scale),
    el("p", { className: "meta guide-temp-note", textContent: "온도는 노트 학습 점수(0~100) 평균입니다. 실제 온도가 아닙니다." }));
}

function nextStudy(notes, scope = ALL_SCOPE) {
  const next = notes[0]; // 서버 학습 우선순위(점수 낮은 순) 첫 노트
  if (!next) return el("section", { className: "guide-next is-compact" },
    label("다음 학습"), el("h2", { textContent: "첫 노트부터 시작하세요" }),
    el("p", { className: "meta", textContent: "노트를 작성하면 이곳에 다음 학습 항목을 제안합니다." }),
    el("a", { className: "guide-next-link", href: "#/new", textContent: "노트 작성하기 →" }));
  const guidance = next.status === "review"
    ? "노트를 다시 읽고, 기억나는 내용을 먼저 설명한 뒤 퀴즈로 확인해 보세요."
    : next.status === "unchecked"
      ? "노트를 덮고 핵심을 떠올려 본 뒤 퀴즈로 확인해 보세요."
      : "이미 확인한 노트입니다. 시간을 두고 다시 떠올려 보세요.";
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
    aria: `${tag} 태그` }));
  list.sort((a, b) => a.score - b.score || b.members.length - a.members.length || a.label.localeCompare(b.label));
  const untagged = notes.filter((n) => !n.tags.length);
  if (untagged.length) list.push({ id: "untagged", label: "태그 없음", members: untagged, score: average(untagged), aria: "태그 없음" });
  const links = [...pairs].map((p) => { const [a, b] = JSON.parse(p); return { source: tagId(a), target: tagId(b) }; });
  return { categories: list, links };
}

const GRID_ROW = 66; // 칸 배치 한 줄 높이: 가장 큰 점 15px + 위 여백 8px + 간격 6px + 레이블 두 줄 36px
// 노트 그래프 칸 배치(2026-12-16 사용자 요청): 균일 격자로 보이지 않게 칸마다 노드별 결정적 오프셋을 준다.
// 줄 높이에 세로 여유 14px을 더하고, 오프셋은 칸 폭·줄 높이의 비율. 겹치면 진폭을 줄이고 끝내 0(기존 격자)으로 돌아간다.
const NOTE_GRID_ROW = GRID_ROW + 14;
const JITTER = { x: 0.16, y: 0.16 };
const JITTER_STEPS = [1, 0.75, 0.5, 0.25, 0];
// 노드 id로 정한 −1..1 값(FNV-1a): 같은 노트는 다시 그리거나 크기가 바뀌어도 같은 방향으로 어긋난다(난수 없음).
function stableUnit(text) {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 0x01000193);
  return ((h >>> 0) / 0xffffffff) * 2 - 1;
}
const hitBox = ({ x, y, r }) => ({ left: x - 1.25 * r, top: y - 1.25 * r, right: x + 1.25 * r, bottom: y + 1.25 * r });
const boxesOverlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

// 학습 가이드 그래프: 처음에는 태그 범주 그래프, 태그를 누르면 같은 영역이 그 범주의 노트 그래프로 바뀐다(뒤로가기로 복귀).
// 노트 그래프의 선은 홈과 같은 내용 유사도 연결 중 범주 안 노트끼리만. 범주 노트 수는 자르지 않는다.
function guideGraph(notes, linkData, token, onScope = () => {}) {
  // 이전 서버(tags 없는 상태 응답)면 범주를 만들 수 없다: 서버 업데이트를 알리고 전체 노트 그래프를 보인다.
  const stale = notes.some((n) => !Array.isArray(n.tags));
  const { categories, links: tagLinks } = stale ? { categories: [], links: [] } : tagCategories(notes);
  const heading = el("h2", { id: "guide-graph-title" });
  const back = el("button", { type: "button", className: "guide-graph-back", textContent: "← 태그 그래프", hidden: true });
  const hint = el("p", { className: "meta guide-graph-hint" });
  const map = el("ol", { className: "graph-area guide-focus-map" });
  const svg = svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" });
  const canvas = el("div", { className: "guide-map-canvas" }, svg, map,
    el("span", { className: "guide-map-order", textContent: "점수 낮은 순" }));
  let items = [], lineEls = [], positions = new Map(), current = null, gridMode = false;

  const caption = (text, score) => el("span", { className: "guide-node-caption" }, el("span", { className: "label", textContent: text }),
    el("span", { className: "guide-node-score", textContent: scoreText(score) }));
  const sized = (node, index, score) => {
    const size = DOT_SIZES[Math.min(index, DOT_SIZES.length - 1)]; // 학습 우선순위 강조(점 크기는 점수 값을 나타내지 않는다)
    node.style.setProperty("--guide-dot-size", `${size}px`);
    node.style.setProperty("--guide-temp", scoreColor(score)); // 행성 온도 = 학습 점수(태그는 평균)
    return size;
  };
  const tagNode = (c, index) => {
    const node = el("button", { type: "button", className: "node guide-map-node guide-tag-node", title: c.label },
      el("span", { className: "dot", "aria-hidden": "true" }), caption(c.label, c.score));
    node.setAttribute("aria-label", `${c.aria}, 노트 ${c.members.length}개, 평균 학습 점수 ${scoreText(c.score)}`);
    node.addEventListener("click", () => show(c));
    return { id: c.id, size: sized(node, index, c.score), link: node };
  };
  const noteNode = (note, index) => {
    const node = el("a", { className: `node guide-map-node status-${note.status}${note.updated_after_check ? " is-edited" : ""}`,
      href: conceptHref(note.id), title: note.title }, el("span", { className: "dot", "aria-hidden": "true" }), caption(note.title, note.score));
    // 상태 글자는 캡션에 쓰지 않는다: 읽기 이름(aria-label)으로 전한다.
    node.setAttribute("aria-label", `${note.title}, ${STATUS[note.status]}${note.updated_after_check ? `, ${EDITED}` : ""}, 학습 점수 ${scoreText(note.score)}`);
    return { id: note.id, size: sized(node, index, note.score), link: node };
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
      items = members.map(noteNode);
    } else {
      links = tagLinks.map((l) => ({ ...l, score: 1 }));
      minScore = 0;
      items = categories.map(tagNode);
    }
    // 가이드는 연결 기준값보다 낮은 바닥(0.6)으로 당기는 힘을 정한다: 점수 순 거리는 그대로 두되 차이를 줄여
    // 서로 연결된 세 노트가 일직선이 아니라 삼각형으로 읽히게 한다(홈은 기준값 그대로).
    // 범주 안 노트 연결의 거리 계산은 기존 가이드 그래프 값을 유지한다. 노트가 많아지면 재평가한다.
    ({ positions } = layoutGraph(items.map((i) => i.id), links, category ? Math.min(minScore || 1, 0.6) : minScore));
    lineEls = links.map(({ source, target, score }) => {
      const strength = category ? Math.max(0, Math.min(1, (score - minScore) / Math.max(0.001, 1 - minScore))) : 0.5;
      // 가이드는 발광하는 큰 점 사이의 짧은 선이라 홈(0.30~0.60)보다 진하게 둔다.
      return { source, target, line: svgEl("line", { "stroke-opacity": (0.55 + 0.3 * strength).toFixed(2) }) };
    });
    svg.replaceChildren(...lineEls.map((e) => e.line));
    map.replaceChildren(...items.map((entry) => el("li", {}, entry.link)));
    items.forEach((entry, i) => { entry.item = map.children[i]; entry.caption = entry.link.children[1]; });
    map.className = `graph-area guide-focus-map${category ? "" : " is-tags"}`;
    map.setAttribute("aria-label", category ? `${category.label} 노트 ${members.length}개, 학습 점수 낮은 순`
      : `태그 ${categories.length}개, 평균 학습 점수 낮은 순`);
    heading.textContent = category ? `${category.label} · 노트 ${members.length}개` : "태그별 노트";
    hint.textContent = category
      ? "점: 노트(학습 점수 온도) · 선: AI 추천 연결(내용 유사도), 이 범주 안 노트끼리만 · 점을 누르면 개념 상세"
      : "점: 태그(속한 노트 학습 점수 평균 온도) · 선: 같은 노트에 함께 붙은 태그 · 태그를 누르면 그 노트들을 봅니다";
    back.hidden = !category || stale;
    canvas.style.minHeight = "";
    gridMode = false;
    onScope(category); // 상태 요약·다음 학습을 이 범위로 바꾼다(태그 범주 그래프 = 전체)
    draw();
    if (category && !stale) back.focus();
    else if (from) items.find((entry) => entry.id === from.id)?.link.focus();
  }
  back.addEventListener("click", () => show(null));

  // 배율을 바꿔 가며 모든 레이블이 서로·점과 겹치지 않는 배치를 찾고, 없으면 칸 배치로 바꾼다.
  function arrange(rect, label) {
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
    const notesView = current !== null; // 노트 그래프에서만 칸 안 오프셋(태그 범주 그래프 칸 배치는 그대로)
    const cols = Math.max(1, Math.floor((rect.width - 16) / (label.width + 12)));
    const rows = Math.ceil(items.length / cols);
    const need = rows * (notesView ? NOTE_GRID_ROW : GRID_ROW) + ORDER_BOX.height;
    if (need > rect.height) canvas.style.minHeight = `${need}px`; // 크기가 바뀌면 ResizeObserver가 다시 그린다
    const height = Math.max(rect.height, need);
    const rowH = (height - ORDER_BOX.height) / rows, colW = rect.width / cols;
    const gridArea = { width: rect.width, height };
    const corner = [{ ...order[0], top: height - ORDER_BOX.height, bottom: height }];
    const grid = (amp) => items.map(({ id, size }, i) => {
      const r = size / 2, margin = 1.25 * r;
      const x = colW * (i % cols + 0.5) + amp * JITTER.x * colW * stableUnit(`${id}:x`);
      const y = rowH * Math.floor(i / cols) + r + 8 + amp * JITTER.y * rowH * (stableUnit(`${id}:y`) + 1) / 2;
      return { x: Math.max(margin, Math.min(rect.width - margin, x)), y: Math.max(margin, Math.min(height - margin, y)), r };
    });
    // 점끼리(호버 확대 포함) 겹치지 않고 모든 레이블을 놓을 수 있는 가장 큰 진폭을 쓴다.
    for (const amp of notesView ? JITTER_STEPS : [0]) {
      const points = grid(amp);
      if (points.some((p, i) => points.some((q, j) => j > i && boxesOverlap(hitBox(p), hitBox(q))))) continue;
      const placed = placeLabels(points, label, gridArea, corner);
      if (placed) return { points, placed };
    }
    const points = grid(0);
    return { points, placed: points.map(() => ({ side: "below" })) };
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
  heading.textContent = "태그별 노트";
  const section = el("section", { className: "guide-notes" },
    el("div", { className: "guide-section-heading" }, heading, back),
    stale ? el("p", { className: "meta", role: "status", textContent:
      "서버가 이전 버전이라 노트 태그를 받지 못했습니다. 서버를 다시 시작(업데이트)한 뒤 새로고침해 주세요. 지금은 전체 노트를 보입니다." }) : null,
    notes.length ? hint : null,
    notes.length ? canvas : el("p", { className: "meta", textContent: "아직 노트가 없습니다." }));
  section.setAttribute("aria-labelledby", heading.id);
  function start() {
    if (notes.length) show(stale ? { id: "all", label: "전체 노트", members: notes } : null);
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
        el("p", { className: "meta" }, "근거 노트: ", noteLink(data.post.id, data.post.title))));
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
    : [label("퀴즈 · AI가 이 노트에서 만든 질문"),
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
      `이번 세션 ${items.length}개 구간의 세부 질문입니다. 어느 질문부터 풀어도 됩니다. 건너뛴 구간은 퀴즈 다시 받기로 돌아올 수 있습니다. 한 문제로 노트 전체를 판정하지 않습니다.` }),
    progress, ...items);
  // 각 질문은 독립 폼이다. 마지막에 첫 입력으로 포커스를 돌려 키보드 시작점을 일정하게 한다.
  answers[0].focus();
}
