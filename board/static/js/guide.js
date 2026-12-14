// 학습 가이드: 상태는 마지막 퀴즈 질문에 대한 판단이며 숙달 점수가 아니다.
// 서버의 복습 추천 순서를 그대로 사용해 다음 행동과 상태 근거를 보여 준다.
import { api } from "./api.js";
import { app, el, formValues } from "./dom.js";
import { validLinks } from "./graph.js";
import { fitScale, layoutGraph } from "./graph_layout.js";
import { renderMath } from "./math.js";
import { markdownBlock } from "./posts.js";
import { GOALS } from "./settings.js";
import { isCurrent } from "./view.js";

export const GOAL_LABELS = Object.fromEntries(GOALS);
export const STATUS = { unchecked: "미확인", checked: "최근 퀴즈 이해함", review: "다시 볼 것" };
export const VERDICT = { understood: "이해함", partial: "부분 이해", not_yet: "아직 아님" };
export const EDITED = "확인 후 수정됨";
const AI_LABEL = "AI 추론 · 노트 내용 아님";
const STATUS_ORDER = ["review", "unchecked", "checked"];
const GUIDE_PREVIEW_COUNT = 5;
const DOT_SIZES = [30, 24, 18, 16, 14];
const SVG_NS = "http://www.w3.org/2000/svg";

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

const countStatuses = (notes) => {
  const counts = { review: 0, unchecked: 0, checked: 0 };
  for (const note of notes) if (note.status in counts) counts[note.status] += 1;
  return counts;
};

function statusOverview(notes) {
  const counts = countStatuses(notes);
  const percent = notes.length ? Math.round(100 * counts.checked / notes.length) : null;
  const ring = el("div", { className: "guide-share-ring" },
    el("strong", { textContent: percent === null ? "—" : `${percent}%` }),
    el("span", { textContent: "최근 퀴즈 이해함" }));
  ring.setAttribute("role", "img");
  ring.setAttribute("aria-label", percent === null
    ? "노트 0개, 마지막 퀴즈에서 이해함으로 판단된 노트 없음"
    : `마지막 퀴즈에서 이해함으로 판단된 노트 ${counts.checked}/${notes.length}개, ${percent}%`);
  ring.style.setProperty("--guide-share", `${percent ?? 0}%`);
  return el("section", { className: "guide-status-overview", "aria-label": "학습 상태 요약" },
    el("div", { className: "guide-section-heading" },
      el("h2", { textContent: "현재 확인 상태" }),
      el("span", { className: "meta", textContent: `노트 ${notes.length}개` })),
    el("div", { className: "guide-status-visual" }, ring,
      el("ul", { className: "guide-status-key" }, ...STATUS_ORDER.map((status) =>
        el("li", { className: `status-${status}` },
          el("span", { className: "guide-status-mark", "aria-hidden": "true" }),
          el("span", { textContent: STATUS[status] }),
          el("strong", { textContent: String(counts[status]) }))))));
}

function nextStudy(notes) {
  const next = notes.find((note) => note.status !== "checked") || notes[0];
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
    el("div", { className: "guide-next-title" }, el("span", { className: `guide-status-mark status-${next.status}`, "aria-hidden": "true" }),
      el("h2", { textContent: next.title })),
    el("p", { className: "guide-next-state", textContent: `${STATUS[next.status]}${next.updated_after_check ? ` · ${EDITED}` : ""}` }),
    el("p", { className: "guide-next-guidance", textContent: guidance }),
    el("a", { className: "guide-next-link", href: conceptHref(next.id), textContent: "개념 열기 →" }));
}

