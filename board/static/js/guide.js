// 학습 가이드: 상태는 마지막 퀴즈 질문에 대한 판단이고, 학습 점수(100점, 구간 점수 평균)는 따로 보인다.
// 서버의 학습 우선순위(점수 낮은 순)를 그대로 사용해 다음 행동과 상태 근거를 보여 준다.
import { api } from "./api.js";
import { app, el, setLoading } from "./dom.js";
import { scoreColor, svgEl, validLinks } from "./graph.js";
import { fitScale, layoutGraph, placeLabels } from "./graph_layout.js";
import { renderMath } from "./math.js";
import { markdownBlock } from "./posts.js";
import { GOALS } from "./settings.js";
import { isCurrent } from "./view.js";

export const GOAL_LABELS = Object.fromEntries(GOALS);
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
const GUIDE_PREVIEW_COUNT = 5;
const DOT_SIZES = [15, 12, 9, 8, 7]; // 2026-12-16: 홈 8px 기준으로 절반(이전 30/24/18/16/14), 순위 강조 비율은 유지
// 추천 노드 레이블 상자(px): 폭은 JS가 캡션에 직접 넣고, 높이는 12px·줄 높이 1.5의 두 줄(말줄임), 점과의 간격 6px.
const LABEL = { height: 36, gap: 6 };
const ORDER_BOX = { width: 100, height: 30 }; // 왼쪽 아래 '복습 추천 순' 표시 자리: 레이블이 덮지 않게 비운다
const HERO_INTERESTS = 3; // 히어로 제목에 이름을 다 보이는 관심사 수(위임 결정). 넘으면 '외 N'

export const noteLink = (id, title) => el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: title });
export const conceptHref = (id) => `#/assistant/concepts/${encodeURIComponent(id)}`;
export const settingsLink = (text) => el("a", { href: "#/settings", textContent: text });
export const label = (text) => el("p", { className: "assistant-label", textContent: text });
export const alert = (message) => el("p", { className: "error", role: "alert", textContent: message });
export const goalLine = (goal) => (goal
  ? el("p", { className: "meta guide-goal-line" }, `학습 목적: ${GOAL_LABELS[goal]} · `, settingsLink("설정에서 변경"))
  : el("p", { className: "meta guide-goal-line" }, "학습 목적이 설정되지 않았습니다. ", settingsLink("설정에서 목적 고르기")));
const goalControl = (goal) => el("a", { className: "guide-goal-control", href: "#/settings",
  textContent: goal ? `학습 목적 · ${GOAL_LABELS[goal]} ↗` : "학습 목적 설정하기 ↗" });

function statusOverview(notes) {
  // 노트 학습 점수의 산술 평균을 온도로 보인다. 노트가 없으면 평균을 만들지 않는다(0·50으로 채우지 않음).
  const avg = notes.length ? average(notes) : null;
  const ring = el("div", { className: "guide-share-ring" },
    el("strong", { textContent: avg === null ? "—" : scoreText(avg) }),
    el("span", { textContent: "평균 학습 온도" }));
  ring.setAttribute("role", "img");
  ring.setAttribute("aria-label", avg === null ? "노트 0개, 학습 점수 평균 없음"
    : `노트 ${notes.length}개의 학습 점수 평균 ${scoreText(avg)}(100점 만점, 낮을수록 붉고 높을수록 푸름)`);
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
      el("span", { className: "meta", textContent: `노트 ${notes.length}개` })),
    el("div", { className: "guide-status-visual" }, ring, scale),
    el("p", { className: "meta guide-temp-note", textContent: "온도는 노트 학습 점수(0~100) 평균입니다. 실제 온도가 아닙니다." }));
}

function nextStudy(notes) {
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
    label("다음 학습"),
    el("div", { className: "guide-next-title" }, tempMark(next.score),
      el("h2", { textContent: next.title })),
    el("p", { className: "guide-next-state", textContent: `${STATUS[next.status]}${next.updated_after_check ? ` · ${EDITED}` : ""} · 학습 점수 ${scoreText(next.score)}` }),
    el("p", { className: "guide-next-guidance", textContent: guidance }),
    el("a", { className: "guide-next-link", href: conceptHref(next.id), textContent: "개념 열기 →" }));
}

