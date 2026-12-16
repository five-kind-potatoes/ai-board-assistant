// 개념 상세(#/assistant/concepts/{id}): 노트 하나 = 개념 하나(잠정 가정). 현재 배치(docs/CONCEPT_DETAIL_PLAN.md):
// 위 타이틀·태그 → 왼쪽 구간 리스트(구간마다 블록: 최근 판단·기록 수) → 오른쪽 이해도 점수(노트 보기) → 관련 노트 그래프.
// 함께 알면 좋은 개념(AI 추천)은 개념 상세에서 뺐다. 노트 내부 이전은 미결정이다(docs/CONCEPT_DETAIL_PLAN.md).
// 구간 블록을 누르면 오른쪽 열을 덮는 비모달 구간 상세창(작은 화면은 하단 시트)에서 그 구간의 질문별 기록·같은 질문 다시 답하기·
// 노트의 그 위치로 이동·이 구간 새 퀴즈(POST /api/study/quiz {section_index})를 한다. 제출은 기존 /api/study/checks를 쓴다(같은 질문이면 최신 기록 갱신).
import { api } from "./api.js";
import { app, el, setLoading, tags } from "./dom.js";
import { EDITED, STATUS, VERDICT, alert, conceptHref, questionText, scoreColor, scoreText, showQuiz } from "./guide.js";
import { svgEl } from "./graph.js";
import { spreadAngles } from "./graph_layout.js";
import { markdownBlock } from "./posts.js";
import { isCurrent, rememberNoteHeading } from "./view.js";

const NEW_QUIZ = "이 구간 새 퀴즈 받기";
const LEGACY = "legacy"; // 구간 번호 없는 이전 방식 기록 묶음
// 색 없이도 구분되도록 판단마다 다른 모양 글리프를 붙인다(글자 레이블은 항상 함께 보인다).
const VERDICT_MARK = { understood: "✓", partial: "◐", not_yet: "✕" };
// 구간 이해도(2026-12-16 사용자 확정): 서버 section.level = 구간 점수 기준(기록 0개 미완료, ≤30 아직 아님, ≤50 부분 완료, >50 이해 완료).
// 질문 하나의 AI 판단(VERDICT: 이해함·부분 이해·아직 아님)은 질문 카드에만 쓰고, 구간 배지·개수는 이 level만 쓴다.
const LEVELS = ["understood", "partial", "not_yet", "incomplete"];
const LEVEL = { understood: ["✓", "이해 완료"], partial: ["◐", "부분 완료"], not_yet: ["✕", "아직 아님"], incomplete: ["○", "미완료"] };
const RETRY_OFF = {
  false: "이 기록 이후 Notebook이 바뀌어 같은 질문에 다시 답할 수 없습니다. 새 퀴즈 받기로 확인하세요.",
  null: "Notebook 버전 정보가 없는 이전 기록이라 같은 질문에 다시 답할 수 없습니다. 새 퀴즈 받기로 확인하세요.",
};

const hidden = (node) => { node.setAttribute("aria-hidden", "true"); return node; };
const sectionOf = (q) => (q.section ? q.section.index : LEGACY);

