// 개념 상세(#/assistant/concepts/{id}): 노트 하나 = 개념 하나(잠정 가정). 2차 배치(docs/CONCEPT_DETAIL_PLAN.md):
// 왼쪽 타이틀 → 퀴즈 상태(구간 점수·새 퀴즈·노트 보기) → 질문별 확인 기록(한 열, 질문당 카드, 카드 안 재응답 상자),
// 오른쪽 이해도 요약(구간 칸 띠·툴팁) → 관련 노트 그래프(현재 노드 + 직접 연결) → 함께 알면 좋은 개념(AI 칩, 버튼 요청).
// DOM 순서가 작은 화면 한 열 순서이고, 넓은 화면은 CSS 격자 영역으로 2열에 놓는다(3차 수정).
// 퀴즈·재응답 제출은 모두 기존 /api/study/checks로 보내 새 기록을 추가한다.
import { api } from "./api.js";
import { app, el, tags } from "./dom.js";
import { EDITED, STATUS, VERDICT, alert, conceptHref, settingsLink, showQuiz, showQuizSession } from "./guide.js";
import { markdownBlock } from "./posts.js";
import { isCurrent, rememberNoteHeading } from "./view.js";

const NEW_QUIZ = "새 퀴즈 받기";
const SVG_NS = "http://www.w3.org/2000/svg";
// 색 없이도 구분되도록 판단마다 다른 모양 글리프를 붙인다(글자 레이블은 항상 함께 보인다).
const ORDER = ["understood", "partial", "not_yet"];
const VERDICT_MARK = { understood: "✓", partial: "◐", not_yet: "✕" };
const RETRY_OFF = {
  false: "이 기록 이후 노트가 바뀌어 같은 질문에 다시 답할 수 없습니다. 새 퀴즈 받기로 확인하세요.",
  null: "노트 버전 정보가 없는 이전 기록이라 같은 질문에 다시 답할 수 없습니다. 새 퀴즈 받기로 확인하세요.",
};

const hidden = (node) => { node.setAttribute("aria-hidden", "true"); return node; };

