// 독립 Agent 탭(#/agent): 질문 하나로 생각→행동→판단 루프를 실행하고 단계 기록·답·이동 링크를 보인다.
// 요청 유형·대상 Notebook 칸은 없다(2026-12-16 사용자 결정). 실행: node --experimental-vm-modules --test tests/agent_page.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { setup, all, byClass, ok } = require('./helpers/fake-dom.cjs');

const A = 'a'.repeat(24);
const byId = (root, id) => all(root, (n) => n.id === id)[0];
const take = (env, url) => {
  const i = env.pending.findIndex((p) => p.url === url);
  assert.ok(i >= 0, `요청 없음: ${url}`);
  return env.pending.splice(i, 1)[0];
};
const submit = (env) => all(env.root, (n) => n.tag === 'form')[0].listeners.submit({ preventDefault() {} });
const result = (env) => byClass(env.root, 'agent-result')[0];
const STEPS = [
  { n: 1, thought: '먼저 학습 상태를 본다', judgment: 'TCP 연결 점수가 가장 낮다', action: 'get_study_status', input: {}, status: 'ok', observation: 'Notebook 3개' },
  { n: 2, thought: '약한 구간을 본다', judgment: '연결 수립이 약하다', action: 'study_concept', input: { id: A }, status: 'ok', observation: '구간 2개' },
  { n: 3, thought: '<b>정리</b>', judgment: '', action: 'final', input: {}, status: 'final', observation: '최종 답변' }];
const DONE = { answer: '「TCP 연결」의 연결 수립부터 보세요.', grounded: true, stopped: 'final',
  actions: [{ label: '「TCP 연결」 개념 학습', href: `#/assistant/concepts/${A}`, primary: true }], sources: [{ id: A, title: 'TCP 연결' }],
  steps: STEPS, tools: ['get_study_status', 'study_concept'], errors: [], log: [] };

test('입력은 질문뿐이고 요청 유형·대상 Notebook 칸은 없으며 질문만 보낸다', async () => {
  const env = await setup('#/agent');
  assert.equal(byId(env.root, 'agent-type'), undefined);
  assert.equal(byId(env.root, 'agent-notebook'), undefined);
  assert.equal(all(env.root, (n) => n.tag === 'select').length, 0);
  assert.equal(env.pending.length, 0); // 목록을 미리 불러오지 않는다
  byId(env.root, 'agent-question').value = ' 어떤 공부를 시작해볼까 ';
  const done = submit(env);
  const req = take(env, '/api/agent/run');
  assert.deepEqual(JSON.parse(req.opts.body), { question: '어떤 공부를 시작해볼까' });
  req.resolve(ok(DONE));
  await done;
});

test('결과는 답·주 이동 버튼·참고 Notebook과 단계별 생각/행동/판단 기록을 textContent로 보인다', async () => {
  const env = await setup('#/agent');
  byId(env.root, 'agent-question').value = 'q';
  const done = submit(env);
  take(env, '/api/agent/run').resolve(ok(DONE));
  await done;
  const cta = byClass(result(env), 'agent-action')[0];
  assert.equal(cta.href, `#/assistant/concepts/${A}`);
  assert.ok(cta.className.includes('is-primary'));
  const steps = byClass(result(env), 'agent-step');
  assert.equal(steps.length, 3);
  assert.match(steps[0].textContent, /생각: 먼저 학습 상태를 본다/);
  assert.match(steps[0].textContent, /행동: get_study_status/);
  assert.match(steps[0].textContent, /관찰: Notebook 3개 \(ok\)/);
  assert.match(steps[0].textContent, /판단: TCP 연결 점수가 가장 낮다/);
  assert.match(steps[1].textContent, new RegExp(`행동: study_concept \\{"id":"${A}"\\}`));
  assert.match(steps[2].textContent, /생각: <b>정리<\/b>/); // 마크업이 아닌 글자
  assert.equal(all(result(env), (n) => n.tag === 'b').length, 0);
  assert.doesNotMatch(env.root.textContent, /자동 분류|요청 유형/);
  assert.equal(byClass(result(env), 'agent-ungrounded').length, 0);
});

const run = async (data) => {
  const env = await setup('#/agent');
  byId(env.root, 'agent-question').value = 'q';
  const done = submit(env);
  take(env, '/api/agent/run').resolve(ok({ ...DONE, ...data }));
  await done;
  return env;
};

test('불렛 줄 답변은 목록 항목으로, 불렛이 아닌 줄은 문단으로 보인다(마크업은 글자)', async () => {
  const env = await run({ answer: '이렇게 하세요.\n- 「TCP 연결」 연결 수립 다시 읽기\n\n• 덮고 설명하기\n- <b>퀴즈</b>' });
  const answer = byClass(result(env), 'agent-answer')[0];
  assert.equal(answer.tag, 'div');
  assert.equal(all(answer, (n) => n.tag === 'p')[0].textContent, '이렇게 하세요.');
  assert.deepEqual(all(answer, (n) => n.tag === 'li').map((n) => n.textContent),
    ['「TCP 연결」 연결 수립 다시 읽기', '덮고 설명하기', '<b>퀴즈</b>']);
  assert.equal(all(answer, (n) => n.tag === 'ul').length, 1); // 빈 줄이 목록을 끊지 않는다
  assert.equal(all(answer, (n) => n.tag === 'b').length, 0);
});