export async function renderConcept(id, token) {
  const url = `/api/study/concepts/${encodeURIComponent(id)}`;
  let data = await api(url);
  if (!isCurrent(token)) return;
  const score = el("div", { className: "concept-score-box" });
  const related = el("section", { className: "guide-section concept-related" });
  const side = el("div", { className: "concept-side" },
    el("section", { className: "guide-section concept-summary" },
      el("h2", { textContent: "이해도 점수" }), score,
      el("div", { className: "concept-action-row" },
        el("a", { href: `#/posts/${encodeURIComponent(data.concept.id)}`, textContent: "Notebook 보기" }))),
    related);
  const list = el("ol", { className: "concept-section-list" });
  // 스크롤 힌트: 위·아래에 가려진 구간이 있을 때만 그쪽 가장자리를 흐린다(CSS 마스크, 데스크톱 목록에서만 보임). 1px 미만은 끝으로 본다.
  const fade = () => {
    const below = list.scrollHeight - list.clientHeight - list.scrollTop;
    list.dataset.fade = [list.scrollTop >= 1 ? "top" : "", below >= 1 ? "bottom" : ""].filter(Boolean).join(" ");
  };
  list.addEventListener("scroll", fade, { passive: true });
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(() => (isCurrent(token) ? fade() : observer.disconnect()));
    observer.observe(list);
  }
  // 카드 안 재응답 상자: 질문 키별로 보존해 재조회로 카드를 다시 그려도 입력 중인 답이 남는다.
  const retryBoxes = new Map();
  const retryButtons = new Map();
  const cards = { retry: (c, slot) => retry(c, slot), boxes: retryBoxes, buttons: retryButtons };

  // 구간 상세창: 넓은 화면은 오른쪽 열을 덮고 작은 화면은 하단 시트. 오른쪽 열만 덮으므로 비모달(포커스 가두기·배경 차단 없음).
  const panelTitle = el("h2", { id: "concept-section-title" });
  const close = el("button", { type: "button", className: "concept-quiz-close", textContent: "×" });
  close.setAttribute("aria-label", "구간 상세 닫기");
  const stateLine = el("p", { className: "concept-section-state" });
  const open = el("button", { type: "button", className: "editor-save concept-quiz-open", textContent: NEW_QUIZ });
  const noteLink = el("a", { className: "concept-section-note", textContent: "Notebook에서 이 구간 보기" });
  const actions = el("div", { className: "concept-action-row" }, open, noteLink);
  const quizBox = el("div", { className: "concept-section-quiz" });
  const evidence = el("section", { className: "concept-evidence" });
  const panel = el("section", { className: "concept-quiz-panel concept-section-panel", id: "concept-section-panel", hidden: true, tabIndex: -1 },
    el("div", { className: "concept-quiz-panel-head" }, panelTitle, close),
    el("div", { className: "concept-quiz-body" }, stateLine, actions, quizBox, evidence));
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-labelledby", panelTitle.id);
  let current = null; // 열린 구간 번호 또는 LEGACY
  let quizzes = 0; // 퀴즈 요청 세대: 창을 닫거나 구간을 바꾸면 만드는 중이던 응답을 버린다
  let busy = false;
  const blocks = new Map();
  const rows = new Map();
  let visibleKeys = [];

  const quizReady = () => Boolean(data.concept.quiz_available);
  function drawPanel() {
    if (current === null) return;
    const s = current === LEGACY ? null : data.sections.find((x) => x.index === current);
    const mine = data.questions.filter((q) => sectionOf(q) === current);
    panelTitle.textContent = s ? `구간 ${s.index + 1} · ${s.title}` : current === LEGACY ? "구간 정보 없는 이전 기록"
      : `현재 Notebook에 없는 이전 구간 ${current + 1} · ${mine[0]?.section?.title ?? ""}`;
    stateLine.replaceChildren(...(s ? [levelBadge(s.level), ` ${countText(mine)}`]
      : current === LEGACY ? ["구간을 나누기 전 방식의 기록입니다. Notebook 전체를 근거로 판단했습니다."]
        : ["지금 Notebook에는 이 구간이 없습니다. Notebook이 바뀌었을 수 있습니다."]));
    if (s) {
      if (!actions.children.length) actions.append(open, noteLink);
      noteLink.href = `#/posts/${encodeURIComponent(data.concept.id)}`;
      if (!busy) open.disabled = !quizReady();
    } else if (actions.children.length) actions.replaceChildren(); // 이전 기록에는 구간 퀴즈·위치가 없다
    drawEvidence(evidence, mine, cards, s ? "이 구간의 확인 기록이 없습니다." : "기록이 없습니다.");
  }
  noteLink.addEventListener("click", () => rememberNoteHeading(data.concept.id,
    data.sections.find((x) => x.index === current)?.heading ?? null));

  function openSection(key) {
    if (current === key && !panel.hidden) { panel.focus(); return; }
    quizzes += 1; // 다른 구간으로 바꾸면 진행 중 새 퀴즈(입력 포함)를 버린다
    busy = false;
    setLoading(open, false);
    current = key;
    quizBox.replaceChildren();
    open.textContent = NEW_QUIZ;
    panel.hidden = false;
    side.inert = true;
    drawPanel();
    drawSections();
    panel.focus();
  }
  function closePanel() {
    const key = current;
    quizzes += 1;
    busy = false;
    setLoading(open, false);
    current = null;
    panel.hidden = true;
    side.inert = false;
    quizBox.replaceChildren();
    drawSections();
    blocks.get(key)?.focus();
  }
  close.addEventListener("click", closePanel);
  panel.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    closePanel();
  });
  const layout = el("div", { className: "concept-layout" });
  layout.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.defaultPrevented || panel.hidden || !isCurrent(token)) return;
    e.preventDefault();
    closePanel();
  });

  // 구간 리스트: 구간마다 블록 하나(번호·제목·최근 판단·기록 수). 구간 번호 없는 이전 기록은 마지막에 따로 묶는다.
  function drawSections() {
    const block = (key, cls, ...children) => {
      let b = blocks.get(key);
      if (!b) {
        b = el("button", { type: "button" });
        b.dataset.section = String(key);
        b.setAttribute("aria-controls", panel.id);
        b.addEventListener("click", () => openSection(key));
        blocks.set(key, b);
        rows.set(key, el("li", {}, b));
      }
      b.className = `concept-section-block ${cls}`;
      b.setAttribute("aria-expanded", String(current === key && !panel.hidden));
      b.replaceChildren(...children); // 버튼 자체는 붙인 채 내용만 갱신한다
      return rows.get(key);
    };
    const legacy = data.questions.filter((q) => sectionOf(q) === LEGACY);
    const currentIndexes = new Set(data.sections.map((s) => s.index));
    const previous = [...new Set(data.questions.map(sectionOf).filter((index) => index !== LEGACY && !currentIndexes.has(index)))].sort((a, b) => a - b);
    const nextKeys = [...data.sections.map((s) => s.index), ...previous, ...(legacy.length ? [LEGACY] : [])];
    const nextRows = [...data.sections.map((s) => {
      const mine = data.questions.filter((q) => sectionOf(q) === s.index);
      return block(s.index, `level-${s.level}`,
        el("span", { className: "concept-section-index", textContent: String(s.index + 1) }),
        el("span", { className: "concept-section-name", textContent: s.title, title: s.title }),
        levelBadge(s.level),
        el("span", { className: "concept-section-score", textContent: scoreText(s.score) }),
        el("span", { className: "concept-section-count", textContent: countText(mine) }));
    }), ...previous.map((index) => {
      const mine = data.questions.filter((q) => sectionOf(q) === index);
      const title = mine[0].section.title;
      return block(index, "is-previous",
        el("span", { className: "concept-section-index", textContent: String(index + 1) }),
        el("span", { className: "concept-section-name", textContent: `현재 Notebook에 없는 이전 구간 · ${title}`, title }),
        el("span", { className: "concept-section-count", textContent: countText(mine) }));
    }), ...(legacy.length ? [block(LEGACY, "is-legacy",
      el("span", { className: "concept-section-name", textContent: "구간 정보 없는 이전 기록" }),
      el("span", { className: "concept-section-count", textContent: `${legacy.length}개` }))] : [])];
    if (nextKeys.length !== visibleKeys.length || nextKeys.some((key, i) => key !== visibleKeys[i])) {
      list.replaceChildren(...nextRows);
      visibleKeys = nextKeys;
      fade(); // 구간 수가 바뀌면 목록 상자 크기는 그대로여도 넘침이 달라진다
    }
  }

  const within = (node, parent) => { for (let n = node; n; n = n.parentElement) if (n === parent) return true; return false; };
  const drawAll = () => {
    const focused = document.activeElement;
    const section = within(focused, list) ? focused.dataset?.section : null;
    const retryKey = [...retryButtons].find(([, button]) => button === focused)?.[0];
    const selected = (focused?.tagName === "TEXTAREA" || focused?.tag === "textarea")
      ? [focused.selectionStart, focused.selectionEnd, focused.selectionDirection] : null;
    const context = current;
    drawScore(score, data); drawSections(); drawPanel(); drawRelated(related, data);
    const target = section != null ? blocks.get(section === LEGACY ? LEGACY : Number(section))
      : retryKey != null ? retryButtons.get(retryKey) : focused;
    // 재배치로 떨어진 입력만 복원한다. 사용자가 이미 다른 곳으로 옮겼거나 화면/구간이 바뀌었으면 건드리지 않는다.
    if (isCurrent(token) && current === context && target && within(target, app)
      && (document.activeElement === focused || document.activeElement === document.body)
      && ((section != null || retryKey != null || within(focused, panel)) && document.activeElement !== target)) {
      target.focus();
      if (selected && target === focused) target.setSelectionRange(...selected);
    }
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

  // 제목·태그·퀴즈 가능 여부는 응답마다 다시 그린다(다른 탭에서 노트가 바뀔 수 있다). 퀴즈 상자·답은 건드리지 않는다.
  const head = el("div", { className: "concept-head" });
  function drawContext() {
    const { concept } = data;
    head.replaceChildren(el("h1", { textContent: concept.title, title: concept.title }),
      el("div", { className: "concept-tags" }, tags(concept.tags)));
    if (!busy) open.disabled = !quizReady();
  }
  drawContext();
  const onConflict = () => { open.textContent = "퀴즈 다시 받기"; };

  open.addEventListener("click", async () => {
    if (busy || current === null || current === LEGACY) return;
    busy = true;
    const mine = ++quizzes;
    const index = current;
    // 버튼을 비활성화하면 키보드 포커스가 body로 빠지므로 busy 플래그로만 중복 요청을 막는다(표시는 aria-disabled).
    setLoading(open, true);
    quizBox.replaceChildren(el("p", { className: "meta", role: "status", textContent: "이 구간에서 퀴즈를 만드는 중입니다…" }));
    try {
      const quiz = await api("/api/study/quiz", { method: "POST", body: JSON.stringify({ post_id: data.concept.id, section_index: index }) });
      if (mine !== quizzes) return;
      open.textContent = NEW_QUIZ;
      const [q] = quiz.questions;
      showQuiz(quizBox, { ...q, post: quiz.post }, async (verdict, at) => {
        if (!(await reload(verdict, at))) quizBox.append(alert("근거를 갱신하지 못했습니다. 다시 들어오면 최신 기록이 보입니다."));
      }, onConflict, { compact: true }); // 첫 답 입력으로 포커스
    } catch (err) {
      if (mine === quizzes) quizBox.replaceChildren(alert(err.message));
    } finally {
      if (mine === quizzes) {
        busy = false;
        setLoading(open, false);
      }
    }
  });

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
  layout.append(
    el("div", { className: "concept-title" },
      el("p", { className: "meta" }, el("a", { href: "#/assistant", textContent: "학습 가이드로" })),
      head),
    el("section", { className: "guide-section concept-sections" },
      el("h2", { textContent: "구간 리스트" }),
      list),
    side,
    panel);
  app.replaceChildren(layout);
}

