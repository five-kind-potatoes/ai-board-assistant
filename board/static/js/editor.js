// 글 작성·수정 화면과 이미지 첨부(업로드 후 본문 커서 위치에 Markdown 삽입).
import { api, postUrl } from "./api.js";
import { app, el, formValues, setLoading } from "./dom.js";
import { isCurrent, takeEditPosition } from "./view.js";

// 파일명을 alt로 쓴다. Markdown 문법으로 해석될 문자는 escape하고 줄바꿈은 공백으로 바꾼다.
export function markdownImage(filename, url) {
  const alt = filename.replace(/[\r\n]+/g, " ").replace(/[\\`*_{}\[\]()#+\-.!<>|~]/g, "\\$&");
  return `![${alt}](${encodeURI(url)})`;
}

function insertAtCursor(textarea, text) {
  textarea.setRangeText(text, textarea.selectionStart, textarea.selectionEnd, "end");
  textarea.focus();
}

// 레이블은 이름과 보조 안내를 나눠 입력값보다 눈에 덜 띄게 둔다.
const labelParts = (name, hint) => [el("span", { textContent: name }),
  ...(hint ? [el("span", { className: "field-hint", textContent: hint })] : [])];
function fieldLabel(id, name, hint) {
  return el("label", { htmlFor: id }, ...labelParts(name, hint));
}

// 제목·태그 한 행: 레이블과 입력칸(점검 전에는 같은 레이블과 자리표시)을 나란히 둬 점검 전후 높이가 같다.
// 입력칸 아래 보조 안내도 점검 전후 같은 자리에 둔다.
// 태그: 쉼표 입력 대신 칩·새 태그 입력. 서버 검사(posts_validation LIMITS)와 같은 한도.
const TAG_MAX = 3, TAG_LEN = 30;
const TAG_NOTE = `최대 ${TAG_MAX}개, ${TAG_LEN}자 이하 · Enter로 넣기`;
const fieldNote = (props = {}) => el("p", { className: "editor-field-note", textContent: TAG_NOTE, ...props });
const metaRow = (label, ...controls) => el("div", { className: "editor-meta-row" }, label, el("div", { className: "editor-meta-control" }, ...controls));
const metaLabel = (id, name) => el("label", { htmlFor: id, className: "editor-meta-label" }, ...labelParts(name));
const metaSkeleton = (name, ...notes) => metaRow(el("span", { className: "editor-meta-label" }, ...labelParts(name)),
  el("p", { className: "editor-skeleton-field", textContent: "AI 점검 후 채워집니다" }), ...notes);

// AI 제안 상자의 한 묶음. 상자에는 내용 수정 제안만 둔다(제목·태그는 입력칸에서 다룬다).
function suggestionSection(heading, ...children) {
  return el("section", { className: "editor-suggestion-section", ariaLabel: heading }, el("h3", { textContent: heading }), ...children);
}

// Markdown 원문에서 정확히 한 번 나타나는 구절만 치환한다. 정규화된 AI 발췌로 위치를 추측하지 않는다.
function uniquePosition(text, excerpt) {
  const at = text.indexOf(excerpt);
  return excerpt && at !== -1 && text.indexOf(excerpt, at + 1) === -1 ? at : -1;
}

// 각 변경의 위치는 검토 시점 원문 좌표로 기억한다. 적용·되돌리기는 그 구간만 바꾸므로 순서와 무관하게 한 건씩 오갈 수 있다.
// 검토 뒤 사람이 본문을 고쳤으면 위치를 추측하지 않고 멈춘다(사용자 편집을 덮지 않는다).
function issueList(issues, body, retryHint) {
  let reviewedBody = body.value;
  const changes = [];
  const delta = (c) => c.replacement.length - c.issue.excerpt.length;
  const offset = (change) => changes.reduce((at, c) => (c.applied && c.start < change.start ? at + delta(c) : at), change.start);
  const count = el("p", { className: "editor-issue-count", ariaLive: "polite" });
  const updateCount = () => {
    const applied = changes.filter((c) => c.applied).length;
    count.textContent = `적용 ${applied}건 · 미적용 ${issues.length - applied}건`;
  };
  const list = el("ol", { className: "editor-issues" }, ...issues.map((issue, index) => {
    const start = uniquePosition(body.value, issue.excerpt);
    // textarea는 CRLF·단독 CR을 LF로 저장한다: 비교·좌표·표시를 저장될 문자열 하나로 맞춘다.
    const replacement = issue.suggestion.replace(/\r\n?/g, "\n");
    const state = el("p", { className: "editor-issue-state", role: "status",
      textContent: start < 0 ? "원문에서 한 곳을 정확히 찾지 못했습니다. 본문을 직접 고쳐 주세요." : "적용 전 · 원문은 그대로입니다." });
    const item = el("li", { className: "editor-issue" },
      el("span", { className: "editor-issue-number", textContent: `변경 ${index + 1}` }),
      el("p", { className: "editor-issue-reason", textContent: `이유: ${issue.reason}` }),
      el("div", { className: "editor-diff" },
        el("div", { className: "editor-diff-before" }, el("span", { textContent: "− 원문 Markdown" }), el("pre", { textContent: issue.excerpt })),
        el("div", { className: "editor-diff-after" }, el("span", { textContent: "+ 제안 Markdown" }), el("pre", { textContent: replacement }))),
      state);
    if (start >= 0) {
      const change = { issue, replacement, start, number: index + 1, applied: false };
      changes.push(change);
      // 같은 버튼이 적용 ↔ 되돌리기로 바뀐다: 포커스가 그 자리에 남는다.
      const toggle = el("button", { type: "button", textContent: "이 변경 적용" });
      toggle.addEventListener("click", () => {
        const end = start + issue.excerpt.length;
        const overlap = !change.applied && changes.find((c) => c.applied && c.start < end && start < c.start + c.issue.excerpt.length);
        if (overlap) {
          state.textContent = `변경 ${overlap.number}과 겹쳐 적용하지 않았습니다. 그 변경을 되돌리거나 직접 고쳐 주세요.`;
          return;
        }
        const [from, to] = change.applied ? [replacement, issue.excerpt] : [issue.excerpt, replacement];
        const at = offset(change);
        if (body.value !== reviewedBody || body.value.slice(at, at + from.length) !== from) {
          state.textContent = `검토 뒤 본문이 직접 바뀌어 자동으로 바꾸지 않았습니다. ${retryHint}`;
          return;
        }
        body.setRangeText(to, at, at + from.length, "end");
        reviewedBody = body.value;
        change.applied = !change.applied;
        toggle.textContent = change.applied ? "되돌리기" : "이 변경 적용";
        state.textContent = change.applied ? "적용됨 · 아직 저장되지 않았습니다." : "되돌렸습니다 · 이 구절은 원문 그대로입니다.";
        updateCount();
      });
      item.append(toggle);
    }
    return item;
  }));
  updateCount();
  return el("div", { className: "editor-issue-review" }, count,
    el("p", { className: "meta", textContent: "AI 검토는 정확성을 보장하지 않습니다. 비교한 뒤 필요한 변경만 적용하세요." }), list);
}

// AI 점검의 구간 제목(헤딩 없는 '본문' 구간)과 note 구간 분류. 읽기 전용으로 보이고 저장 요청에 함께 보낸다.
// 서버가 저장 직전 현재 본문·note 지문으로 다시 거르므로, 그 사이 바뀐 구간의 제목은 저장되지 않는다.
function sectionReview(result) {
  const titled = result.sections ?? [], notes = result.comment_sections ?? [], reviewed = result.reviewed_comment_ids ?? [];
  const fields = {};
  if (titled.length) fields.section_titles = Object.fromEntries(titled.map((s) => [s.hash, s.title]));
  // 점검 당시 note 지문·구간 번호를 그대로 돌려보낸다(서버가 지금 note·구간과 다르면 버린다).
  // 본 note 범위도 보낸다: 그 안에서 분류가 없으면 해제, 밖(최근 10개 이전)의 기존 분류는 서버가 보존한다.
  if (notes.length || reviewed.length) {
    fields.comment_sections = Object.fromEntries(notes.map((n) => [n.comment_id, n.section
      ? { section: n.section, section_index: n.section_index, body_hash: n.body_hash } : { title: n.title, body_hash: n.body_hash }]));
    fields.reviewed_comment_ids = reviewed;
  }
  if (!titled.length && !notes.length) return { fields, view: [] };
  const items = [...titled.map((s) => `구간 ${s.index + 1} · ${s.title}`),
    ...notes.map((n) => `Sticky Memo → ${n.section ? `구간 ${n.section_index + 1} · ${n.title}` : n.title}`)];
  return { fields, view: [suggestionSection("구간 제목",
    el("p", { className: "meta", textContent: "구간 경계는 그대로 두고 제목·Sticky Memo 분류만 저장 때 함께 기록합니다." }),
    el("ul", { className: "editor-section-titles" }, ...items.map((text) => el("li", { textContent: text }))))] };
}

// 작성과 수정이 같은 폼을 쓴다. save(values)는 저장된 글을 돌려준다.
// twoStep(새 글): 본문만 받고, 첫 저장 동작은 AI 점검만 한다. 제목·태그를 채운 뒤 다시 저장해야 save를 부른다.
function postForm({ initial = {}, postId = null, submitLabel, save, token, twoStep = false }) {
  // 고른 태그 배열을 그대로 저장한다: 쉼표가 든 태그(예: "C,C++")도 문자열로 나누지 않는다.
  let selectedTags = [...new Set(initial.tags ?? [])];
  const status = el("p", { className: "error", role: "alert" });
  const uploadStatus = el("p", { className: "upload-status", role: "status" });
  const body = el("textarea", { id: "p-body", name: "body", required: true, maxLength: 50000, rows: 14, value: initial.body ?? "" });
  const title = el("input", { id: "p-title", name: "title", required: !twoStep, maxLength: 200, value: initial.title ?? "" });
  // 새 태그 입력은 이름이 없다: 폼 값 대신 추가한 칩만 저장한다.
  const tagInput = el("input", { id: "p-tags", maxLength: TAG_LEN, autocomplete: "off", value: "" });
  tagInput.setAttribute("aria-describedby", "p-tags-hint");
  tagInput.setAttribute("role", "combobox");
  tagInput.setAttribute("aria-autocomplete", "list");
  tagInput.setAttribute("aria-controls", "p-tag-options");
  tagInput.setAttribute("aria-expanded", "false");
  const options = el("ul", { id: "p-tag-options", className: "editor-tag-options", role: "listbox", ariaLabel: "기존 Page Flags", hidden: true });
  const chipList = el("ul", { className: "editor-tag-chips", ariaLabel: "고른 Page Flags" });
  const updateChipFade = () => {
    const max = chipList.scrollWidth - chipList.clientWidth;
    chipList.style.setProperty("--fade-left", chipList.scrollLeft > 1 ? "transparent" : "black");
    chipList.style.setProperty("--fade-right", chipList.scrollLeft < max - 1 ? "transparent" : "black");
  };
  chipList.addEventListener("scroll", updateChipFade);
  const onResize = () => {
    if (!isCurrent(token)) window.removeEventListener("resize", onResize);
    else updateChipFade();
  };
  window.addEventListener("resize", onResize);
  const aiButton = el("button", { type: "button", className: "editor-ai-button", textContent: "AI 제안 받기" });
  const aiStatus = el("p", { className: "editor-ai-status", role: "status" });
  // 결과가 오면 상자 자체로 포커스를 옮긴다(별도 결과 제목 없음, 상자 머리에 '수정 제안' 레이블이 있다).
  const suggestions = el("section", { className: "editor-suggestions", "ariaLabel": "AI 제안", tabIndex: -1 });
  // 태그 검사·안내. 제목·태그 행을 늘리지 않게 하단 상태 줄에 두고, 알릴 때만 채운다.
  const tagPreview = el("p", { className: "editor-tag-preview", ariaLive: "polite" });
  const PENDING_TAG = "새 Page Flag 칸의 글자를 추가하거나 지워 주세요. 그다음 저장할 수 있습니다.";
  // focusAt: 칩을 지운 뒤 포커스를 둘 칩 위치(그 자리 칩의 제거 버튼, 없으면 앞 칩, 칩이 없으면 새 태그 입력).
  function renderTags(focusAt = null) {
    chipList.replaceChildren(...selectedTags.map((tag, i) => {
      const remove = el("button", { type: "button", className: "editor-tag-remove", textContent: "×", disabled: waiting });
      remove.setAttribute("aria-label", `${tag} Page Flag 제거`);
      remove.addEventListener("click", () => removeTag(i));
      return el("li", { className: "editor-tag-chip" }, el("span", { className: "editor-tag-text", textContent: tag }), remove);
    }));
    if (focusAt !== null) (chipList.children[Math.min(focusAt, selectedTags.length - 1)]?.children[1] ?? tagInput).focus();
    if (chipList.isConnected) updateChipFade();
    if (knownTags) renderOptions();
  }
  const setTags = (list) => {
    selectedTags = [...new Set(list)];
    tagPreview.textContent = selectedTags.length > TAG_MAX ? `Page Flags ${selectedTags.length}개 · 최대 ${TAG_MAX}개를 넘어 저장할 수 없습니다` : "";
    renderTags();
  };
  // AI 대기 중에는 버튼·드롭다운이 막혀 있지만, 직접 불린 핸들러도 waiting으로 막는다.
  function tryAddTag(raw) {
    if (waiting) return false;
    const tag = raw.trim();
    const error = !tag ? "Page Flag를 입력해 주세요." : tag.length > TAG_LEN ? `Page Flag는 ${TAG_LEN}자 이하로 입력해 주세요.`
      : selectedTags.includes(tag) ? "이미 고른 Page Flag입니다." : selectedTags.length >= TAG_MAX ? `Page Flags는 최대 ${TAG_MAX}개까지 고를 수 있습니다.` : "";
    tagPreview.textContent = error;
    if (error) return false;
    selectedTags = [...selectedTags, tag];
    renderTags();
    return true;
  }
  function removeTag(index) {
    if (waiting) return;
    selectedTags = selectedTags.filter((_, i) => i !== index);
    tagPreview.textContent = "";
    renderTags(index);
  }
  const addFromInput = () => { if (tryAddTag(tagInput.value)) tagInput.value = ""; };
  let knownTags = null, activeOption = -1, optionsOpen = false;
  const closeOptions = () => {
    optionsOpen = false;
    options.hidden = true;
    tagInput.setAttribute("aria-expanded", "false");
    tagInput.removeAttribute("aria-activedescendant");
    activeOption = -1;
  };
  const renderOptions = () => {
    const matches = (knownTags ?? []).filter((tag) => !selectedTags.includes(tag) && tag.toLocaleLowerCase().includes(tagInput.value.trim().toLocaleLowerCase()));
    options.replaceChildren(...matches.map((tag, i) => {
      const option = el("li", { id: `p-tag-option-${i}`, className: "editor-tag-option", role: "option", textContent: tag });
      option.setAttribute("aria-selected", String(i === activeOption));
      option.addEventListener("mousedown", (e) => e.preventDefault()); // 입력 포커스를 유지한다
      option.addEventListener("click", () => chooseOption(tag));
      return option;
    }));
    if (activeOption >= matches.length) activeOption = -1;
    if (activeOption >= 0) tagInput.setAttribute("aria-activedescendant", `p-tag-option-${activeOption}`);
    else tagInput.removeAttribute("aria-activedescendant");
    options.hidden = !optionsOpen || !matches.length || waiting;
    tagInput.setAttribute("aria-expanded", String(!options.hidden));
  };
  const chooseOption = (tag) => {
    if (tryAddTag(tag)) {
      tagInput.value = "";
      tagInput.focus();
    }
    closeOptions();
  };
  tagInput.addEventListener("focus", async () => {
    if (waiting) return;
    optionsOpen = true;
    if (knownTags === null) {
      knownTags = []; // 한 번만 요청한다. 실패해도 새 값 입력은 계속 가능하다.
      try {
        const { posts } = await api("/api/posts");
        if (!isCurrent(token)) return;
        knownTags = [...new Set(posts.flatMap((post) => post.tags ?? []))].sort((a, b) => a.localeCompare(b));
      } catch {
        if (!isCurrent(token)) return;
        closeOptions();
        return;
      }
    }
    renderOptions();
  });
  tagInput.addEventListener("input", () => { activeOption = -1; optionsOpen = true; renderOptions(); });
  tagInput.addEventListener("blur", closeOptions);
  tagInput.addEventListener("keydown", (e) => {
    if (e.isComposing) return; // 한글 조합 확정 Enter는 그대로 둔다
    if (e.key === "Escape" && !options.hidden) { e.preventDefault(); closeOptions(); return; }
    if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !options.hidden) {
      e.preventDefault();
      activeOption = activeOption < 0 ? (e.key === "ArrowDown" ? 0 : options.children.length - 1)
        : (activeOption + (e.key === "ArrowDown" ? 1 : -1) + options.children.length) % options.children.length;
      renderOptions();
      options.children[activeOption]?.scrollIntoView({ block: "nearest" });
      return;
    }
    if (e.key !== "Enter") return;
    e.preventDefault(); // 글 저장(폼 제출) 대신 플래그를 넣는다
    if (!options.hidden && activeOption >= 0) chooseOption(options.children[activeOption].textContent);
    else { addFromInput(); closeOptions(); }
  });
  const image = el("input", { id: "p-image", type: "file", accept: "image/png,image/jpeg,image/gif,image/webp" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: twoStep ? "AI 점검하기" : submitLabel });
  const manual = twoStep ? el("button", { type: "button", className: "editor-manual", textContent: "직접 입력" }) : null;
  const stepStatus = twoStep ? el("p", { className: "editor-step-status", role: "status" }) : null;
  // 새 글은 AI 점검이나 직접 입력 전까지 제목·태그를 숨긴다(숨긴 동안 required도 끈다).
  const metaFields = el("div", { className: "editor-meta-fields", hidden: twoStep },
    metaRow(metaLabel("p-title", "제목"), title),
    metaRow(metaLabel("p-tags", "Page Flags"), el("div", { className: "editor-tag-input" }, tagInput, options), fieldNote({ id: "p-tags-hint" }), chipList));
  // 점검 전 빈 자리. 진행 중처럼 보이지 않게 정적이며, 실제 진행은 상태 문구와 aria-busy로만 알린다.
  const placeholder = twoStep ? el("div", { className: "editor-meta-placeholder" },
    metaSkeleton("제목"), metaSkeleton("Page Flags", fieldNote())) : null;
  const reviewBox = el("section", { className: "editor-review-box", ariaLabel: "수정 제안" },
    el("p", { className: "editor-review-label", textContent: "수정 제안" }),
    suggestions,
    el("p", { className: "editor-review-empty", textContent: twoStep
      ? "아직 비어 있습니다. 본문을 쓰고 AI 점검하기를 누르면 수정 제안이 항목별로 여기에 표시됩니다. 점검만으로는 저장되지 않습니다."
      : "아직 비어 있습니다. AI 제안 받기를 누르면 본문 수정 제안이 항목별로 여기에 표시됩니다." }));
  const side = el("div", { className: "editor-side" }, placeholder, metaFields, reviewBox);
  // 좁은 화면에서만 보이는 본문/검토 전환(넓은 화면은 두 열을 함께 보인다).
  const toBody = el("button", { type: "button", textContent: "본문" });
  const toReview = el("button", { type: "button", textContent: "검토" });
  const form = el("form", { className: "editor-form" },
    el("div", { className: "editor-pane-switch", role: "group", ariaLabel: "본문·검토 화면 전환" }, toBody, toReview),
    el("div", { className: "editor-main" },
      fieldLabel("p-body", "본문", "Markdown"),
      body,
      el("div", { className: "editor-attach" },
        fieldLabel("p-image", "이미지 첨부", "PNG·JPEG·GIF·WebP, 5MB 이하 — 본문 커서 위치에 삽입"),
        image,
        uploadStatus)),
    side,
    el("div", { className: "editor-footer" },
      twoStep ? stepStatus : aiStatus,
      tagPreview,
      status,
      el("div", { className: "editor-actions" }, twoStep ? manual : aiButton, submit)));
  const showPane = (name) => {
    form.dataset.pane = name;
    toBody.setAttribute("aria-pressed", String(name === "body"));
    toReview.setAttribute("aria-pressed", String(name === "review"));
  };
  showPane("body");
  toBody.addEventListener("click", () => showPane("body"));
  toReview.addEventListener("click", () => showPane("review"));
  // 필수 입력 검사에 걸린 칸이 숨은 화면에 있으면 브라우저가 알려 줄 수 있게 그 화면으로 바꾼다("invalid"는 버블링하지 않는다).
  form.addEventListener("invalid", (e) => showPane(e.target === body ? "body" : "review"), true);
  // 제안 상자로 포커스만 옮긴다. 오른쪽 열은 스크롤하지 않으므로(제안 상자만 스크롤) 상자를 맨 위로 둔다.
  const showResult = () => {
    showPane("review");
    suggestions.scrollTop = 0;
    suggestions.focus({ preventScroll: true });
  };
  let step = twoStep ? "draft" : "final";
  let sectionFields = {}; // 마지막으로 성공한 AI 점검의 구간 제목·note 분류(저장 요청에 더한다)
  let checking = false;
  // AI 제안은 요청 시점 초안 기준이라 기다리는 동안 초안을 막는다. 텍스트는 readOnly(포커스·제출 값 유지), 첨부는 disabled.
  // 첨부는 업로드 중에도 막히므로 두 이유가 모두 끝나야 푼다.
  // 하단 상태 줄에 메시지를 이어 붙일 때는 \n으로 나눈다(white-space: pre-line으로 메시지마다 새 줄).
  const WAIT_LOCK = "AI 제안을 기다리는 동안에는 편집할 수 없습니다.";
  let waiting = false;
  const lockDraft = (locked) => {
    waiting = locked;
    if (locked) closeOptions();
    title.readOnly = body.readOnly = tagInput.readOnly = locked;
    for (const item of chipList.children) item.children[1].disabled = locked;
    image.disabled = locked || uploading;
  };
  renderTags();
  // focusTitle=false면 호출한 쪽이 포커스를 옮긴다(AI 결과를 먼저 보이게).
  const openMetaFields = (message, focusTitle = true) => {
    step = "final";
    metaFields.hidden = false;
    placeholder.hidden = true;
    showPane("review");
    title.required = true;
    submit.textContent = submitLabel;
    setLoading(submit, false); // 직접 입력은 AI 응답을 기다리지 않는다
    manual.remove();
    stepStatus.textContent = message;
    if (focusTitle) title.focus();
  };
  // 두 AI 경로(새 글 점검·수정 제안)의 공통 대기 시작·끝과 결과 상자. 결과 상자 순서: 구간 제목 → (참고 note 수) → 본문 변경.
  // 저장에 더할 구간 필드(sectionFields)도 여기서만 바꾼다.
  const beginWait = () => {
    reviewBox.setAttribute("aria-busy", "true");
    lockDraft(true);
    suggestions.replaceChildren();
    sectionFields = {};
  };
  const endWait = () => {
    lockDraft(false);
    reviewBox.removeAttribute("aria-busy");
  };
  const showReview = (result, heading, retryHint) => {
    const issues = issueList(result.issues, body, retryHint);
    const review = sectionReview(result);
    sectionFields = review.fields;
    suggestions.replaceChildren(...review.view,
      ...(result.comment_count ? [el("p", { className: "meta", textContent: `기존 Sticky Memo ${result.comment_count}개를 참고했습니다. 내용은 직접 확인해 주세요.` })] : []),
      suggestionSection(heading,
        result.issues.length ? issues : el("p", { textContent: "지적한 내용이 없습니다. AI의 검토가 정확성을 보장하지는 않습니다." })));
    showResult();
  };
  manual?.addEventListener("click", () => {
    if (step !== "draft") return;
    lockDraft(false); // 직접 입력은 AI 응답을 기다리지 않는다(늦은 응답은 버린다)
    suggestions.replaceChildren();
    sectionFields = {};
    aiStatus.textContent = "";
    openMetaFields("제목과 Page Flags(0~3개)를 직접 입력하고 최종 저장을 눌러 주세요.");
  });

  // 새 글 첫 단계: AI 제안을 받아 제목·태그를 채운다. 글은 저장하지 않는다.
  async function checkDraft() {
    if (checking) return;
    if (!body.value.trim()) {
      stepStatus.textContent = "AI 점검을 받으려면 본문을 먼저 입력해 주세요.";
      return;
    }
    const snapshot = { title: "", body: body.value };
    checking = true;
    // disabled로 바꾸면 포커스가 body로 빠진다: 상태만 알리고 중복 제출은 checking이 막는다.
    setLoading(submit, true);
    beginWait();
    stepStatus.textContent = `AI가 제목·Page Flags와 내용을 점검하는 중… 아직 저장되지 않습니다.\n${WAIT_LOCK}`;
    try {
      const result = await api("/api/editor/suggest", { method: "POST", body: JSON.stringify(snapshot) });
      if (!isCurrent(token) || step !== "draft") return; // 이탈했거나 직접 입력으로 넘어갔다
      if (body.value !== snapshot.body) {
        stepStatus.textContent = "본문이 바뀌었습니다. 최신 본문으로 다시 AI 점검을 받아 주세요.";
        return;
      }
      title.value = result.title;
      setTags(result.tags); // 칩으로만 채운다(저장은 최종 저장 때)
      // 제목·태그는 오른쪽 위 입력칸에 채운다. 상자에는 구간 제목과 본문 변경만 둔다.
      openMetaFields("AI 점검 완료 · 아직 저장되지 않았습니다.", false);
      showReview(result, "내용 변경 검토", "본문을 직접 고쳐 주세요.");
    } catch (err) {
      if (isCurrent(token) && step === "draft") {
        stepStatus.textContent = err.message;
      }
    } finally {
      checking = false;
      endWait(); // 성공·실패·늦은 응답 모두 푼다(첨부는 업로드 중이면 막힌 채)
      if (step === "draft") setLoading(submit, false); // 다음 단계 버튼은 openMetaFields가 연다
    }
  }

  aiButton.addEventListener("click", async () => {
    if (!body.value.trim()) {
      aiStatus.textContent = "AI 제안을 받으려면 본문을 먼저 입력해 주세요.";
      return;
    }
    const snapshot = { title: title.value, body: body.value, ...(postId ? { post_id: postId } : {}) };
    const currentTags = JSON.stringify(selectedTags); // 태그도 제목·본문처럼 요청 시점 값과 비교한다
    aiButton.disabled = true;
    setLoading(aiButton, true);
    beginWait();
    aiStatus.textContent = `제안을 만드는 중…\n${WAIT_LOCK}`;
    try {
      const result = await api("/api/editor/suggest", { method: "POST", body: JSON.stringify(snapshot) });
      if (!isCurrent(token)) return;
      if (title.value !== snapshot.title || body.value !== snapshot.body || JSON.stringify(selectedTags) !== currentTags) {
        aiStatus.textContent = "초안이 바뀌었습니다. 최신 내용으로 다시 제안을 받아 주세요.";
        return;
      }
      // 기존 칩을 우선하고 추천 순서대로 빈 자리만 채운다. 본문 변경은 여전히 직접 선택한다.
      const merged = [...new Set([...selectedTags, ...(result.tags ?? [])])];
      const added = Math.min(merged.length, TAG_MAX) > selectedTags.length;
      setTags(merged.slice(0, TAG_MAX));
      if (merged.length > TAG_MAX) tagPreview.textContent = `Page Flags는 최대 ${TAG_MAX}개까지 고를 수 있습니다. 남은 추천은 넣지 않았습니다.`;
      aiStatus.textContent = added ? "추천 Page Flags는 선택된 칩에 넣었습니다. 본문 변경은 필요한 항목만 선택한 뒤 저장하세요."
        : "새로 넣을 Page Flags는 없습니다. 본문 변경은 필요한 항목만 선택한 뒤 저장하세요.";
      showReview(result, "내용 점검", "AI 제안 받기로 다시 점검하거나 본문을 직접 고쳐 주세요.");
    } catch (err) {
      if (isCurrent(token)) aiStatus.textContent = err.message;
    } finally {
      endWait();
      aiButton.disabled = false;
      setLoading(aiButton, false);
    }
  });

  let uploading = false;
  image.addEventListener("change", async () => {
    const file = image.files[0];
    if (!file || uploading) return;
    uploading = true;
    const data = new FormData();
    data.append("file", file);
    // 한 번에 하나만 올린다. 업로드가 끝나기 전에 저장하면 이미지 Markdown이 빠진다.
    submit.disabled = true;
    image.disabled = true;
    uploadStatus.className = "upload-status";
    uploadStatus.textContent = `${file.name} 올리는 중…`;
    try {
      const { url } = await api("/api/uploads", { method: "POST", body: data });
      insertAtCursor(body, markdownImage(file.name, url));
      uploadStatus.textContent = `${file.name}을(를) 본문에 삽입했습니다.`;
    } catch (err) {
      uploadStatus.className = "upload-status error";
      uploadStatus.textContent = err.message;
    } finally {
      uploading = false;
      submit.disabled = false;
      image.disabled = waiting; // AI 제안 대기 중이면 그쪽이 풀 때까지 둔다
      image.value = "";
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (uploading) {
      status.textContent = "이미지 업로드가 끝난 뒤 저장해 주세요.";
      return;
    }
    if (step === "draft") return checkDraft();
    if (tagInput.value.trim()) { // 넣지 않은 새 태그를 조용히 버리지 않는다
      tagPreview.textContent = PENDING_TAG;
      showPane("review");
      tagInput.focus();
      return;
    }
    if (tagPreview.textContent === PENDING_TAG) tagPreview.textContent = "";
    const values = { ...formValues(form), ...sectionFields };
    values.tags = [...selectedTags]; // 제출 직전 고른 칩 배열을 그대로 보낸다
    submit.disabled = true;
    try {
      const post = await save(values);
      if (isCurrent(token)) location.hash = `#/posts/${encodeURIComponent(post.id)}`;
    } catch (err) {
      status.textContent = err.message;
    } finally {
      submit.disabled = false;
    }
  });
  return { form, body, updateChipFade };
}