test('이동 버튼은 서버가 준 첫 행동 하나만 보이고, 근거 Notebook은 별도 보조 영역에 작은 링크로 보인다', async () => {
  const B = 'b'.repeat(24);
  const env = await run({
    actions: [{ label: '바로 학습하러 가기: 「TCP 연결」', href: `#/assistant/concepts/${A}`, primary: true },
      { label: '두 번째', href: `#/posts/${B}`, primary: false }],
    sources: [{ id: A, title: 'TCP 연결' }, { id: B, title: 'UDP' }] });
  const actions = byClass(result(env), 'agent-action');
  assert.equal(actions.length, 1);
  assert.equal(actions[0].textContent, '바로 학습하러 가기: 「TCP 연결」');
  const aside = byClass(result(env), 'agent-sources')[0];
  assert.equal(aside.tag, 'aside');
  assert.match(aside.textContent, /답변 근거/);
  assert.deepEqual(all(aside, (n) => n.tag === 'a').map((n) => n.href), [`#/posts/${A}`, `#/posts/${B}`]);
  assert.equal(byClass(aside, 'agent-action').length, 0);
  assert.doesNotMatch(result(env).textContent, /두 번째/);
});

test('범용 학습 팁과 점수 안내는 추천 답 밖의 작은 보조 블록으로 보이고, 이동 추천이 없으면 보이지 않는다', async () => {
  const env = await run({});
  const tips = byClass(result(env), 'agent-tips')[0];
  assert.equal(tips.tag, 'aside');
  assert.match(tips.textContent, /학습 팁/);
  assert.match(tips.textContent, /덮고 설명/);
  assert.match(tips.textContent, /숙달 증명이 아닙니다/);
  assert.equal(all(byClass(result(env), 'agent-answer')[0], (n) => n === tips).length, 0); // 답 본문 안이 아니다
  const none = await run({ actions: [], sources: [], grounded: false, answer: '근거 부족' });
  assert.equal(byClass(result(none), 'agent-tips').length, 0);
});

test('단계 기록은 기본으로 접힌 개발자용 details 안에 있다', async () => {
  const env = await run({});
  const trace = byClass(result(env), 'agent-trace')[0];
  assert.equal(trace.tag, 'details');
  assert.ok(!trace.open);
  const summary = all(trace, (n) => n.tag === 'summary')[0];
  assert.match(summary.textContent, /개발자용 실행 기록.*3단계/);
  assert.equal(byClass(trace, 'agent-step').length, 3);
});

test('근거 부족이면 표시를 보이고 링크를 만들지 않는다', async () => {
  const env = await setup('#/agent');
  byId(env.root, 'agent-question').value = '김치찌개';
  const done = submit(env);
  take(env, '/api/agent/run').resolve(ok({ ...DONE, answer: '근거 부족', grounded: false, actions: [], sources: [], steps: STEPS.slice(2) }));
  await done;
  assert.equal(byClass(result(env), 'agent-ungrounded')[0].textContent, '근거 부족');
  assert.equal(all(result(env), (n) => typeof n.href === 'string' && n.href.startsWith('#/')).length, 0);
});

test('거절·실패 단계와 도구 오류가 보이고, 늦은 실패가 이전 성공을 남기지 않으며 중복 제출은 막는다', async () => {
  const env = await setup('#/agent');
  byId(env.root, 'agent-question').value = '공부 순서';
  const button = all(env.root, (n) => n.tag === 'button')[0];
  const first = submit(env);
  submit(env);
  assert.equal(env.pending.filter((p) => p.url === '/api/agent/run').length, 1);
  assert.equal(button.getAttribute('aria-disabled'), 'true');
  take(env, '/api/agent/run').resolve(ok({ ...DONE, grounded: false, actions: [], sources: [], stopped: 'llm_limit', steps: [
    { n: 1, thought: 't', judgment: '', action: 'get_study_status', input: {}, status: 'error', observation: '실패: DB 오류' },
    { n: 2, thought: '', judgment: '', action: '(형식 오류)', input: {}, status: 'rejected', observation: '형식 오류: JSON' }],
  errors: [{ tool: 'get_study_status', message: 'DB 오류' }] }));
  await first;
  assert.match(byClass(result(env), 'agent-errors')[0].textContent, /get_study_status: DB 오류/);
  assert.match(result(env).textContent, /형식 오류: JSON \(rejected\)/);
  assert.match(result(env).textContent, /단계 한도/);
  assert.equal(byClass(result(env), 'agent-ungrounded').length, 0); // 실패는 근거 부족과 섞지 않는다
  const second = submit(env);
  take(env, '/api/agent/run').resolve(ok({ error: { message: 'AI 장애' } }, 503));
  await second;
  assert.match(result(env).textContent, /AI 장애/);
  assert.doesNotMatch(result(env).textContent, /get_study_status/);
  assert.equal(button.getAttribute('aria-disabled'), null);
});

test('Agent는 독립 메뉴와 경로를 가진다', async () => {
  const html = fs.readFileSync('board/static/index.html', 'utf8');
  assert.match(html, /href="#\/agent" aria-label="AI Agent"/);
  const env = await setup('#/agent');
  assert.equal(env.root.dataset.view, 'agent');
  assert.match(env.root.textContent, /AI Agent/);
});