const countText = (qs) => (qs.length ? `질문 ${qs.length}개` : "기록 없음"); // 서버가 질문별 최신 기록 1건만 준다
// 배지 모양은 기존 판단 배지 스타일을 빌린다(미완료 = 이전 미확인 점선).
const levelBadge = (level) => el("span", { className: `concept-verdict concept-level level-${level} verdict-${level === "incomplete" ? "unchecked" : level}` },
  hidden(el("span", { className: "concept-verdict-mark", textContent: LEVEL[level][0] })), LEVEL[level][1]);

const cardKey = (c) => `${c.question}\u0000${c.section?.index ?? ""}`; // 서버의 질문 카드 묶음(질문, 구간)과 같다

// 학습 점수: 서버가 계산한 노트 점수(구간 점수 평균, 100점)를 정수로 반올림해 보인다. 확인 전 구간도 50점에서 시작한다.
function drawScore(box, data) {
  const { concept, score, sections } = data;
  const counts = Object.fromEntries(LEVELS.map((v) => [v, sections.filter((s) => s.level === v).length]));
  box.replaceChildren(
    el("div", { className: "concept-score-head" },
      el("strong", { className: "concept-score", textContent: `점수 ${Math.round(score.value)} / 100` }),
      el("span", { className: `guide-status concept-state status-${concept.status}`, textContent: STATUS[concept.status] }),
      concept.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null),
    el("p", { className: "concept-score-line" }, `구간 ${score.checked}/${score.total} 확인`,
      ...LEVELS.flatMap((v) => [" · ", hidden(el("span", { className: "concept-verdict-mark", textContent: LEVEL[v][0] })),
        `${LEVEL[v][1]} ${counts[v]}`])));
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
  return el("li", { className: `concept-check verdict-${c.verdict}` },
    el("div", { className: "concept-check-head" }, verdictBadge(c.verdict),
      c.section ? el("span", { className: "meta", textContent: `구간 ${c.section.index + 1}/${c.section.total} · ${c.section.title}` }) : null),
    questionText(c),
    action,
    slot,
    el("details", {}, el("summary", { textContent: "내 답·피드백" }), ...attemptBody(c))); // 같은 질문은 최신 답 하나만(서버가 고쳐 저장)
}