export function renderNew(token) {
  const { form, updateChipFade } = postForm({
    submitLabel: "최종 저장",
    twoStep: true,
    token,
    save: (values) => api("/api/posts", { method: "POST", body: JSON.stringify(values) }),
  });
  app.replaceChildren(el("h1", { textContent: "글 작성" }), form);
  updateChipFade();
}

export async function renderEdit(id, token) {
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const { form, body, updateChipFade } = postForm({
    initial: post,
    postId: id,
    submitLabel: "수정 저장",
    token,
    save: (values) => api(postUrl(id), { method: "PUT", body: JSON.stringify(values) }),
  });
  app.replaceChildren(
    el("h1", { textContent: "글 수정" }),
    el("p", { className: "meta" }, el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: "← 수정 취소하고 글로 돌아가기" })),
    form);
  updateChipFade();
  const offset = takeEditPosition(id, body.value);
  if (offset !== null) {
    body.focus({ preventScroll: true });
    body.setSelectionRange(offset, offset); // 문서는 스크롤하지 않고 본문 칸 안에서만 위치를 맞춘다
    requestAnimationFrame(() => {
      const line = body.value.slice(0, offset).split("\n").length - 1;
      body.scrollTop = Math.max(0, line * parseFloat(getComputedStyle(body).lineHeight || "24") - body.clientHeight / 3);
    });
  }
}
