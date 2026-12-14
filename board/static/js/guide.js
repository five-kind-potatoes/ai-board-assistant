// 학습 가이드(#/assistant): 목적 표시(변경은 #/settings), 이해도 그래프(홈과 같은 연결·배치, 확대·이동, 노드 = 개념 상세 링크),
// 관심사 기준 전체 방향(결정적 분석과 AI 새 주제를 나눔), 보조 영역의 과제 RAG 질문(/api/study/ask). 상태 판단과 순서는 서버가 정한다. 퀴즈는 개념 상세(concept.js)에서 한다.
import { api } from "./api.js";
import { app, el, formValues } from "./dom.js";
import { validLinks } from "./graph.js";
import { NODE_BOX, ZOOM_MAX, ZOOM_MIN, fitScale, layoutGraph, revealOffset, zoomBy } from "./graph_layout.js";
import { renderMath } from "./math.js";
import { markdownBlock } from "./posts.js";
import { GOALS } from "./settings.js";
import { isCurrent } from "./view.js";

export const GOAL_LABELS = Object.fromEntries(GOALS);
export const STATUS = { unchecked: "미확인", checked: "최근 퀴즈 이해함", review: "다시 볼 것" };
export const VERDICT = { understood: "이해함", partial: "부분 이해", not_yet: "아직 아님" };
export const EDITED = "확인 후 수정됨";
const AI_LABEL = "AI 추론 · 노트 내용 아님";
const SVG_NS = "http://www.w3.org/2000/svg";
const ZOOM_STEP = 1.25;

export const noteLink = (id, title) => el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: title });
export const conceptHref = (id) => `#/assistant/concepts/${encodeURIComponent(id)}`;
export const settingsLink = (text) => el("a", { href: "#/settings", textContent: text });
export const label = (text) => el("p", { className: "assistant-label", textContent: text });
export const alert = (message) => el("p", { className: "error", role: "alert", textContent: message });
export const goalLine = (goal) => (goal
  ? el("p", { className: "meta guide-goal-line" }, `학습 목적: ${GOAL_LABELS[goal]} · `, settingsLink("설정에서 변경"))
  : el("p", { className: "meta guide-goal-line" }, "학습 목적이 설정되지 않았습니다. ", settingsLink("설정에서 목적 고르기")));

// 같은 탭 세션 안에서만 기억하는 그래프 보기(배율·이동)와 개념 상세로 떠난 노드. 저장하지 않는다.
let memory = { zoom: 1, pan: { x: 0, y: 0 }, returnTo: null };

export async function renderGuide(token) {
  // 상태와 연결을 함께 받아 한 번만 배치한다. 연결을 못 받으면 홈처럼 선 없이 배치한다.
  const statusRequest = api("/api/study/status");
  const linksRequest = api("/api/graph/links").then(validLinks).catch(() => null);
  const data = await statusRequest;
  const linkData = await linksRequest;
  if (!isCurrent(token)) return;
  const goal = data.goal;
  const graph = conceptGraph(data.notes, linkData, token);
  const direction = el("section", { className: "guide-section guide-direction" }, el("h2", { textContent: "관심사별 전체 방향" }));
  app.replaceChildren(el("div", { className: "guide-stage" },
    el("div", { className: "guide-left" },
      el("h1", { textContent: "학습 가이드" }),
      el("p", { className: "meta assistant-intro",
        textContent: "작성 = 이해할 범위, 확인 = 마지막 퀴즈 질문 1개에 대한 AI 판단(노트 전체 숙달 아님), 방향 = AI 제안." }),
      goalLine(goal),
      direction,
      el("details", { className: "guide-section guide-ask-details" },
        el("summary", { textContent: "노트에 직접 질문하기 (RAG)" }), askForm())),
    graph.section));
  graph.start();
  await loadDirection(direction);
}