function drawEvidence(box, questions, cards, empty) {
  cards.buttons.clear();
  const keys = new Set(questions.map(cardKey));
  for (const key of cards.boxes.keys()) if (!keys.has(key)) cards.boxes.delete(key); // 카드가 사라진 상자(목적 변경 등)는 버린다
  box.replaceChildren(
    el("h3", { textContent: "질문별 확인 기록" }),
    questions.length
      ? el("ol", { className: "concept-checks" }, ...questions.map((c) => questionCard(c, cards)))
      : el("p", { className: "meta", textContent: empty }));
}

// 관련 노트: 현재 노드를 항상 가운데 두고 홈 그래프의 내용 유사도 연결로 직접 이어진 노트만 둘레에 놓는다.
// 점 색은 학습 가이드와 같은 학습 점수 온도(숫자는 보이지 않는다). 상태는 읽기 이름(aria-label)에 남는다.
function graphNode(tag, props, title, score) {
  const mark = hidden(el("span", { className: "guide-temp-mark" }));
  if (typeof score === "number") mark.style.setProperty("--guide-temp", scoreColor(score));
  return el(tag, { ...props, className: `concept-graph-node ${props.className ?? ""}`.trim() },
    mark, el("span", { className: "concept-graph-label", textContent: title }));
}

