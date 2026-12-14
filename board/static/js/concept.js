// 개념 상세(#/assistant/concepts/{id}): 노트 하나 = 개념 하나(잠정 가정). 현재 목적의 확인 기록과 한 문제 판단의 한계,
// 퀴즈(기존 /api/study/quiz·/checks), 노트 보기, 결정적 관련 노트, 버튼으로 요청하는 AI 일반 개념 추천(잠정 기본값).
import { api } from "./api.js";
import { app, el, formatDate, tags } from "./dom.js";
import { EDITED, STATUS, VERDICT, alert, conceptHref, goalLine, label, settingsLink, showQuizSession } from "./guide.js";
import { markdownBlock } from "./posts.js";
import { isCurrent } from "./view.js";

const AI_LABEL = "AI 추론 · 노트 내용 아님";

export async function renderConcept(id, token) {
  const url = `/api/study/concepts/${encodeURIComponent(id)}`;
  let data = await api(url);
  if (!isCurrent(token)) return;
  const evidence = el("section", { className: "guide-section concept-evidence" });
  const related = el("section", { className: "guide-section concept-related" });
  drawEvidence(evidence, data);
  drawRelated(related, data);

  // 판단 뒤 이 화면 데이터를 다시 불러 근거·상태를 갱신한다. 나중에 시작한 재조회만 반영해 늦은 응답·실패가 새 근거를 덮지 않게 한다.
  let reloads = 0;
  async function reload(verdict, at) {
    const gen = ++reloads;
    try {
      const next = await api(url);
      if (gen === reloads) { data = next; drawContext(); drawEvidence(evidence, data); drawRelated(related, data); }
      return true;
    } catch {
      if (gen !== reloads) return true;
      // 기록은 이미 저장됐다: 저장된 판단으로 상태만 반영한다.
      data = { ...data, concept: { ...data.concept, status: verdict === "understood" ? "checked" : "review",
        last_checked_at: at, updated_after_check: false } };
      drawEvidence(evidence, data);
      return false;
    }
  }

  const quizBox = el("div", { className: "guide-quiz" });
  const open = el("button", { type: "button", className: "editor-save concept-quiz-open", textContent: "퀴즈 받기" });
  let busy = false;
  // 제목·태그·목적·퀴즈 가능 여부는 응답마다 다시 그린다(다른 탭에서 목적·노트가 바뀔 수 있다). 퀴즈 상자·답은 건드리지 않는다.
  const head = el("div", { className: "concept-head" });
  const notices = el("div", { className: "concept-head" });
  function drawContext() {
    const { goal, concept } = data;
    head.replaceChildren(
      el("h1", { textContent: concept.title }),
      el("p", { className: "meta", textContent: "노트 하나를 개념 하나로 봅니다(잠정 가정). 개념 이름은 노트 제목입니다." }),
      tags(concept.tags),
      goalLine(goal));
    notices.replaceChildren(...[
      goal ? null : el("p", { className: "meta" }, "퀴즈를 받으려면 ", settingsLink("설정에서 학습 목적을 고르세요"), "."),
    ].filter(Boolean));
    if (!busy) open.disabled = !goal || !concept.quiz_available;
  }
  drawContext();
  open.addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    open.disabled = true;
    quizBox.replaceChildren(el("p", { className: "meta", textContent: "노트에서 퀴즈를 만드는 중입니다…" }));
    try {
      const quiz = await api("/api/study/quiz", { method: "POST", body: JSON.stringify({ post_id: data.concept.id }) });
      open.textContent = "퀴즈 받기";
      showQuizSession(quizBox, quiz, async (verdict, at) => {
        if (!(await reload(verdict, at))) quizBox.append(alert("근거를 갱신하지 못했습니다. 다시 들어오면 최신 기록이 보입니다."));
      }, () => { open.textContent = "퀴즈 다시 받기"; });
    } catch (err) {
      quizBox.replaceChildren(alert(err.message));
    } finally {
      busy = false;
      open.disabled = !data.goal || !data.concept.quiz_available;
    }
  });

  app.replaceChildren(
    el("p", { className: "meta" }, el("a", { href: "#/assistant", textContent: "학습 가이드로" })),
    head,
    evidence,
    el("section", { className: "guide-section concept-actions" },
      el("h2", { textContent: "확인하기" }),
      notices,
      el("div", { className: "concept-action-row" }, open,
        el("a", { href: `#/posts/${encodeURIComponent(data.concept.id)}`, textContent: "노트 보기" })),
      quizBox),
    related,
    aiTopics(url));
}