function svgEl(tag, attrs, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function noteList(notes, linkData, token) {
  const preview = notes.slice(0, GUIDE_PREVIEW_COUNT);
  const hidden = notes.slice(GUIDE_PREVIEW_COUNT);
  const visible = new Set(preview.map((note) => note.id));
  const links = (linkData?.links ?? []).filter((link) => visible.has(link.source) && visible.has(link.target));
  const { positions } = layoutGraph(preview.map((note) => note.id), links, linkData?.min_score ?? 1);
  const items = preview.map((note, index) => {
    const size = DOT_SIZES[index]; // 서버 복습 추천 순서의 강조이며 이해도 점수가 아니다.
    const link = el("a", { className: `node guide-map-node status-${note.status}${note.updated_after_check ? " is-edited" : ""}`,
      href: conceptHref(note.id) },
      el("span", { className: "dot", "aria-hidden": "true" }),
      el("span", { className: "guide-node-caption" },
        el("span", { className: "label", textContent: note.title }),
        el("span", { className: "guide-map-status", textContent: STATUS[note.status] })));
    link.setAttribute("aria-label", `${index + 1}번째 추천, ${note.title}, ${STATUS[note.status]}${note.updated_after_check ? `, ${EDITED}` : ""}`);
    link.style.setProperty("--guide-dot-size", `${size}px`);
    return { id: note.id, size, link, item: el("li", {}, link) };
  });
  const map = el("ol", { className: "graph-area guide-focus-map" }, ...items.map((entry) => entry.item));
  map.setAttribute("aria-label", `현재 복습 추천 상위 ${preview.length}개`);
  const lineEls = links.map(({ source, target, score }) => {
    const strength = Math.max(0, Math.min(1, (score - (linkData?.min_score ?? 0)) / Math.max(0.001, 1 - (linkData?.min_score ?? 0))));
    return { source, target, line: svgEl("line", { "stroke-opacity": (0.3 + 0.3 * strength).toFixed(2) }) };
  });
  const canvas = el("div", { className: "guide-map-canvas" },
    lineEls.length ? svgEl("svg", { class: "graph-links", "aria-hidden": "true", focusable: "false" }, ...lineEls.map((edge) => edge.line)) : null,
    map,
    el("span", { className: "guide-map-order", textContent: "복습 추천 순" }));
  const list = el("ol", { className: "guide-note-list" }, ...hidden.map((note, index) =>
    el("li", { className: `guide-note-row status-${note.status}` },
      el("span", { className: "guide-note-rank", textContent: String(index + GUIDE_PREVIEW_COUNT + 1).padStart(2, "0") }),
      el("span", { className: "guide-status-mark", "aria-hidden": "true" }),
      el("div", { className: "guide-note-main" },
        el("a", { href: conceptHref(note.id), textContent: note.title }),
        el("span", { className: "guide-note-meta", textContent: `${STATUS[note.status]}${note.updated_after_check ? ` · ${EDITED}` : ""}` })),
      el("span", { className: "guide-note-arrow", "aria-hidden": "true", textContent: "↗" }))));
  const section = el("section", { className: "guide-notes" },
    el("div", { className: "guide-section-heading" }, el("h2", { textContent: "이번에 볼 노트" })),
    notes.length ? canvas : el("p", { className: "meta", textContent: "아직 노트가 없습니다." }),
    hidden.length ? el("details", { className: "guide-more-notes" },
      el("summary", { textContent: `나머지 ${hidden.length}개 노트 보기` }), list) : null);
  function draw() {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const scale = fitScale(positions, rect.width, rect.height) * (rect.width < 450 ? 0.74 : 0.62);
    const screen = new Map();
    for (const { id, link, item } of items) {
      const point = positions.get(id);
      const x = rect.width / 2 + scale * point.x;
      const y = rect.height / 2 + scale * point.y;
      screen.set(id, { x, y });
      item.style.left = `${x.toFixed(1)}px`;
      item.style.top = `${y.toFixed(1)}px`;
      link.style.setProperty("--node-position", `${Math.round(Math.max(0, Math.min(1, x / rect.width)) * 100)}%`);
    }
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

export async function renderGuide(token) {
  const statusRequest = api("/api/study/status");
  const linksRequest = api("/api/graph/links").then(validLinks).catch(() => null);
  const data = await statusRequest;
  const linkData = await linksRequest;
  if (!isCurrent(token)) return;
  const graph = noteList(data.notes, linkData, token);
  const direction = el("section", { className: "guide-section guide-direction" },
    el("div", { className: "guide-section-heading" }, el("h2", { textContent: "관심사별 학습 방향" }),
      settingsLink("관심사 설정 →")));
  app.replaceChildren(el("div", { className: "guide-stage" },
    el("div", { className: "guide-overview" },
      el("div", { className: "guide-hero" },
        el("p", { className: "guide-eyebrow", textContent: "STUDY GUIDE / YOUR NOTES" }),
        el("h1", { textContent: "어디부터 다시 볼까요?" }),
        goalControl(data.goal)),
      statusOverview(data.notes),
      graph.section,
      nextStudy(data.notes)),
    direction,
    el("details", { className: "guide-section guide-ask-details" },
      el("summary", { textContent: "내 노트에 질문하기" }), askForm())));
  graph.start();
  await loadDirection(direction);
}

export function showQuiz(box, quiz, onJudged, onConflict, opts = {}) {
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
  // opts.compact(개념 상세): 안내 문구 없이 'AI 퀴즈' 제목과 오른쪽 구간 표시를 한 줄에 둔다. 가이드 메인은 기존 그대로.
  const intro = opts.compact
    ? [el("div", { className: "guide-quiz-head" }, el("p", { className: "guide-quiz-title", textContent: "AI 퀴즈" }),
        quiz.section ? el("span", { className: "guide-quiz-section", textContent:
          `구간 ${quiz.section.index + 1}/${quiz.section.total} · ${quiz.section.title}` }) : null)]
    : [label("퀴즈 · AI가 이 노트에서 만든 질문"),
      quiz.section ? el("p", { className: "meta", textContent:
        `구간 ${quiz.section.index + 1}/${quiz.section.total} · ${quiz.section.title} · 이 질문에 대한 판단만 기록됩니다.` }) : null];
  box.replaceChildren(...[...intro,
    el("p", { className: "guide-question", textContent: quiz.question }), form, result].filter(Boolean));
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