export async function renderConcept(id, token) {
  const url = `/api/study/concepts/${encodeURIComponent(id)}`;
  let data = await api(url);
  if (!isCurrent(token)) return;
  const score = el("div", { className: "concept-score-box" });
  const understanding = el("section", { className: "guide-section concept-understanding" });
  const evidence = el("section", { className: "guide-section concept-evidence" });
  const related = el("section", { className: "guide-section concept-related" });
  const side = el("div", { className: "concept-side" }, related, aiTopics(url));
  // 카드 안 재응답 상자(11차): 질문 키별로 보존해 다른 제출의 재조회로 카드를 다시 그려도 입력 중인 답이 남는다.
  const retryBoxes = new Map();
  const retryButtons = new Map();
  const cards = { retry: (c, slot) => retry(c, slot), boxes: retryBoxes, buttons: retryButtons };
  const drawAll = () => {
    drawScore(score, data); drawUnderstanding(understanding, data); drawEvidence(evidence, data, cards); drawRelated(related, data);
  };

  // 판단 뒤 이 화면 데이터를 다시 불러 근거·상태를 갱신한다. 나중에 시작한 재조회만 반영해 늦은 응답·실패가 새 근거를 덮지 않게 한다.
  let reloads = 0;
  async function reload(verdict, at) {
    const gen = ++reloads;
    try {
      const next = await api(url);
      if (gen === reloads) { data = next; drawContext(); drawAll(); }
      return true;
    } catch {
      if (gen !== reloads) return true;
      // 기록은 이미 저장됐다: 저장된 판단으로 상태만 반영한다.
      data = { ...data, concept: { ...data.concept, status: verdict === "understood" ? "checked" : "review",
        last_checked_at: at, updated_after_check: false } };
      drawScore(score, data);
      return false;
    }
  }

  const open = el("button", { type: "button", className: "editor-save concept-quiz-open", textContent: NEW_QUIZ });
  let busy = false;
  // 제목·태그·목적·퀴즈 가능 여부는 응답마다 다시 그린다(다른 탭에서 목적·노트가 바뀔 수 있다). 퀴즈 상자·답은 건드리지 않는다.
  const head = el("div", { className: "concept-head" });
  const notices = el("div", { className: "concept-head" });
  function drawContext() {
    const { goal, concept } = data;
    head.replaceChildren(
      el("h1", { textContent: concept.title }),
      tags(concept.tags));
    notices.replaceChildren(...[
      goal ? null : el("p", { className: "meta" }, "퀴즈를 받으려면 ", settingsLink("설정에서 학습 목적을 고르세요"), "."),
    ].filter(Boolean));
    if (!busy) open.disabled = !goal || !concept.quiz_available;
  }
  drawContext();
  const judgedIn = (box) => async (verdict, at) => {
    if (!(await reload(verdict, at))) box.append(alert("근거를 갱신하지 못했습니다. 다시 들어오면 최신 기록이 보입니다."));
  };
  const onConflict = () => { open.textContent = "퀴즈 다시 받기"; };

  // 기록의 같은 질문에 다시 답하기: 그 카드 안 상자에서 서버가 기록 ID로 새로 발급한 확인값으로 답한다.
  // 발급 실패·409 안내도 그 상자에 둔다. 판단 뒤 재조회가 되면 상자를 닫고 같은 질문 카드의 버튼으로 포커스를 돌린다.
  async function retry(check, slot) {
    const key = cardKey(check);
    if (retryBoxes.has(key)) return; // 이미 열렸거나 발급 중
    const note = el("p", { className: "meta concept-retry-note", textContent: "기록한 질문을 불러오는 중입니다…" });
    const body = el("div");
    const shut = el("button", { type: "button", className: "guide-quiz-open concept-retry-close", textContent: "다시 답하기 닫기" });
    const box = el("div", { className: "concept-retry-box" }, note, body, shut);
    const backToCard = () => retryButtons.get(key)?.focus();
    shut.addEventListener("click", () => { retryBoxes.delete(key); box.remove(); backToCard(); });
    retryBoxes.set(key, box);
    slot.append(box);
    try {
      const quiz = await api(`${url}/checks/${encodeURIComponent(check.id)}/retry`, { method: "POST" });
      if (retryBoxes.get(key) !== box) return; // 발급 중 닫았다
      note.textContent = "이전 기록의 같은 질문에 다시 답합니다. 기존 기록은 그대로 두고 새 확인 기록을 추가합니다.";
      showQuiz(body, quiz, async (verdict, at) => {
        retryBoxes.delete(key); // 다음 그리기에서 상자를 빼 카드가 최신 시도만 보이게 한다
        if (await reload(verdict, at)) { backToCard(); return; }
        retryBoxes.set(key, box); // 재조회 실패: 저장은 됐으니 안내만 상자에 둔다
        box.append(alert("근거를 갱신하지 못했습니다. 다시 들어오면 최신 기록이 보입니다."));
      }, onConflict, { compact: true }); // 상자를 화면에 붙인 뒤 그려야 답 입력으로 포커스가 옮겨진다
    } catch (err) {
      if (retryBoxes.get(key) === box) body.replaceChildren(alert(err.message));
    }
  }
  drawAll();

  // 새 퀴즈 패널(7차): 넓은 화면은 오른쪽 열 위, 작은 화면은 하단 시트. 오른쪽 열만 덮으므로 비모달(포커스 가두기·배경 차단 없음).
  // 닫으면 진행 중 새 퀴즈(입력한 답 포함)를 버리고, 만드는 중이던 요청의 늦은 응답은 무시한다.
  const panelBody = el("div", { className: "concept-quiz-body" });
  const close = el("button", { type: "button", className: "concept-quiz-close", textContent: "×" });
  close.setAttribute("aria-label", "새 퀴즈 닫기");
  const panel = el("section", { className: "concept-quiz-panel", id: "concept-quiz-panel", hidden: true, tabIndex: -1 },
    el("div", { className: "concept-quiz-panel-head" }, el("h2", { id: "concept-quiz-title", textContent: "새 퀴즈" }), close),
    panelBody);
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-labelledby", "concept-quiz-title");
  open.setAttribute("aria-controls", panel.id);
  open.setAttribute("aria-expanded", "false");
  let sessions = 0;
  function closePanel() {
    sessions += 1; // 만드는 중이던 요청을 버린다
    busy = false;
    panel.hidden = true;
    panelBody.replaceChildren();
    open.setAttribute("aria-expanded", "false");
    open.disabled = !data.goal || !data.concept.quiz_available;
    open.focus();
  }
  close.addEventListener("click", closePanel);
  panel.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closePanel();
  });

  open.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    const mine = ++sessions;
    panel.hidden = false;
    open.setAttribute("aria-expanded", "true");
    panelBody.replaceChildren(el("p", { className: "meta", role: "status", textContent: "노트에서 퀴즈를 만드는 중입니다…" }));
    panel.focus(); // 버튼을 비활성화하기 전에 옮겨 포커스가 body로 빠지지 않게 한다
    open.disabled = true;
    try {
      const quiz = await api("/api/study/quiz", { method: "POST", body: JSON.stringify({ post_id: data.concept.id }) });
      if (mine !== sessions) return;
      open.textContent = NEW_QUIZ;
      showQuizSession(panelBody, quiz, judgedIn(panelBody), onConflict, { compact: true }); // 첫 답 입력으로 포커스
    } catch (err) {
      if (mine === sessions) panelBody.replaceChildren(alert(err.message));
    } finally {
      if (mine === sessions) {
        busy = false;
        open.disabled = !data.goal || !data.concept.quiz_available;
      }
    }
  });

  app.replaceChildren(el("div", { className: "concept-layout" },
    el("div", { className: "concept-title" },
      el("p", { className: "meta" }, el("a", { href: "#/assistant", textContent: "학습 가이드로" })),
      head),
    el("section", { className: "guide-section concept-summary" },
      el("h2", { textContent: "퀴즈 상태" }),
      score,
      notices,
      el("div", { className: "concept-action-row" }, open,
        el("a", { href: `#/posts/${encodeURIComponent(data.concept.id)}`, textContent: "노트 보기" }))),
    panel,
    understanding,
    evidence,
    side));
  // 넓은 화면에서 오른쪽 열(이해도 요약 + 관련 노트·AI)을 함께 고정하도록 이해도 요약 높이를 CSS에 알린다.
  if (typeof ResizeObserver !== "undefined") {
    const layout = app.children[0];
    const observer = new ResizeObserver(() => {
      if (!isCurrent(token)) { observer.disconnect(); return; }
      layout.style.setProperty("--concept-understanding-h", `${understanding.offsetHeight}px`);
    });
    observer.observe(understanding);
  }
}