function conceptGraph(notes, linkData, token) {
  const counts = { review: 0, unchecked: 0, checked: 0 };
  for (const n of notes) counts[n.status] += 1;
  const shown = new Set(notes.map((n) => n.id));
  const links = (linkData?.links ?? []).filter((l) => shown.has(l.source) && shown.has(l.target));
  const { positions } = layoutGraph(notes.map((n) => n.id), links, linkData?.min_score ?? 1);
  let { zoom } = memory;
  const pan = { ...memory.pan };
  const items = notes.map((n) => {
    const name = [n.title, STATUS[n.status], n.updated_after_check ? EDITED : null].filter(Boolean).join(", ");
    const a = el("a", { href: conceptHref(n.id),
      className: `node understanding-node status-${n.status}${n.updated_after_check ? " is-edited" : ""}` },
      el("span", { className: "dot" }), el("span", { className: "label", textContent: n.title }),
      el("span", { className: "node-status", textContent: STATUS[n.status] }));
    a.setAttribute("aria-label", name);
    a.dataset.postId = n.id;
    return { id: n.id, a, li: el("li", {}, a) };
  });
  const list = el("ul", { className: "graph-area understanding-map" },
    ...(items.length ? items.map((i) => i.li)
      : [el("li", { className: "meta guide-graph-empty", textContent: "아직 노트가 없습니다. 노트를 작성하면 여기에 미확인으로 보입니다." })]));
  list.setAttribute("aria-label", `노트 ${notes.length}개, 복습 추천 순`);
  const lineEls = links.map(({ source, target, score }) => {
    const strength = Math.max(0, Math.min(1, (score - linkData.min_score) / (1 - linkData.min_score)));
    return { source, target, line: svgEl("line", { "stroke-opacity": (0.3 + 0.3 * strength).toFixed(2) }) };
  });
  // 그래프는 이 영역 안에서만 그린다(바깥 카드·헤더가 노드를 가리지 않게). 안내·버튼도 영역 밖에 둔다.
  const viewport = el("div", { className: "guide-graph" },
    lineEls.length ? svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" }, ...lineEls.map((l) => l.line)) : null,
    list);
  const screen = new Map();

  function draw() {
    const rect = viewport.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const scale = fitScale(positions, rect.width, rect.height) * zoom;
    // 배율 1 미만이면 레이블 상자가 겹칠 수 있어 점만 보인다(포커스·호버 노드는 레이블을 보인다, 접근성 이름은 그대로).
    viewport.className = `guide-graph${scale < 1 ? " is-compact" : ""}`;
    for (const { id, li } of items) {
      const p = positions.get(id);
      const at = { x: rect.width / 2 + pan.x + scale * p.x, y: rect.height / 2 + pan.y + scale * p.y };
      screen.set(id, at);
      li.style.left = `${at.x.toFixed(1)}px`;
      li.style.top = `${at.y.toFixed(1)}px`;
    }
    for (const { source, target, line } of lineEls) {
      const a = screen.get(source), b = screen.get(target);
      for (const [k, v] of [["x1", a.x], ["y1", a.y], ["x2", b.x], ["y2", b.y]]) line.setAttribute(k, v.toFixed(1));
    }
    memory = { ...memory, zoom, pan: { ...pan } };
  }
  const setZoom = (next) => {
    const z = Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, next));
    pan.x *= z / zoom; pan.y *= z / zoom; // 영역 가운데 기준으로 확대·축소
    zoom = z;
    draw();
  };
  const control = (name, text, action) => {
    const b = el("button", { type: "button", className: "guide-graph-control", textContent: text });
    b.setAttribute("aria-label", name);
    b.addEventListener("click", action);
    return b;
  };
  viewport.addEventListener("wheel", (e) => {
    e.preventDefault();
    setZoom(zoomBy(zoom, e.deltaY, e.ctrlKey));
  }, { passive: false });
  // 배경을 끌면 이동한다. 노드에서 시작한 끌기는 링크 클릭으로 둔다.
  let drag = null;
  viewport.addEventListener("pointerdown", (e) => {
    if ((e.button ?? 0) !== 0 || items.some((i) => i.a === e.target) || e.target?.closest?.(".understanding-node")) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
    viewport.setPointerCapture?.(e.pointerId);
  });
  viewport.addEventListener("pointermove", (e) => {
    if (!drag || e.pointerId !== drag.id) return;
    pan.x += e.clientX - drag.x; pan.y += e.clientY - drag.y;
    drag.x = e.clientX; drag.y = e.clientY;
    draw();
  });
  const stop = () => { drag = null; };
  viewport.addEventListener("pointerup", stop);
  viewport.addEventListener("pointercancel", stop);
  // 키보드 포커스가 간 노드는 상자 전체가 영역 안에 보이게 옮긴다. 영역 크기가 바뀐 뒤에도 다시 맞춘다(포커스는 옮기지 않음).
  let focusedId = null;
  function reveal(id) {
    const at = screen.get(id), rect = viewport.getBoundingClientRect();
    if (!at) return;
    const { width: bw, height: bh, dotY } = NODE_BOX;
    const { dx, dy } = revealOffset({ left: at.x - bw / 2, top: at.y - dotY, right: at.x + bw / 2, bottom: at.y - dotY + bh }, rect);
    if (dx || dy) { pan.x += dx; pan.y += dy; draw(); } // pan만 바뀌어 영역 크기는 그대로라 ResizeObserver가 다시 불리지 않는다
  }
  for (const { id, a } of items) {
    a.addEventListener("focus", () => {
      a.className += " is-revealed";
      focusedId = id;
      reveal(id);
    });
    a.addEventListener("blur", () => {
      a.className = a.className.replace(" is-revealed", "");
      if (focusedId === id) focusedId = null;
    });
    a.addEventListener("click", () => { memory = { ...memory, returnTo: id }; });
  }
  const section = el("section", { className: "guide-understanding" },
    el("h2", { textContent: "이해도 그래프 · 복습 추천 순" }),
    el("p", { className: "meta guide-graph-summary",
      textContent: `노트 ${notes.length}개 · 다시 볼 것 ${counts.review} · 미확인 ${counts.unchecked} · 최근 퀴즈 이해함 ${counts.checked}` }),
    legend(),
    lineEls.length ? el("p", { className: "meta", textContent: "선: AI 추천 연결 (내용 유사도)" }) : null,
    el("div", { className: "guide-graph-tools" },
      el("p", { className: "meta", textContent: "점을 누르면 개념 상세로 갑니다. 키보드는 Tab → Enter, 배경을 끌어 이동합니다." }),
      el("div", { className: "guide-graph-controls" },
        control("확대", "+", () => setZoom(zoom * ZOOM_STEP)), control("축소", "−", () => setZoom(zoom / ZOOM_STEP)),
        control("맞춤", "⤢", () => { pan.x = 0; pan.y = 0; zoom = 1; draw(); }))),
    viewport);
  function start() {
    draw();
    const back = items.find((i) => i.id === memory.returnTo);
    memory = { ...memory, returnTo: null };
    back?.a.focus(); // 개념 상세에서 돌아오면 마지막 노드로
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => {
        if (!isCurrent(token)) return observer.disconnect();
        draw();
        if (focusedId) reveal(focusedId);
      });
      observer.observe(viewport);
    }
  }
  return { section, start };
}