function drawEvidence(box, data) {
  const { concept, checks } = data;
  box.replaceChildren(...[
    el("h2", { textContent: "이해도 근거" }),
    el("div", { className: "post-row-meta" },
      el("span", { className: "guide-status", textContent: STATUS[concept.status] }),
      el("span", { textContent: concept.last_checked_at ? `마지막 확인 ${formatDate(concept.last_checked_at)}` : "확인 기록 없음" }),
      concept.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null),
    el("p", { className: "meta", textContent: "상태는 이 노트에서 받은 마지막 퀴즈 질문에 대한 판단입니다. 한 문제에 대한 AI 판단이며 숙달·점수가 아닙니다." }),
    el("h3", { textContent: "최근 확인 기록 (현재 목적, 최대 5개)" }),
    checks.length
      ? el("ol", { className: "concept-checks" }, ...checks.map((c) => el("li", { className: "concept-check" },
        c.section ? el("p", { className: "meta", textContent:
          `구간 ${c.section.index + 1}/${c.section.total} · ${c.section.title}` }) : null,
        el("p", { className: "guide-question", textContent: c.question }),
        el("p", { className: "meta" }, `AI 판단 · ${VERDICT[c.verdict]} · ${formatDate(c.created_at)}`,
          c.same_version === false ? " · 당시 노트와 다름" : c.same_version === null ? " · 당시 노트 버전 알 수 없음" : ""),
        el("details", {}, el("summary", { textContent: "내 답·피드백" }),
          el("p", { className: "concept-answer", textContent: c.answer }), markdownBlock(c.feedback_html)))))
      : el("p", { className: "meta", textContent: "현재 목적의 확인 기록이 없습니다." })].filter(Boolean));
}

function drawRelated(box, data) {
  box.replaceChildren(...[
    el("h2", { textContent: "관련 노트" }),
    el("p", { className: "meta", textContent: "저장된 태그와 내용 유사도 연결로 계산한 노트입니다. AI가 고른 것이 아닙니다. 다시 볼 것 → 미확인 순." }),
    data.links_available ? null : el("p", { className: "meta", textContent: "내용 유사도 연결을 계산할 수 없어 같은 태그만 사용합니다." }),
    data.related.length
      ? el("ul", { className: "concept-related-list" }, ...data.related.map((r) => el("li", {},
        el("a", { href: conceptHref(r.id), textContent: r.title }),
        el("span", { className: "guide-status", textContent: STATUS[r.status] }),
        r.updated_after_check ? el("span", { className: "guide-edited", textContent: EDITED }) : null,
        ...r.shared_tags.map((t) => el("span", { className: "tag", textContent: `같은 태그: ${t}` })),
        r.linked ? el("span", { className: "tag", textContent: "내용 유사도 연결" }) : null)))
      : el("p", { className: "meta", textContent: "관련 노트가 없습니다." })].filter(Boolean));
}

// AI 일반 개념 추천: 버튼을 누를 때만 요청한다(잠정 기본값). 결과는 링크 없는 평문이며 관련 노트와 섞지 않는다.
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
      result.replaceChildren(el("ul", {}, ...items.map((i) => el("li", { textContent: `${i.topic} — ${i.reason}` }))));
    } catch (err) {
      result.replaceChildren(el("p", { className: "meta", role: "status", textContent: err.message }));
    } finally {
      busy = false;
    }
  });
  return el("section", { className: "guide-section concept-ai" },
    el("h2", { textContent: "함께 알면 좋은 개념" }), label(AI_LABEL),
    el("p", { className: "meta", textContent: "제목·태그·학습 목적만 보고 AI가 추천합니다. 노트에 있는 내용이라는 뜻이 아닙니다." }),
    ask, result);
}