const cardKey = (c) => `${c.question}\u0000${c.section?.index ?? ""}`; // 서버의 질문 카드 묶음(질문, 구간)과 같다

// 퀴즈 상태: 현재 노트 버전·목적의 구간별 최근 판단 합 / 확인 구간 수(서버 계산). 확인 구간이 없으면 점수를 만들지 않는다.
function drawScore(box, data) {
  const { concept, score, sections } = data;
  const counts = Object.fromEntries(ORDER.map((v) => [v, sections.filter((s) => s.verdict === v).length]));
  box.replaceChildren(
    el("div", { className: "concept-score-head" },
      el("strong", { className: "concept-score", textContent: score.checked ? `점수 ${score.points} / ${score.checked}` : "아직 확인 전" }),
      el("span", { className: `guide-status concept-state status-${concept.status}`, textContent: STATUS[concept.status] }),
      concept.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null),
    el("p", { className: "concept-score-line" }, `구간 ${score.checked}/${score.total} 확인`,
      ...ORDER.flatMap((v) => [" · ", hidden(el("span", { className: "concept-verdict-mark", textContent: VERDICT_MARK[v] })),
        `${VERDICT[v]} ${counts[v]}`])));
}

// 이해도 요약: 노트 전체 구간을 칸 띠로 보인다(퀴즈 버튼 없음). 미확인 칸은 점선. 칸마다 호버·키보드 포커스 툴팁(구간 제목·판단).
// 칸은 노트 보기 링크이며, 누르면 그 구간이 속한 헤딩(서버가 준 렌더링 순번, 없으면 맨 위)으로 옮긴다.
// 11차: 띠는 한 줄 가로 스크롤이라 툴팁은 스크롤 영역 밖 하나의 요소를 칸 위치로 옮겨 보인다(overflow에 잘리지 않게).
function drawUnderstanding(box, data) {
  const state = (s) => (s.verdict ? VERDICT[s.verdict] : "미확인");
  const href = `#/posts/${encodeURIComponent(data.concept.id)}`;
  const tip = hidden(el("div", { className: "concept-strip-tip", hidden: true }));
  let current = null;
  const hide = () => { current = null; tip.hidden = true; };
  const show = (cell) => {
    current = cell;
    tip.textContent = cell.dataset.tip;
    tip.hidden = false;
    const area = box.getBoundingClientRect(), at = cell.getBoundingClientRect();
    const width = tip.offsetWidth || 0;
    const left = Math.max(0, Math.min(at.left - area.left + at.width / 2 - width / 2, area.width - width));
    tip.style.left = `${Math.round(left)}px`;
    tip.style.top = `${Math.round(at.top - area.top + at.height + 6)}px`;
  };
  const strip = el("ol", { className: "concept-strip" }, ...data.sections.map((s) => {
      const cell = el("a", { className: `concept-strip-cell verdict-${s.verdict ?? "unchecked"}`, href },
        hidden(el("span", { className: "concept-strip-mark", textContent: s.verdict ? VERDICT_MARK[s.verdict] : "" })),
        hidden(el("span", { className: "concept-strip-index", textContent: String(s.index + 1) })),
        el("span", { className: "sr-only", textContent: `구간 ${s.index + 1} ${s.title}: ${state(s)}, 노트에서 보기` }));
      cell.dataset.tip = `${s.index + 1}. ${s.title} · ${state(s)}`;
      cell.addEventListener("click", () => rememberNoteHeading(data.concept.id, s.heading ?? null));
      cell.addEventListener("focus", () => { cell.scrollIntoView({ inline: "nearest", block: "nearest" }); show(cell); });
      cell.addEventListener("blur", hide);
      cell.addEventListener("mouseenter", () => show(cell));
      cell.addEventListener("mouseleave", hide);
      return el("li", {}, cell);
    }));
  // 띠가 스크롤되면(포커스한 칸을 보이게 옮길 때 포함) 숨기지 않고 그 칸 위치로 다시 옮긴다. 칸이 띠 밖으로 나가면 숨긴다.
  strip.addEventListener("scroll", () => {
    if (!current) return;
    const area = strip.getBoundingClientRect(), at = current.getBoundingClientRect();
    if (at.right < area.left || at.left > area.right) hide();
    else show(current);
  });
  box.replaceChildren(el("h2", { textContent: "이해도 요약" }), strip, tip);
}

