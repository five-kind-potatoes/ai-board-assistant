// 글 작성·수정 화면과 이미지 첨부(업로드 후 본문 커서 위치에 Markdown 삽입).
import { api, postUrl } from "./api.js";
import { app, el, formValues } from "./dom.js";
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
function fieldLabel(id, name, hint) {
  return el("label", { htmlFor: id }, el("span", { textContent: name }),
    ...(hint ? [el("span", { className: "field-hint", textContent: hint })] : []));
}

// AI 제안의 한 묶음(제목·태그·내용 점검)과 현재/추천 비교 행
function suggestionSection(heading, ...children) {
  return el("section", { className: "editor-suggestion-section", ariaLabel: heading }, el("h3", { textContent: heading }), ...children);
}

function compareRows(...pairs) {
  return el("dl", { className: "editor-compare" }, ...pairs.map(([name, value]) =>
    el("div", { className: "editor-compare-row" }, el("dt", { textContent: name }), el("dd", { textContent: value }))));
}

// AI가 고른 태그와 그 본문 근거. 근거 구절의 실재만 확인되므로 관련성 판단은 사람에게 맡긴다.
const TAG_CAUTION = "AI가 댄 근거 구절이 본문에 있는지만 확인했으니 관련성은 직접 확인하세요.";
const tagEvidence = (result, tag) =>
  result.tag_evidence?.[tag] ? [el("span", { className: "editor-tag-evidence", textContent: `근거: ${result.tag_evidence[tag]}` })] : [];