function svgEl(tag, attrs, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

function legend() {
  const item = (cls, text) => el("li", {}, el("span", { className: `legend-dot ${cls}` }), text);
  const items = el("ul", {}, item("status-unchecked", STATUS.unchecked), item("status-review", STATUS.review),
    item("status-checked", STATUS.checked), item("is-edited", EDITED));
  items.setAttribute("aria-label", "범례");
  return el("div", { className: "understanding-legend" }, items,
    el("p", { className: "meta", textContent: "점 모양은 그 노트에서 받은 마지막 퀴즈 질문 1개의 AI 판단입니다. 노트 전체 숙달·점수가 아닙니다." }));
}

export function showQuiz(box, quiz, onJudged, onConflict) {
  const id = `guide-answer-${quiz.post.id}-${quiz.section?.index ?? 0}`;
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
    // 제출 버튼을 disabled로 바꾸면 키보드 포커스가 body로 빠지므로 busy 플래그로만 중복 제출을 막는다.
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
    }
  });
  // 화면이 바뀌면 이 노드들이 떨어져 나가므로 늦은 응답이 새 화면을 덮어쓰지 않는다.
  box.replaceChildren(...[
    label("퀴즈 · AI가 이 노트에서 만든 질문"),
    quiz.section ? el("p", { className: "meta", textContent:
      `구간 ${quiz.section.index + 1}/${quiz.section.total} · ${quiz.section.title} · 이 질문에 대한 판단만 기록됩니다.` }) : null,
    el("p", { className: "guide-question", textContent: quiz.question }), form, result].filter(Boolean));
  answer.focus();
  return answer;
}