function verdictBadge(verdict) {
  const mark = hidden(el("span", { className: "concept-verdict-mark", textContent: VERDICT_MARK[verdict] }));
  return el("span", { className: `concept-verdict verdict-${verdict}` }, mark, VERDICT[verdict]);
}

const attemptBody = (c) => [el("p", { className: "concept-answer", textContent: c.answer }), markdownBlock(c.feedback_html)];

function questionCard(c, cards) {
  const key = cardKey(c);
  const action = c.same_version === true
    ? el("button", { type: "button", className: "guide-quiz-open concept-retry", textContent: "이 질문에 다시 답하기" })
    : el("p", { className: "meta concept-retry-off", textContent: RETRY_OFF[c.same_version] });
  const slot = el("div", { className: "concept-retry-slot" }, cards.boxes.get(key) ?? null); // 열려 있던 상자를 그대로 옮긴다
  if (c.same_version === true) {
    action.addEventListener("click", () => cards.retry(c, slot));
    cards.buttons.set(key, action);
  }
  const older = c.attempts ?? [];
  return el("li", { className: `concept-check verdict-${c.verdict}` },
    el("div", { className: "concept-check-head" }, verdictBadge(c.verdict),
      c.section ? el("span", { className: "meta", textContent: `구간 ${c.section.index + 1}/${c.section.total} · ${c.section.title}` }) : null),
    el("p", { className: "guide-question", textContent: c.question }),
    action,
    slot,
    el("details", {}, el("summary", { textContent: `내 답·피드백${older.length ? ` · 이전 시도 ${older.length}개` : ""}` }),
      ...attemptBody(c),
      older.length ? el("ol", { className: "concept-attempts" }, ...older.map((a) =>
        el("li", {}, verdictBadge(a.verdict), ...attemptBody(a)))) : null));
}

function drawEvidence(box, data, cards) {
  const { questions } = data;
  cards.buttons.clear();
  const keys = new Set(questions.map(cardKey));
  for (const key of cards.boxes.keys()) if (!keys.has(key)) cards.boxes.delete(key); // 카드가 사라진 상자(목적 변경 등)는 버린다
  box.replaceChildren(
    el("h2", { textContent: "질문별 확인 기록" }),
    questions.length
      ? el("ol", { className: "concept-checks" }, ...questions.map((c) => questionCard(c, cards)))
      : el("p", { className: "meta", textContent: "현재 목적의 확인 기록이 없습니다." }));
}

// 관련 노트: 현재 노드를 항상 가운데 두고 홈 그래프의 내용 유사도 연결로 직접 이어진 노트만 둘레에 놓는다. 상태 점은 가이드와 같은 표식.
function graphNode(tag, props, title, status) {
  return el(tag, { ...props, className: `concept-graph-node ${props.className ?? ""}`.trim() },
    hidden(el("span", { className: `guide-status-mark status-${status}` })),
    el("span", { className: "concept-graph-label", textContent: title }));
}