// 작성과 수정이 같은 폼을 쓴다. save(values)는 저장된 글을 돌려준다.
// twoStep(새 글): 본문만 받고, 첫 저장 동작은 AI 점검만 한다. 제목·태그를 채운 뒤 다시 저장해야 save를 부른다.
function postForm({ initial = {}, postId = null, submitLabel, save, token, twoStep = false }) {
  // 태그 입력이 이 문자열 그대로면 baseTags 배열을 쓴다: 쉼표가 든 태그(예: "C,C++")가 쪼개지지 않는다.
  let baseTags = initial.tags ?? [];
  let initialTags = baseTags.join(", ");
  const status = el("p", { className: "error", role: "alert" });
  const uploadStatus = el("p", { className: "upload-status", role: "status" });
  const body = el("textarea", { id: "p-body", name: "body", required: true, maxLength: 50000, rows: 14, value: initial.body ?? "" });
  const title = el("input", { id: "p-title", name: "title", required: !twoStep, maxLength: 200, value: initial.title ?? "" });
  const tagInput = el("input", { id: "p-tags", name: "tags", value: initialTags });
  const aiButton = el("button", { type: "button", className: "editor-ai-button", textContent: "AI 제안 받기" });
  const aiStatus = el("p", { className: "editor-ai-status", role: "status" });
  const suggestions = el("section", { className: "editor-suggestions", "ariaLabel": "AI 제안" });
  const selectedTags = new Set();
  const tagPreview = el("p", { className: "editor-tag-preview", ariaLive: "polite" });
  const tagsToSave = () => [...new Set([...(tagInput.value === initialTags ? baseTags
    : tagInput.value.split(",").map((t) => t.trim()).filter(Boolean)), ...selectedTags])];
  const updateTagPreview = () => {
    const tags = tagsToSave();
    tagPreview.textContent = `저장될 태그: ${tags.join(", ") || "없음"}${tags.length > 3 ? " · 최대 3개를 넘어 저장할 수 없습니다" : ""}`;
  };
  tagInput.addEventListener("input", updateTagPreview);
  const image = el("input", { id: "p-image", type: "file", accept: "image/png,image/jpeg,image/gif,image/webp" });
  const submit = el("button", { type: "submit", className: "editor-save", textContent: twoStep ? "AI 점검 후 저장" : submitLabel });
  const manual = twoStep ? el("button", { type: "button", className: "editor-manual", textContent: "직접 입력" }) : null;
  const stepStatus = twoStep ? el("p", { className: "editor-step-status", role: "status" }) : null;
  // 새 글은 AI 점검이나 직접 입력 전까지 제목·태그를 숨긴다(숨긴 동안 required도 끈다).
  const metaFields = el("div", { className: "editor-meta-fields", hidden: twoStep },
    fieldLabel("p-title", "제목"),
    title,
    fieldLabel("p-tags", "태그", "최대 3개, 쉼표로 구분"),
    tagInput);
  const form = el("form", { className: "editor-form" },
    metaFields,
    fieldLabel("p-body", "본문", "Markdown"),
    body,
    fieldLabel("p-image", "이미지 첨부", "PNG·JPEG·GIF·WebP, 5MB 이하 — 본문 커서 위치에 삽입"),
    image,
    uploadStatus,
    ...(twoStep ? [stepStatus, el("div", { className: "editor-actions" }, manual, submit)] : [submit]),
    status);
  let step = twoStep ? "draft" : "final";
  let checking = false;
  // focusTitle=false면 호출한 쪽이 포커스를 옮긴다(AI 결과를 먼저 보이게).
  const openMetaFields = (message, focusTitle = true) => {
    step = "final";
    metaFields.hidden = false;
    title.required = true;
    submit.textContent = submitLabel;
    submit.removeAttribute("aria-disabled"); // 직접 입력은 AI 응답을 기다리지 않는다
    manual.remove();
    stepStatus.textContent = message;
    if (focusTitle) title.focus();
  };
  manual?.addEventListener("click", () => {
    if (step !== "draft") return;
    suggestions.replaceChildren();
    aiStatus.textContent = "";
    openMetaFields("제목과 태그(0~3개)를 직접 입력하고 최종 저장을 눌러 주세요.");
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
    submit.setAttribute("aria-disabled", "true");
    stepStatus.textContent = "AI가 제목·태그와 내용을 점검하는 중… 아직 저장되지 않습니다.";
    suggestions.replaceChildren();
    try {
      const result = await api("/api/editor/suggest", { method: "POST", body: JSON.stringify(snapshot) });
      if (!isCurrent(token) || step !== "draft") return; // 이탈했거나 직접 입력으로 넘어갔다
      if (body.value !== snapshot.body) {
        stepStatus.textContent = "본문이 바뀌었습니다. 최신 본문으로 다시 AI 점검을 받아 주세요.";
        return;
      }
      title.value = result.title;
      baseTags = result.tags;
      initialTags = tagInput.value = result.tags.join(", ");
      const existing = new Set(result.existing_tags);
      const issues = el("ul", { className: "editor-issues" }, ...result.issues.map((issue) =>
        el("li", {}, el("strong", { textContent: issue.excerpt }),
          el("p", { textContent: `확인할 점: ${issue.reason}` }),
          el("p", { textContent: `수정 제안: ${issue.suggestion}` }))));
      updateTagPreview();
      const heading = el("h2", { textContent: "AI 점검 결과 · 제목·태그에 채웠습니다", tabIndex: -1 });
      const editFields = el("button", { type: "button", className: "editor-ai-button", textContent: "제목·태그 고치기" });
      editFields.addEventListener("click", () => title.focus());
      suggestions.replaceChildren(heading,
        suggestionSection("제목", compareRows(["추천", result.title])),
        suggestionSection("태그",
          el("p", { className: "meta", textContent: `추천 태그를 태그 입력에 채웠습니다. ${TAG_CAUTION}` }),
          result.tags.length ? el("ul", { className: "editor-tag-options" }, ...result.tags.map((tag) =>
            el("li", { className: "editor-tag-option" }, el("span", { className: "tag", textContent: tag }),
              el("span", { className: "meta", textContent: existing.has(tag) ? "기존 태그" : "새 태그" }), ...tagEvidence(result, tag))))
            : el("p", { textContent: "본문과 직접 관련된 추천 태그가 없습니다." }),
          tagPreview),
        suggestionSection("내용 점검",
          result.issues.length ? issues : el("p", { textContent: "지적한 내용이 없습니다. AI의 검토가 정확성을 보장하지는 않습니다." })),
        editFields);
      openMetaFields("AI 제안으로 제목·태그를 채웠습니다. 점검 결과를 확인해 고친 뒤 최종 저장을 눌러야 글이 만들어집니다.", false);
      // 좁은 화면에서 결과 패널은 폼 아래다: 제목 칸 대신 결과로 이동해 제안을 먼저 보인다.
      heading.focus();
      heading.scrollIntoView({ block: "start" });
    } catch (err) {
      if (isCurrent(token) && step === "draft") {
        stepStatus.textContent = `${err.message} 내용은 그대로 있습니다. 다시 AI 점검을 받거나 직접 입력으로 계속하세요.`;
      }
    } finally {
      checking = false;
      if (step === "draft") submit.removeAttribute("aria-disabled"); // 다음 단계 버튼은 openMetaFields가 연다
    }
  }

  aiButton.addEventListener("click", async () => {
    if (!body.value.trim()) {
      aiStatus.textContent = "AI 제안을 받으려면 본문을 먼저 입력해 주세요.";
      return;
    }
    const snapshot = { title: title.value, body: body.value, ...(postId ? { post_id: postId } : {}) };
    const currentTags = tagInput.value; // 태그도 제목·본문처럼 요청 시점 값과 비교한다
    aiButton.disabled = true;
    aiStatus.textContent = "제안을 만드는 중…";
    suggestions.replaceChildren();
    selectedTags.clear();
    try {
      const result = await api("/api/editor/suggest", { method: "POST", body: JSON.stringify(snapshot) });
      if (!isCurrent(token)) return;
      if (title.value !== snapshot.title || body.value !== snapshot.body || tagInput.value !== currentTags) {
        aiStatus.textContent = "초안이 바뀌었습니다. 최신 내용으로 다시 제안을 받아 주세요.";
        return;
      }
      const applyTitle = el("button", { type: "button", textContent: "제목 적용" });
      applyTitle.addEventListener("click", () => { title.value = result.title; title.focus(); });
      const existing = new Set(result.existing_tags);
      const tagList = el("div", { className: "editor-tag-options" });
      for (const tag of result.tags) {
        const option = el("button", { type: "button", className: "suggested-tag", textContent: tag,
          ariaPressed: "false", title: existing.has(tag) ? "기존 태그" : "새 태그" });
        option.addEventListener("click", () => {
          if (selectedTags.has(tag)) selectedTags.delete(tag);
          else selectedTags.add(tag);
          option.ariaPressed = String(selectedTags.has(tag));
          updateTagPreview();
        });
        tagList.append(el("span", { className: "editor-tag-option" }, option,
          el("span", { className: "meta", textContent: existing.has(tag) ? "기존 태그" : "새 태그" }),
          ...tagEvidence(result, tag)));
      }
      const issues = el("ul", { className: "editor-issues" }, ...result.issues.map((issue) =>
        el("li", {}, el("strong", { textContent: issue.excerpt }),
          el("p", { textContent: `확인할 점: ${issue.reason}` }),
          el("p", { textContent: `수정 제안: ${issue.suggestion}` }))));
      updateTagPreview();
      suggestions.replaceChildren(el("h2", { textContent: "AI 제안 · 적용할 내용만 선택하세요" }),
        ...(result.comment_count ? [el("p", { className: "meta", textContent: `기존 note ${result.comment_count}개를 참고했습니다. 내용은 직접 확인해 주세요.` })] : []),
        suggestionSection("제목", compareRows(["현재", snapshot.title || "없음"], ["추천", result.title]), applyTitle),
        suggestionSection("태그", compareRows(["현재", currentTags || "없음"]),
          el("p", { className: "meta", textContent: `추천 태그 · 선택하면 저장 시 추가. ${TAG_CAUTION}` }),
          result.tags.length ? tagList : el("p", { textContent: "본문과 직접 관련된 추천 태그가 없습니다." }),
          tagPreview),
        suggestionSection("내용 점검",
          result.issues.length ? issues : el("p", { textContent: "지적한 내용이 없습니다. AI의 검토가 정확성을 보장하지는 않습니다." })));
      aiStatus.textContent = "제안을 확인하고 제목·태그·본문을 직접 결정해 주세요. 내용은 자동 수정되지 않습니다.";
    } catch (err) {
      if (isCurrent(token)) aiStatus.textContent = err.message;
    } finally {
      aiButton.disabled = false;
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
      image.disabled = false;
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
    const values = formValues(form);
    values.tags = tagsToSave();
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
  const rail = el("aside", { className: "editor-rail side-rail", ariaLabel: "AI 작성 도우미" },
    el("div", { className: "side-rail-scroll" },
      el("h2", { textContent: "AI 작성 도우미" }),
      ...(twoStep
        ? [el("p", { className: "meta", textContent: "본문을 쓰고 AI 점검 후 저장을 누르면 먼저 추천 제목·태그와 내용 점검이 여기 표시되고 아직 저장되지 않습니다. 최종 저장을 눌러야 글이 만들어집니다." })]
        : [el("p", { className: "meta", textContent: "작성 중 언제든 제안을 받아 원문과 나란히 비교하세요." }), aiButton]),
      aiStatus, suggestions));
  return { form, rail, body };
}

export function renderNew(token) {
  const { form, rail } = postForm({
    submitLabel: "최종 저장",
    twoStep: true,
    token,
    save: (values) => api("/api/posts", { method: "POST", body: JSON.stringify(values) }),
  });
  app.replaceChildren(el("h1", { textContent: "글 작성" }), form, rail);
}

export async function renderEdit(id, token) {
  const post = await api(postUrl(id));
  if (!isCurrent(token)) return;
  const { form, rail, body } = postForm({
    initial: post,
    postId: id,
    submitLabel: "수정 저장",
    token,
    save: (values) => api(postUrl(id), { method: "PUT", body: JSON.stringify(values) }),
  });
  app.replaceChildren(
    el("h1", { textContent: "글 수정" }),
    el("p", { className: "meta" }, el("a", { href: `#/posts/${encodeURIComponent(id)}`, textContent: "← 수정 취소하고 글로 돌아가기" })),
    form, rail);
  const offset = takeEditPosition(id, body.value);
  if (offset !== null) {
    body.focus({ preventScroll: true });
    body.setSelectionRange(offset, offset);
    body.scrollIntoView({ block: "center" });
    requestAnimationFrame(() => {
      const line = body.value.slice(0, offset).split("\n").length - 1;
      body.scrollTop = Math.max(0, line * parseFloat(getComputedStyle(body).lineHeight || "24") - body.clientHeight / 3);
    });
  }
}