function noteList(notes, linkData, token) {
  const preview = notes.slice(0, GUIDE_PREVIEW_COUNT);
  const hidden = notes.slice(GUIDE_PREVIEW_COUNT);
  const visible = new Set(preview.map((note) => note.id));
  const links = (linkData?.links ?? []).filter((link) => visible.has(link.source) && visible.has(link.target));
  // 가이드는 연결 기준값보다 낮은 바닥(0.6)으로 당기는 힘을 정한다: 점수 순 거리는 그대로 두되 차이를 줄여
  // 서로 연결된 세 노트가 일직선이 아니라 삼각형으로 읽히게 한다(홈은 기준값 그대로).
  // shortcut: 실제 5개 노트(0.8682·0.8294·0.7752)로 고른 값, 노트 30개 이후 재평가.
  const { positions } = layoutGraph(preview.map((note) => note.id), links, Math.min(linkData?.min_score ?? 1, 0.6));
  const items = preview.map((note, index) => {
    const size = DOT_SIZES[index]; // 서버 학습 우선순위의 강조(점 크기는 점수 값을 나타내지 않는다).
    const link = el("a", { className: `node guide-map-node status-${note.status}${note.updated_after_check ? " is-edited" : ""}`,
      href: conceptHref(note.id) },
      el("span", { className: "dot", "aria-hidden": "true" }),
      el("span", { className: "guide-node-caption" }, el("span", { className: "label", textContent: note.title }),
        el("span", { className: "guide-node-score", textContent: scoreText(note.score) })));
    // 상태 글자는 캡션에 쓰지 않는다: 점 색·범례와 읽기 이름(aria-label)으로 전한다. 제목 한 줄(말줄임, 전체는 title) + 점수 한 줄.
    link.title = note.title;
    link.setAttribute("aria-label", `${index + 1}번째 추천, ${note.title}, ${STATUS[note.status]}${note.updated_after_check ? `, ${EDITED}` : ""}, 학습 점수 ${scoreText(note.score)}`);
    link.style.setProperty("--guide-dot-size", `${size}px`);
    link.style.setProperty("--guide-temp", scoreColor(note.score)); // 행성 온도 = 그 노트 학습 점수
    return { id: note.id, size, link, caption: link.children[1], item: el("li", {}, link) };
  });
  const map = el("ol", { className: "graph-area guide-focus-map" }, ...items.map((entry) => entry.item));
  map.setAttribute("aria-label", `학습 점수 낮은 순 상위 ${preview.length}개`);
  const lineEls = links.map(({ source, target, score }) => {
    const strength = Math.max(0, Math.min(1, (score - (linkData?.min_score ?? 0)) / Math.max(0.001, 1 - (linkData?.min_score ?? 0))));
    // 가이드는 발광하는 큰 점 사이의 짧은 선이라 홈(0.30~0.60)보다 진하게 둔다.
    return { source, target, line: svgEl("line", { "stroke-opacity": (0.55 + 0.3 * strength).toFixed(2) }) };
  });
  const canvas = el("div", { className: "guide-map-canvas" },
    lineEls.length ? svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" }, ...lineEls.map((edge) => edge.line)) : null,
    map,
    el("span", { className: "guide-map-order", textContent: "점수 낮은 순" }));
  const list = el("ol", { className: "guide-note-list" }, ...hidden.map((note, index) =>
    el("li", { className: `guide-note-row status-${note.status}` },
      el("span", { className: "guide-note-rank", textContent: String(index + GUIDE_PREVIEW_COUNT + 1).padStart(2, "0") }),
      tempMark(note.score),
      el("div", { className: "guide-note-main" },
        el("a", { href: conceptHref(note.id), textContent: note.title }),
        el("span", { className: "guide-note-meta", textContent: `${STATUS[note.status]}${note.updated_after_check ? ` · ${EDITED}` : ""} · 학습 점수 ${scoreText(note.score)}` })),
      el("span", { className: "guide-note-arrow", "aria-hidden": "true", textContent: "↗" }))));
  const section = el("section", { className: "guide-notes" },
    el("div", { className: "guide-section-heading" }, el("h2", { textContent: "이번에 볼 노트" })),
    notes.length ? canvas : el("p", { className: "meta", textContent: "아직 노트가 없습니다." }),
    hidden.length ? el("details", { className: "guide-more-notes" },
      el("summary", { textContent: `나머지 ${hidden.length}개 노트 보기` }), list) : null);
  // 배율을 바꿔 가며 모든 레이블이 서로·점과 겹치지 않는 배치를 찾고, 없으면 칸 배치로 바꾼다.
  function arrange(rect, label) {
    const area = { width: rect.width, height: rect.height };
    const order = [{ left: 0, top: rect.height - ORDER_BOX.height, right: ORDER_BOX.width, bottom: rect.height }];
    // 회전(15° 간격)과 배율 후보 중 레이블을 모두 놓을 수 있는 가장 큰 그림을 고른다. 회전·같은 배율은 거리·각도를
    // 바꾸지 않아 관련성 거리 의미와 삼각형 모양이 그대로다. 칸 배치(관계 없음)는 정말 놓을 수 없을 때만 쓴다.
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
    // 칸 배치: 한 줄에 레이블 폭만큼씩, 레이블은 점 아래. 5개면 데스크톱·모바일 폭에서 두세 줄로 들어간다.
    // shortcut: 영역이 약 230px보다 좁으면 칸 배치도 겹칠 수 있다, 그런 폭을 지원하게 되면 캔버스 높이를 늘린다.
    const cols = Math.max(1, Math.floor((rect.width - 16) / (label.width + 12)));
    const rowH = (rect.height - ORDER_BOX.height) / Math.ceil(items.length / cols);
    const points = items.map(({ size }, i) => ({ x: (rect.width / cols) * (i % cols + 0.5),
      y: rowH * Math.floor(i / cols) + size / 2 + 8, r: size / 2 }));
    return { points, placed: placeLabels(points, label, area, order) ?? points.map(() => ({ side: "below" })) };
  }
  function draw() {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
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
  function start() {
    draw();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => (isCurrent(token) ? draw() : observer.disconnect()));
      observer.observe(canvas);
    }
  }
  return { section, start };
}