function drawRelated(box, data) {
  const heading = el("h2", { textContent: "관련 노트" });
  const center = graphNode("span", { className: "concept-graph-center" }, data.concept.title, data.concept.status);
  const empty = !data.links_available ? "내용 유사도 연결을 계산할 수 없습니다. 홈 그래프 연결이 준비되면 보입니다."
    : !data.neighbors.length ? "내용 유사도로 직접 연결된 노트가 없습니다." : null;
  if (empty) {
    box.replaceChildren(heading, el("div", { className: "concept-graph is-alone" }, center),
      el("p", { className: "meta concept-graph-note", textContent: empty }));
    return;
  }
  const points = data.neighbors.map((_, i, all) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / all.length;
    return { x: 50 + 36 * Math.cos(angle), y: 50 + 34 * Math.sin(angle) };
  });
  const lines = points.map((p) => {
    const line = document.createElementNS(SVG_NS, "line");
    for (const [k, v] of [["x1", 50], ["y1", 50], ["x2", p.x], ["y2", p.y]]) line.setAttribute(k, v.toFixed(1));
    return line;
  });
  const svg = hidden(document.createElementNS(SVG_NS, "svg"));
  svg.setAttribute("class", "graph-links");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.append(...lines);
  const items = data.neighbors.map((n, i) => {
    const link = graphNode("a", { href: conceptHref(n.id) }, n.title, n.status);
    link.setAttribute("aria-label", `${n.title}, ${STATUS[n.status]}${n.updated_after_check ? `, ${EDITED}` : ""}`);
    const item = el("li", {}, link);
    item.style.left = `${points[i].x.toFixed(1)}%`;
    item.style.top = `${points[i].y.toFixed(1)}%`;
    return item;
  });
  box.replaceChildren(heading,
    el("div", { className: "concept-graph" }, svg, center, el("ol", { className: "concept-graph-list" }, ...items)));
}

// AI 추천 칩: 누른 칩이 있는 줄 바로 아래에 전체 폭 행으로 이유를 연다. 칩은 옮기지 않고(포커스 유지) 설명 행만 넣고 뺀다.
function topicChips(items) {
  const list = el("div", { className: "concept-topics" });
  const panel = el("p", { className: "meta concept-topic-detail", id: "concept-topic-detail" });
  let open = null;
  const chips = items.map((item) => {
    const chip = el("button", { type: "button", className: "tag concept-topic", textContent: item.topic, title: item.reason });
    chip.setAttribute("aria-expanded", "false");
    chip.setAttribute("aria-controls", panel.id);
    chip.addEventListener("click", () => {
      open = open === chip ? null : chip;
      for (const c of chips) {
        c.setAttribute("aria-expanded", String(c === open));
        c.className = `tag concept-topic${c === open ? " is-selected" : ""}`;
      }
      panel.textContent = open ? item.reason : "";
      place();
    });
    return chip;
  });
  function place() {
    panel.remove();
    if (!open) return;
    const row = chips.filter((c) => c.offsetTop === open.offsetTop).at(-1); // 설명 행을 뺀 상태에서 같은 줄의 마지막 칩
    row.after(panel);
  }
  list.append(...chips);
  if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => { if (open && list.isConnected) place(); }).observe(list);
  return list;
}

// AI 일반 개념 추천: 버튼을 누를 때만 요청한다(잠정 기본값). 결과는 링크 없는 태그 칩이며 이유는 누르거나 호버로 본다.
function aiTopics(url) {
  const result = el("div", { className: "concept-ai-result" });
  const ask = el("button", { type: "button", className: "guide-quiz-open", textContent: "AI 추천 받기" });
  let busy = false;
  ask.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    result.replaceChildren(el("p", { className: "meta", textContent: "AI 추천을 만드는 중입니다…" }));
    try {
      const { items } = await api(`${url}/related-topics`, { method: "POST" });
      result.replaceChildren(items.length ? topicChips(items) // 서버가 이미 노트로 정리된 개념을 거른 결과
        : el("p", { className: "meta", role: "status", textContent: "새로 추천할 개념이 없습니다. 추천 개념이 이미 노트로 정리되어 있습니다." }));
    } catch (err) {
      result.replaceChildren(el("p", { className: "meta", role: "status", textContent: err.message }));
    } finally {
      busy = false;
    }
  });
  return el("section", { className: "guide-section concept-ai" }, el("h2", { textContent: "함께 알면 좋은 개념" }), ask, result);
}