function drawRelated(box, data) {
  const heading = el("h2", { textContent: "관련 Notebook" });
  const center = graphNode("span", { className: "concept-graph-center" }, data.concept.title, data.concept.score);
  const empty = !data.links_available ? "내용 유사도 연결을 계산할 수 없습니다. 홈 그래프 연결이 준비되면 보입니다."
    : !data.neighbors.length ? "내용 유사도로 직접 연결된 Notebook이 없습니다." : null;
  if (empty) {
    box.replaceChildren(heading, el("div", { className: "concept-graph is-alone" }, center),
      el("p", { className: "meta concept-graph-note", textContent: empty }));
    return;
  }
  const min = data.link_min_score ?? 0;
  // 방향: 위에서 시작해 이웃 순서대로 고르게 두고, 홈·가이드와 같은 중심 둘레 퍼뜨리기(spreadAngles)를 거친다(고른 각도는 그대로다).
  // 이웃이 둘이면 반대 방향(일직선) 대신 위쪽 좌우로 90° 벌린다: 반지름 22~36%에서 가장 작은 내각이 30° 이상이다(spreadAngles도 2개는 그대로).
  const count = data.neighbors.length;
  const angles = spreadAngles(data.neighbors.map((_, i) => (count === 2 ? -Math.PI / 2 + (i ? 1 : -1) * Math.PI / 4 : -Math.PI / 2 + (2 * Math.PI * i) / count)));
  const points = data.neighbors.map((n, i) => {
    const angle = angles[i];
    // 기준값에서는 바깥쪽, 가장 높은 점수에서는 안쪽. 중심 레이블과 점은 닿지 않는다.
    const radius = 36 - 14 * Math.max(0, Math.min(1, (n.score - min) / Math.max(0.001, 1 - min)));
    return { x: 50 + radius * Math.cos(angle), y: 50 + radius * 34 / 36 * Math.sin(angle) };
  });
  const lines = points.map((p) => svgEl("line", { x1: "50.0", y1: "50.0", x2: p.x.toFixed(1), y2: p.y.toFixed(1) }));
  const svg = hidden(svgEl("svg", { class: "graph-links", viewBox: "0 0 100 100", preserveAspectRatio: "none" }, ...lines));
  const items = data.neighbors.map((n, i) => {
    const link = graphNode("a", { href: conceptHref(n.id) }, n.title, n.learning_score);
    link.setAttribute("aria-label", `${n.title}, ${STATUS[n.status]}${n.updated_after_check ? `, ${EDITED}` : ""}`);
    const item = el("li", {}, link);
    item.style.left = `${points[i].x.toFixed(1)}%`;
    item.style.top = `${points[i].y.toFixed(1)}%`;
    return item;
  });
  box.replaceChildren(heading,
    el("div", { className: "concept-graph" }, svg, center, el("ol", { className: "concept-graph-list" }, ...items)));
}