export function showQuizSession(box, session, onJudged, onConflict) {
  if (!session.questions) {
    showQuiz(box, session, onJudged, onConflict);
    return;
  }
  const progress = el("p", { className: "meta", role: "status", textContent: `이번 세션 확인 0/${session.questions.length}개` });
  const done = new Set();
  const answers = [];
  const items = session.questions.map((q) => {
    const panel = el("section", { className: "guide-quiz-part" });
    answers.push(showQuiz(panel, { ...q, post: session.post }, async (verdict, at) => {
      done.add(q.section.index);
      progress.textContent = `이번 세션 확인 ${done.size}/${session.questions.length}개 · 나머지 구간은 아직 확인하지 않았습니다.`;
      await onJudged(verdict, at);
    }, onConflict));
    return panel;
  });
  box.replaceChildren(
    el("p", { className: "meta", textContent:
      `이번 세션 ${items.length}개 구간의 세부 질문입니다. 어느 질문부터 풀어도 됩니다. 건너뛴 구간은 퀴즈 다시 받기로 돌아올 수 있습니다. 한 문제로 노트 전체를 판정하지 않습니다.` }),
    progress, ...items);
  // 각 질문은 독립 폼이다. 마지막에 첫 입력으로 포커스를 돌려 키보드 시작점을 일정하게 한다.
  answers[0].focus();
}