// 히어로 제목 = 관심사 이름. 프로필을 못 읽으면(null) 일반 제목, 관심사가 없으면 설정을 권한다.
function heroTitle(profile) {
  if (!profile) return [el("h1", { textContent: "학습 가이드" })];
  const names = profile.interests.map((i) => i.name);
  if (!names.length) return [el("h1", { textContent: "관심사를 정해 주세요" }),
    el("a", { className: "guide-goal-control guide-interest-control", href: "#/settings", textContent: "관심사 설정하기 ↗" })];
  const full = names.join(" · ");
  return [el("h1", { title: full, textContent: names.length > HERO_INTERESTS
    ? `${names.slice(0, HERO_INTERESTS).join(" · ")} 외 ${names.length - HERO_INTERESTS}` : full })];
}

export async function renderGuide(token) {
  const statusRequest = api("/api/study/status");
  const linksRequest = api("/api/graph/links").then(validLinks).catch(() => null);
  const profileRequest = api("/api/study/profile").catch(() => null);
  const data = await statusRequest;
  const linkData = await linksRequest;
  const profile = await profileRequest;
  if (!isCurrent(token)) return;
  const graph = noteList(data.notes, linkData, token);
  const direction = el("section", { className: "guide-section guide-direction" },
    el("div", { className: "guide-section-heading" }, el("h2", { textContent: "관심사별 학습 방향" }),
      settingsLink("관심사 설정 →")));
  app.replaceChildren(el("div", { className: "guide-stage" },
    el("div", { className: "guide-overview" },
      el("div", { className: "guide-hero" },
        el("p", { className: "guide-eyebrow", textContent: "STUDY GUIDE / YOUR NOTES" }),
        ...heroTitle(profile),
        goalControl(data.goal)),
      statusOverview(data.notes),
      graph.section,
      nextStudy(data.notes)),
    direction));
  graph.start();
  await loadDirection(direction);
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

// 관심사별 학습 방향: 관심사마다 카드 하나. 매칭(직접 일치 → embedding 유사 일치 → 없음)은 서버가 정하고,
// 화면은 용어 칩·다음에 볼 노트·접힌 매칭 노트와, 카드 안 따로 구분한 AI 제안(링크 없는 평문)으로 나눠 보인다. 실패해도 그래프는 그대로다.
const MATCH_BY = { tag: "태그 일치", title: "제목 포함" };
const TERM = { direct: ["●", "직접 일치"], similar: ["◐", "유사 일치"], none: ["○", "노트 없음"] };
const reason = (n) => n.match.map((m) => (m.by === "similar" ? `유사 일치: ${m.term} ≈ ${m.matched}` : `${MATCH_BY[m.by]}: ${m.term}`)).join(", ");
const srOnly = (text) => el("span", { className: "sr-only", textContent: text });
const hidden = (node) => { node.setAttribute("aria-hidden", "true"); return node; };
const noteRow = (n, extra = null) => el("li", {}, n.score == null ? null : tempMark(n.score),
  el("a", { href: conceptHref(n.id), title: n.title, textContent: n.title }), srOnly(`, ${STATUS[n.status]}${n.score == null ? "" : ", 학습 점수"}`),
  n.score == null ? null : el("span", { className: "guide-note-score", textContent: scoreText(n.score) }),
  n.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null, extra);

function termChip(interest, term) {
  const hits = interest.notes.flatMap((n) => n.match.filter((m) => m.term === term));
  const similar = [...new Set(hits.filter((m) => m.by === "similar").map((m) => m.matched))];
  const state = interest.uncovered_terms.includes(term) ? "none" : hits.some((m) => m.by !== "similar") ? "direct" : "similar";
  const [glyph, name] = TERM[state];
  const words = similar.join(", ");
  return el("li", { className: `guide-term is-${state}`, title: state === "similar" ? `유사: ${words}` : name },
    hidden(el("span", { className: "guide-term-mark", textContent: glyph })), term,
    srOnly(state === "similar" ? `, ${name}: ${words}` : `, ${name}`));
}

function interestCard(i, topics) {
  // 관심사 노트 학습 점수 평균(온도). 매칭 노트가 없으면 평균을 만들지 않는다.
  const scored = i.notes.filter((n) => n.score != null);
  const avg = scored.length ? average(scored) : null;
  const counts = el("span", { className: "interest-card-status" }, ...(avg === null ? [] : [tempMark(avg), `평균 ${scoreText(avg)}`]));
  counts.setAttribute("role", "img");
  counts.setAttribute("aria-label", avg === null ? "매칭 노트 없음, 평균 없음" : `노트 ${scored.length}개 학습 점수 평균 ${scoreText(avg)}`);
  const terms = el("ul", { className: "guide-terms" }, ...i.terms.map((t) => termChip(i, t)));
  terms.setAttribute("aria-label", `${i.name} 용어`);
  return el("article", { className: "interest-card" },
    el("div", { className: "interest-card-head" },
      el("h3", { textContent: i.name }), el("span", { className: "meta", textContent: `노트 ${i.notes.length}개` }), counts),
    terms,
    el("div", { className: "interest-next" }, label("다음에 볼 노트"),
      i.review.length ? el("ol", { className: "interest-note-list" }, ...i.review.map((n) => noteRow(n)))
        : el("p", { className: "meta", textContent: "매칭된 노트 없음" })),
    // AI 제안은 노트 밖 주제라 링크를 붙이지 않고, 이유는 펼침(details)과 툴팁으로만 보인다.
    topics.length ? el("div", { className: "interest-card-ai" }, label("AI 제안 · 노트 내용 아님"),
      el("div", { className: "guide-ai-topics" }, ...topics.map((t) => el("details", { className: "guide-ai-topic" },
        el("summary", { title: t.reason, textContent: t.topic }), el("p", { textContent: t.reason }))))) : null,
    i.notes.length ? el("details", { className: "interest-matched-details" },
      el("summary", { textContent: `매칭된 노트 ${i.notes.length}개` }),
      el("ul", { className: "interest-matched" }, ...i.notes.map((n) =>
        noteRow(n, el("span", { className: "meta interest-match", textContent: reason(n) }))))) : null);
}

async function loadDirection(box) {
  const loading = el("p", { className: "meta", textContent: "관심사별 방향을 정리하는 중입니다…" });
  box.append(loading);
  let data;
  try {
    data = await api("/api/study/direction");
  } catch (err) {
    loading.replaceWith(el("p", { className: "meta", role: "status", textContent: err.message }));
    return;
  }
  if (!data.interests.length) {
    loading.replaceWith(el("p", { className: "meta" }, settingsLink("학습 설정에서 관심사를 직접 작성하세요"),
      ". 관심사마다 노트·확인 상태·다음에 볼 노트를 카드로 보여 줍니다."));
    return;
  }
  loading.replaceWith(el("div", { className: "interest-cards" },
    ...data.interests.map((i) => interestCard(i, data.new_topics.filter((t) => t.interest === i.name)))));
  for (const message of [data.similar_error, data.topics_error]) {
    if (message) box.append(el("p", { className: "meta guide-direction-status", role: "status", textContent: message }));
  }
  box.append(el("p", { className: "meta guide-direction-note", textContent:
    `● 직접 일치(태그·제목) · ◐ 유사 일치(AI embedding, 태그·제목) · ○ 노트 없음(두 기준 모두 못 찾음, 이해 판정 아님) · 점 색은 학습 점수 온도(낮음 붉음 → 높음 푸름, 실제 온도 아님) · 관심사 밖 노트 ${data.unmatched_count}개` }));
}