// 관심사 기준 전체 방향: 서버가 결정적으로 매칭(태그 일치·제목 포함)한 관심사별 커버리지·확인 상태·복습 추천과,
// 노트 밖 AI 새 주제(링크 없는 평문)를 다른 영역에 둔다. 실패해도 그래프는 그대로다.
const MATCH_BY = { tag: "태그 일치", title: "제목 포함" };
const reason = (n) => n.match.map((m) => `${MATCH_BY[m.by]}: ${m.term}`).join(", ");
const conceptItem = (n) => el("li", {},
  el("a", { href: conceptHref(n.id), textContent: n.title }),
  el("span", { className: "guide-status", textContent: STATUS[n.status] }),
  n.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null,
  el("span", { className: "meta interest-match", textContent: reason(n) }));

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
      ". 관심사마다 노트 커버리지·확인 상태·복습 추천을 나눠 보여 줍니다."));
    return;
  }
  const groups = data.interests.map((i) => {
    const c = i.status_counts;
    return el("div", { className: "interest-group" },
      el("h3", { textContent: i.name }),
      el("p", { className: "interest-coverage" }, label("노트 커버리지"), `노트 ${i.notes.length}개`,
        ...(i.uncovered_terms.length
          ? [" · 노트 없는 용어: ", ...i.uncovered_terms.map((t) => el("span", { className: "tag", textContent: t }))] : [])),
      el("p", { className: "interest-status" }, label("확인 상태 · 마지막 퀴즈 질문 1개의 AI 판단"),
        `${STATUS.review} ${c.review} · ${STATUS.unchecked} ${c.unchecked} · ${STATUS.checked} ${c.checked}`),
      el("div", { className: "interest-review" }, label("복습 추천 (다시 볼 것 → 미확인)"),
        i.review.length ? el("ul", { className: "direction-basis" }, ...i.review.map(conceptItem))
          : el("p", { className: "meta", textContent: "복습 추천 없음" })),
      i.notes.length ? el("details", {}, el("summary", { textContent: `매칭된 노트 ${i.notes.length}개` }),
        el("ul", { className: "direction-basis" }, ...i.notes.map(conceptItem))) : null);
  });
  loading.replaceWith(el("div", { className: "interest-groups" }, ...groups));
  box.append(
    el("p", { className: "meta", textContent: `관심사 밖 노트 ${data.unmatched_count}개. 매칭은 제목·태그 문자열 기준이라 ‘노트 없음’은 이 기준으로 찾지 못했다는 뜻이지 이해 정도를 판정한 것이 아닙니다.` }),
    el("div", { className: "guide-direction-ai" }, label(AI_LABEL),
      el("p", { className: "meta", textContent: "관심사 사이 균형을 보고 노트 밖에서 더 공부할 주제입니다. 노트 근거가 아닙니다." }),
      data.new_topics.length
        ? el("ul", {}, ...data.new_topics.map((t) =>
          el("li", {}, el("span", { className: "tag", textContent: t.interest }), ` ${t.topic} — ${t.reason}`)))
        : el("p", { className: "meta", role: "status", textContent: data.topics_error || "AI 새 주제 제안이 없습니다." })));
}

function askForm() {
  const result = el("section", { className: "assistant-result guide-ask-result" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: "질문하기" });
  const form = el("form", { className: "editor-form assistant-form guide-ask" },
    el("label", { htmlFor: "guide-question", textContent: "노트 내용·학습 상태 질문" }),
    el("textarea", { id: "guide-question", name: "question", required: true, maxLength: 1000, rows: 3 }),
    submit);
  let busy = false;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (busy) return;
    busy = true;
    submit.disabled = true;
    result.replaceChildren(el("p", { className: "meta", textContent: "노트에서 근거를 찾는 중입니다…" }));
    try {
      const data = await api("/api/study/ask", { method: "POST", body: JSON.stringify(formValues(form)) });
      result.replaceChildren(...answerView(data));
      await renderMath(result);
    } catch (err) {
      result.replaceChildren(alert(err.message));
    } finally {
      busy = false;
      submit.disabled = false;
    }
  });
  return el("div", {}, form, result);
}

function answerView(data) {
  const answer = data.grounded
    ? [el("div", { className: "assistant-answer" }, label("노트 근거 답변"), markdownBlock(data.answer_html)),
      el("h2", { textContent: "참고 글" }),
      el("ul", { className: "assistant-sources" }, ...data.sources.map((s) =>
        el("li", {}, noteLink(s.id, s.title),
          s.status ? el("span", { className: "guide-status", textContent: STATUS[s.status] }) : null)))]
    : [el("div", { className: "assistant-ungrounded", role: "status" }, label("근거 부족"), markdownBlock(data.answer_html))];
  // AI 제안은 노트 출처가 아니므로 링크를 붙이지 않는다.
  const suggestion = el("section", { className: "guide-suggestion" }, label("AI 제안 기준 · 노트 내용 아님"),
    data.goal_suggestion_html ? markdownBlock(data.goal_suggestion_html)
      : el("p", { className: "meta", textContent: data.suggestion_error || "AI 제안이 없습니다." }));
  return [...answer, suggestion];
}
