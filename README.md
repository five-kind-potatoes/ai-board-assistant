# ai-board-assistant

> RAG · MCP · Agent 기반 AI 게시판 도우미
> 프로젝트별 Markdown 학습 노트를 모아 키워드·관련 글·태그·짧은 설명을 제안하고 내용 점검을 돕는 AI 게시판 도우미 (서비스 이름 미정)

<!-- 한 줄 소개 / 대표 스크린샷 자리 -->

---

## 목차

1. [프로젝트 소개](#1-프로젝트-소개)
2. [사용 기술](#2-사용-기술)
3. [실행 방법과 환경 변수](#3-실행-방법과-환경-변수)
4. [웹 화면 설명](#4-웹-화면-설명)
5. [API 목록](#5-api-목록)
6. [데이터 구조](#6-데이터-구조)
7. [RAG 구현 방식](#7-rag-구현-방식)
8. [MCP tool 목록](#8-mcp-tool-목록)
9. [Agent 처리 흐름](#9-agent-처리-흐름)
10. [통합 시나리오 실행 결과](#10-통합-시나리오-실행-결과)
11. [테스트 질문 5개와 결과](#11-테스트-질문-5개와-결과)
12. [구현하며 배운 점](#12-구현하며-배운-점)
13. [한계점과 개선 아이디어](#13-한계점과-개선-아이디어)

---

## 1. 프로젝트 소개

<!-- 서비스 개요와 실제 구현 결과는 구현 후 기록 -->

서비스 방향과 과제 필수 기능의 관계는 [기획 문서](docs/PLAN.md)에 정리했다. 기획은 구현 증거와 구분한다.

새 화면의 디자인 기준은 [디자인 가이드](docs/DESIGN.md)에 정리했다. Pretendard 웹폰트는 `board/static/fonts/`에서 자체 제공한다.

## 2. 사용 기술

| 구분 | 기술 |
|---|---|
| Frontend | HTML·CSS·JavaScript + fetch (게시판 기본 화면 구현) |
| Backend | Flask (게시판 API 구현) |
| Database | MongoDB (`posts` 컬렉션, note는 게시글 안 `comments` 배열) |
| Markdown | markdown-it-py — 원문 HTML은 escape, `javascript:` 링크 차단. Notion `<aside>` 블록만 속성 없는 `<aside>`로 표시 |
| 수식 | mdit-py-plugins 0.7.0으로 `$...$`·`$$...$$`를 구분하고 KaTeX 0.19.1로 표시. KaTeX 파일·폰트는 `board/static/vendor/katex/`에 포함(MIT) |
| 다이어그램 | Mermaid 12.4.1 (`board/static/vendor/`에 포함, MIT). mermaid 코드블록이 있는 글에서만 불러옴 |
| LLM API | Gemini `gemini-3.5-flash-lite` (구현·확인) |
| Embedding | Gemini `gemini-embedding-2`, 768차원 (구현·확인) |
| Vector Store | Chroma (구현·확인) |

## 3. 실행 방법과 환경 변수

### 실행 방법

```bash
# 설치 (Python 3)
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# 환경 변수 (MongoDB가 실행 중이어야 함)
cp .env.example .env

# seed data 적재 — 아직 없음

# ID가 없는 기존 note에 ID 붙이기(note 수정·삭제 전 한 번). 내용·작성자·작성 시각은 그대로, 다시 실행해도 같은 결과
# 출력 예: "note ID 추가: 글 2개, note 3개". 실행 중 note가 바뀐 글은 건너뛰고 실패로 끝나므로 다시 실행한다
.venv/bin/flask --app board note-ids

# RAG 초기 색인·복구: 서버가 꺼진 상태에서 실행하고 성공 결과를 확인
.venv/bin/flask --app board rag-reindex
# 실행 중인 서버와 별도 재색인 명령에서 같은 Chroma 폴더를 동시에 열지 말 것

# 색인 완료 후 서버 실행 → http://127.0.0.1:5001 (로컬 .env 설정 사용)
.venv/bin/python run.py

# 테스트: MongoDB 없이 실행되는 테스트만 돌고 나머지는 skip
.venv/bin/python -m pytest
# 실제 MongoDB 테스트 포함 (임시 DB를 만들고 끝나면 삭제)
TEST_MONGO_URI=mongodb://127.0.0.1:27017 .venv/bin/python -m pytest
# 화면 테스트 — Node.js 18 이상, 추가 설치 없음. 성능 시간 상한 테스트는 병렬 CPU 경합을 피하도록 파일을 순차 실행
node --experimental-vm-modules --test --test-concurrency=1 tests/*.test.cjs
```

로컬에 MongoDB가 없다면 Docker 예: `docker run -d --name ai-board-mongo -p 127.0.0.1:27017:27017 mongo:7` (같은 이름·포트가 이미 있으면 새로 만들지 말고 기존 것을 사용).

### 환경 변수

| 이름 | 설명 |
|---|---|
| `MONGO_URI` | MongoDB 주소. 기본값 `mongodb://127.0.0.1:27017` |
| `MONGO_DB_NAME` | DB 이름. 기본값 `ai_board` |
| `UPLOAD_DIR` | 업로드 이미지 저장 폴더. 기본값 `instance/uploads` (Git 제외, 서버를 다시 켜도 유지) |
| `TEST_MONGO_URI` | 테스트 전용. 설정하면 DB 테스트를 실행 |
| `GEMINI_API_KEY` | RAG embedding·답변용 API 키. 없으면 AI 질문·학습 가이드 질문·퀴즈는 503으로 안내 |
| `RAG_CHROMA_DIR` | Chroma 저장 폴더. 기본값 `instance/chroma` (Git 제외) |
| `RAG_MIN_SCORE` | 조각별 근거 기준. 기본값 `0.64` (글 4개로 정한 임시값) |
| `INTEREST_SIMILAR_MIN` | 관심사 유사 매칭 cosine 기준. 기본값 `0.87` (합성 용어 쌍으로 정한 위임 결정, `docs/LEARNING_GUIDE_UI.md`) |

## 4. 웹 화면 설명

### 홈 노트 그래프
기본 주소(`#/`). 넓은 화면에서 왼쪽은 `Note it. Own it.` 제목(Bodoni Moda SC)과 작성 링크를, 오른쪽은 저장된 글의 노드 그래프를 보여 준다. 노트 개수와 조작 안내는 그래프 쪽에 작게 표시한다. 왼쪽 영역은 향후 AI 질문·추천 기능을 넣을 자리다. 상단 메뉴는 크기가 고정된 아이콘이며, 현재 메뉴와 호버·키보드 포커스는 은은한 글로우로 구분한다. 점을 클릭하거나 Tab으로 이동해 Enter를 누르면 상세 화면으로 간다. 노드 점은 학습 가이드와 같은 학습 점수 온도 색(낮음 붉음 → 높음 푸름, 점수 숫자는 보이지 않음)이고, 마우스를 올리거나 키보드로 포커스하면 점이 커지고 레이블이 그래프 왼쪽의 청색에서 오른쪽의 보라색으로 달라지는 강조색으로 빛난다. 모든 노드 제목은 늘 보이며, 연결선 위에 흐릿한 검은 바탕으로 그린다. AI 추천 연결선은 **시험 적용** 중이다.

- 글마다 저장된 본문 조각 벡터의 평균으로 내용 유사도(cosine)를 계산한다. note 조각은 쓰지 않는다.
- 각 글을 가장 비슷한 글 하나와 잇고, 같은 쌍은 선 하나로 합친다. 점수 `0.80` 미만은 잇지 않는다(`board/graph_links.py`의 `MIN_SCORE`, 글 4개로 정한 임시값).
- 요청마다 Chroma에 저장된 벡터로 계산한다. Gemini를 부르지 않고 결과도 저장하지 않는다. 벡터가 없는 글은 선 없이 점만 보인다.
- 배치는 연결에 따른다(`board/static/js/graph_layout.js`, 의존성 없는 힘 기반 배치).
  - 연결된 점끼리 당기고(점수가 높을수록 더 가깝게), 모든 점끼리 밀어내며, 가운데로 약하게 끈다. 연결 없는 점은 따로 떨어진다.
  - 무작위 없이 목록 순서로 시작해 고정 횟수만 계산하므로 같은 데이터면 같은 위치다. 처음 그릴 때 움직이지 않는다.
  - 좌표는 원점(점들의 경계 상자 가운데) 중심이다. 화면에서는 오른쪽 그래프 영역 가운데에서 뷰포트 10%만큼 위·왼쪽(피봇, `graph_layout.js`의 `PIVOT_SHIFT`)에 원점을 그린다. 피봇은 화면 밖이나 헤더 아래로 가지 않는다.
  - 처음 크기는 점·레이블 전체가 오른쪽 그래프 영역 크기에 드는 맞춤 배율이다. 창 크기가 바뀌면 배치는 그대로 두고 맞춤 배율과 피봇만 다시 계산한다.
  - 그래프는 화면 전체 층에 그려져 화면 가장자리에서만 잘린다. 왼쪽 콘텐츠·노트 수 안내·헤더가 그래프보다 위에 있고, 그래프의 빈 곳은 클릭을 가로채지 않는다.
- 홈은 화면 높이에 맞춰 페이지 스크롤이 없다(다른 화면은 그대로 스크롤된다).
- 홈 화면 어디서든 휠(트랙패드 핀치 포함)을 움직이면 피봇을 기준으로 0.5~3배 확대·축소한다.
  - 점 사이 거리만 바뀌고 점·레이블 크기는 그대로다. 화면 밖으로 나간 점은 잘린다(드래그 이동 없음).
- 글 목록과 연결을 함께 받아 한 번만 배치한다. 연결 API가 실패하면 선 없이 밀어내기만으로 펼친다.
- 점수가 높을수록 선이 밝다. 선은 클릭을 받지 않는다. 목록 순서(Tab 순서)와 클릭·Enter 이동은 그대로다.
- 연결은 검증된 관계가 아니라 내용 유사도 추천이다. 그래프 오른쪽 위에 `선: AI 추천 연결 (내용 유사도)`로 표시한다.

### 게시글 목록
상단 '목록'(`#/list`). 제목·작성자·작성일·note 수·태그를 카드 목록으로 보여 준다.

### 게시글 상세
<!-- 스크린샷 + 설명 -->
Markdown 본문을 표시한다. ```` ```mermaid ```` 코드블록은 다이어그램 이미지로 바꾸고(원문은 '다이어그램 원문'에서 확인), 문법 오류면 오류 메시지와 원문을 보여 준다. Notion에서 복사한 `<aside>` … `</aside>` 블록은 상자로 표시한다. '수정'은 수정 화면(`#/posts/<id>/edit`)으로 가고, '삭제'는 확인 창에서 승인하면 글과 note를 지운 뒤 홈으로 돌아간다. 수정한 글은 작성일 옆에 수정 시각이 보인다. Python·JavaScript·JSON·Bash 등 언어를 적은 코드블록은 문법 색을 입히고, 언어가 없거나 모르는 언어면 원문 그대로 보여 준다. 화면 아래 note는 글을 읽으며 남기는 짧은 기록(보충 설명, 질문, 정정할 점)이다. note도 글 본문과 같은 규칙으로 Markdown·수식·Mermaid를 표시한다. 원문 HTML은 escape하며, 예외로 Notion `<aside>` 블록과 속성 없는 `<br>`, `<br/>`, `<br />`(대소문자 무관)만 허용한다. 코드 안의 `<br>`은 글자로 남는다. 넓은 화면에서는 본문을 가운데 좁은 읽기 폭으로 두고 양옆을 비워 둔다.

### 게시글 작성
<!-- 스크린샷 + 설명 -->
'이미지 첨부'로 PNG·JPEG·GIF·WebP(5MB 이하)를 올리면 본문 커서 위치에 `![파일명](/uploads/…)`이 들어간다. 게시글 태그는 최대 3개까지 저장할 수 있다. 작성·수정·note 화면에는 작성자 입력이 없다. 로그인 전이므로 새 글과 note는 서버가 작성자를 `unknown`으로 기록하고, 글을 수정해도 원래 작성자는 바뀌지 않는다(예전처럼 API에 `author`를 직접 보내면 그 값을 쓴다).

작성·수정 중 본문을 입력하고 **AI 제안 받기**를 누르면 기존 게시글의 태그 목록을 참고한 태그 최대 3개(기존/새 태그 구분), 명사 위주의 8자 이내 제목, 본문 오류 가능성과 수정 제안을 보여 준다. 수정 추천은 해당 글의 최근 note 최대 10개도 참고한다. 제목은 적용 버튼을 눌러야 바뀌고 태그는 선택한 것만 저장할 때 추가된다. 내용 점검은 원문을 바꾸지 않으며 작성자가 직접 수정한다. AI의 지적과 note의 내용은 사실 확정이 아니다. `GEMINI_API_KEY`가 없으면 제안 API는 503을 반환한다.

### 학습 가이드
상단 반짝임 아이콘(`#/assistant`, 접근성 이름 `학습 가이드`)에서 연다. 일반 개념 설명은 노트 상세의 AI 질문 패널에서 한다.

- **학습 목적:** 상단 마지막 아이콘 `학습 설정`(`#/settings`)에서 기술 면접·시험·지식 확장 중 고르는 서비스 전역 설정이다. 가이드에는 현재 목적과 설정 링크만 보인다.
- **관심사:** 같은 `학습 설정`에서 관심사마다 이름과 선택 키워드(쉼표 구분, 0개 이상)를 직접 쓰고 `관심사 저장`으로 목적과 따로 저장한다. 노트 태그로 자동으로 채우지 않는다. 상한(관심사 12개, 키워드 10개, 이름 40자·키워드 30자)은 구현 기본값이다.
- **학습 가이드 노드:** 학습 우선순위(점수 낮은 순) 상위 5개를 연결선과 점으로 보인다. 점 색은 그 노트 학습 점수의 '온도'(낮음 붉음 → 50 중간색 → 높음 푸름, 실제 온도 아님)이고 `NN점`을 함께 쓴다. '현재 확인 상태' 링은 전체 노트 점수 평균 온도다. 상태 글자는 노드에 쓰지 않는다(화면 낭독용 이름에 유지). 레이블 간·점과의 겹침을 피하고, 나머지 노트는 접힌 목록에 둔다.
- **개념 상세(`#/assistant/concepts/{id}`):** 왼쪽에는 현재 노트의 구간별 판단·질문 기록 수를 블록으로 보인다. 블록을 누르면 오른쪽(모바일에서는 하단) 상세창에서 해당 구간의 질문 기록·같은 질문 다시 답하기·이 구간 새 퀴즈·노트 위치로 이동을 이용한다. 노트 변경으로 현재 구간 목록에서 사라진 과거 기록도 별도 블록에서 읽을 수 있다(새 퀴즈·위치 이동은 없음). 오른쪽 기본 영역은 이해도 점수(확인한 구간만 계산), 직접 연결된 관련 노트 그래프, 링크 없는 AI 개념 추천이다. 점수와 마지막 판단은 노트 전체의 숙달 판정이 아니다.
- **관심사별 전체 방향:** 히어로 제목은 관심사 이름이다(4개 이상이면 앞 3개 + `외 N`, 없으면 `관심사를 정해 주세요`). 노트는 ① 태그가 관심사 이름·키워드와 같거나(정규화 후) 제목에 그 말이 들어 있으면 직접 일치, ② 아니면 용어와 노트 태그·제목의 embedding 유사도가 기준(0.87) 이상이면 유사 일치(맞은 단어를 보임)로 그 관심사에 넣는다(2026-12-15 사용자 요청으로 유사 일치 추가). 관심사마다 카드 하나에 노트 수·상태별 개수 점, 용어 칩(●직접·◐유사·○노트 없음), `다음에 볼 노트`(다시 볼 것 → 미확인 앞 3개), 카드 안 ‘AI 제안 · 노트 내용 아님’ 칩(링크 없음), 접힌 매칭 노트를 보인다. ‘노트 없음’은 두 기준 모두에서 찾지 못했다는 뜻이다. embedding이나 AI가 실패해도 직접 일치 분석과 그래프는 그대로다. 점수·백분율·충분 판정은 만들지 않는다.
- **노트에 질문하기(RAG, `#/ask`):** 헤더의 `노트 질문` 아이콘 화면에서 물으면 게시글에 근거한 답변과 참고 글 링크(학습 상태 포함), 근거 부족, 별도 ‘AI 제안 기준 · 노트 내용 아님’을 보인다(학습 가이드 하단에서 옮김).
- **상태 의미:** `미확인`·`최근 퀴즈 이해함`·`다시 볼 것`. 노트 작성만으로 이해했다고 판정하지 않으며, ‘최근 퀴즈 이해함’도 질문 하나에 대한 AI 판단이지 노트 전체 숙달은 아니다. 확인 뒤 제목·본문을 고치면 `확인 후 수정됨`을 붙인다.
- **퀴즈와 기록:** Markdown h1~h6 제목(코드 펜스 내부 제외)과 2,400자 상한으로 노트 구간을 나눈다. 개념 상세의 각 구간 블록에서 한 문제씩 새 퀴즈를 받고 그 구간 원문에 비춰 판단한다. 기존 `/api/study/quiz`의 `section_index` 없는 최대 3문항 회전 세션도 API 호환용으로 유지한다. 같은 버전일 때 같은 질문에 다시 답하면 그 질문의 저장된 최신 기록을 고친다(이전에 쌓인 중복 기록은 지우지 않고 화면·점수에는 질문별 최신 1건만). 새 퀴즈는 그 노트에서 이미 낸 질문(미응답 포함)을 다시 내지 않는다. 노트마다 100점 학습 점수(구간 50점 시작, 고유 질문 +10, 현재 판단 부분 이해 −10·아직 아님 −20, 구간 평균)를 보이고 점수 낮은 순으로 추천한다(자세히 [아키텍처 7절 학습 점수](docs/ARCHITECTURE.md#학습-점수-2026-12-15-사용자-확정-구현)). 기록(`study_checks`)은 RAG 색인·note와 분리하며, RAG 본문 조각은 같은 구간 안에서만 더 잘게 나뉜다.
- **변경 중 보호:** 퀴즈 질문·노트 버전·목적은 서버 서명값으로 묶는다. 판단 중 노트·목적이 바뀌면 기록 없이 거부한다. 서버를 다시 켜면 열린 퀴즈를 다시 받아야 한다.

상태 규칙·API는 [아키텍처 7절](docs/ARCHITECTURE.md#7-학습-가이드-1차-설계)의 1차 기본값을 따른다(사용자 승인 전). 3차 그래프(A)·관심사 기준 전체 방향(B)·개념 상세(C)를 구현했다(사용자 시각 검토 전).

### 글 상세 AI 질문 패널
- **AI 설명:** `/api/explain`은 검색 없이 일반 설명을 만든다. 현재 글의 제목·태그는 용어 해석 힌트로만 쓰며 본문·note는 읽지 않는다. 노트 근거 답변은 학습 가이드(`/api/study/ask`)가 맡는다.
- **note 초안:** `AI 설명을 note로 저장`을 누르면 `/api/explain/note-draft`가 **기존 질문·AI 답변만으로** 제목·요점을 요약한다. 별도 단계에서 본문은 중복 내용의 위치(제목 절 또는 행)를 찾는 데만 사용하며 새 요점을 추가하지 않는다.
- **확인 후 저장:** Markdown 미리보기를 보고 `이 내용으로 note 저장`을 눌러야 `AI` 작성자로 저장된다(최대 5000자). 기존 note는 변경하지 않는다. AI note는 수정 추천에 참고하지만 RAG 검색 근거에서는 제외한다. 초안·저장 실패 시 설명과 재시도 버튼을 유지한다.

## 5. API 목록

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts` | 게시글 목록 조회 (구현) |
| GET | `/api/posts/<id>` | 게시글 상세 조회 — Markdown 원문 `body`와 렌더링한 `body_html` (구현) |
| POST | `/api/posts` | 게시글 작성 (구현) |
| PUT | `/api/posts/<id>` | 게시글 수정 — 작성과 같은 필드·검증, ID·작성일·note 유지, `updated_at` 기록. `author`를 보내지 않으면 원래 작성자 유지 (구현) |
| DELETE | `/api/posts/<id>` | 게시글 삭제 — 성공 시 204 (구현) |
| POST | `/api/posts/<id>/comments` | note 작성 — 경로·필드 이름은 호환을 위해 `comments` 유지. 응답·상세의 각 note는 `id`, `author`, 원문 `body`, 글 본문과 같은 변환기로 만든 `body_html`, `created_at`, `updated_at`(수정 전 `null`). ID 없는 기존 note는 `flask note-ids` 전까지 `id`가 `null` (구현) |
| POST | `/api/explain/note-draft` | 질문·설명·글 ID를 받아 본문과 비교한 Markdown note 초안과 렌더링 HTML 반환. 저장하지 않음 (구현) |
| PUT | `/api/posts/<id>/comments/<note_id>` | note 수정 — `{"body"}`만 받는다(작성과 같은 5000자 검증, `author` 등 다른 필드는 400). 작성자·작성 시각 유지, `updated_at` 기록, 수정한 note 반환. 글이나 note가 없으면 404 (구현) |
| DELETE | `/api/posts/<id>/comments/<note_id>` | note 삭제 — 성공 시 204, 글이나 note가 없으면 404 (구현) |
| POST | `/api/rag/ask` | `{"question":"..."}` → 근거 답변 `answer`, `answer_html`, `grounded`, `sources`(글 ID·제목)와 별도 일반 설명 `general_answer`, `general_answer_html`. 근거 부족이면 참고 글 없음 (구현; 호환용으로 유지, 현재 화면은 사용하지 않음) |
| POST | `/api/explain` | `{"question":"...", "post_id"?}` → AI 일반 설명 `answer`, `answer_html`만. 검색·embedding을 실행하지 않고 LLM만 호출(노트 상세 패널). `post_id`가 있으면 서버가 그 글의 제목·태그만 읽어 해석 힌트로 넣는다(제목·태그를 요청으로 받지 않음). 입력 오류·문자열이 아니거나 빈 `post_id`는 400, 조회할 수 없는 글 ID는 404, LLM 꺼짐·실패·빈 답변·DB 장애는 503 (구현; Gemini 실호출 미확인) |
| GET·PUT | `/api/study/profile` | 학습 목적 조회(`{"goal", "interests"}`)·저장(`{"goal"}`). 값은 `interview`·`exam`·`expand`, 미설정이면 `null`. 허용 밖 값 400 (구현) |
| GET | `/api/study/status` | `{"goal", "notes": [{"id", "title", "status", "last_checked_at", "updated_after_check", "quiz_available", "score"}]}` 학습 우선순위 순(점수 낮은 순 → 상태 → 최신순). `status`는 `unchecked`·`checked`·`review` (구현) |
| GET | `/api/study/direction` | 관심사 기준 전체 방향 → `{"goal", "interests": [{"name", "terms", "notes", "status_counts", "uncovered_terms", "review"}], "unmatched_count", "new_topics": [{"interest", "topic", "reason"}]}`. 노트 `match`는 `{term, by: tag\|title}` 또는 `{term, by: "similar", matched}`. 매칭은 직접 일치(정규화 태그·제목) → embedding 유사 일치(기준 `INTEREST_SIMILAR_MIN`, 기본 0.87, 용어 벡터는 Chroma `interest_terms` 컬렉션에 캐시) → 없음; embedding 꺼짐·실패면 직접 일치만 + `similar_error`. LLM 입력은 목적·관심사 용어·상태 개수·매칭 노트 제목뿐(본문·답·피드백 없음). 관심사 없으면 LLM 미호출. LLM 꺼짐·실패·형식 오류면 200 `topics_error`(분석 유지) (구현; Gemini 실호출 미확인) |
| PUT | `/api/study/interests` | `{"interests": [{"name", "keywords"}]}` → 정리된 `{"interests"}`. 목적을 바꾸지 않음. 빈·중복 이름, 형식 오류, 상한 초과 400·저장 불변 (구현) |
| POST | `/api/study/ask` | `{"question"}` → `/api/rag/ask`와 같은 근거 답변(`answer`, `answer_html`, `grounded`, `sources`) + 각 참고 글 `status` + `goal_suggestion`(`_html`) 또는 `suggestion_error`. 일반 설명 없음 (구현; Gemini 실호출 미확인) |
| GET | `/api/study/concepts/<id>` | 개념 상세 → `{"goal", "concept", "checks", "related", "links_available", "sections", "score", "questions", "neighbors"}`. `score`는 `{value, checked, total}`, `sections[].score`는 구간 점수, `questions`·`checks`는 질문별 최신 1건(`checks`는 그중 최근 5개(`same_version`, 지문 없는 기록은 `null`), `related`는 같은 태그·내용 유사도 연결 노트 최대 5개(`shared_tags`, `linked`). `neighbors`는 내용 유사도로 직접 연결된 노트(`score` 유사도, `learning_score` 그 노트 학습 점수). 연결 계산 불가면 태그만 + `links_available: false`. 없는 글 404 (구현) |
| POST | `/api/study/concepts/<id>/related-topics` | AI 일반 개념 추천 → `{"items": [{"topic", "reason"}]}` 1~3개. 입력은 목적·제목·태그(본문 없음), 저장 없음. LLM 실패·형식 오류 503, 없는 글 404 (구현; Gemini 실호출 미확인) |
| POST | `/api/study/quiz` | `{"post_id"}` → `{"post", "questions": [{"question", "quiz_token", "section": {"index", "total", "title"}}]}` (기존 첫 질문 `question`·`quiz_token`도 제공). 목적 미설정 400, 없는 글 404, LLM 실패 503 (가짜 LLM 검증; Gemini 실호출 미확인) 선택 `section_index`(정수)를 주면 그 구간 한 문항만(범위 밖 409). 이 노트에서 이미 낸 질문과 같으면 최대 3번 다시 만들고, 성공한 문항만 돌려주며 하나도 없으면 409. |
| POST | `/api/study/checks` | `{"post_id", "question", "answer", "quiz_token", "section_index"}` → 201 `{"post", "verdict", "feedback", "feedback_html", "created_at"}`. 같은 질문이면 저장된 최신 기록을 고친다. 서명과 구간 불일치 400, 노트·목적 변경 409, LLM 실패·판단 형식 오류 503(기록 안 바꿈) (가짜 LLM 검증; Gemini 실호출 미확인) |
| GET | `/api/graph/links` | 홈 그래프 AI 추천 연결(시험 적용) → `{"links": [{"source", "target", "score"}], "min_score": 0.7}`. 현재 글 목록과 저장된 본문 벡터로 요청마다 계산, Gemini 호출·저장 없음. RAG가 꺼져 있으면 503 (구현) |
| POST | `/api/editor/suggest` | `{"title":"...","body":"..."}` → `title`(8자 이내), `tags`, `existing_tags`, `issues`(원문 발췌·이유·수정 제안). 글 저장/수정 없음 (구현; Gemini 실호출 미확인) |
| POST | `/api/agent/run` | 자연어 요청 기반 Agent 실행 (미구현) |
| POST | `/api/uploads` | 이미지 업로드 (multipart `file`) → `{"url": "/uploads/<무작위 이름>"}` (구현) |
| GET | `/uploads/<name>` | 업로드한 이미지 제공 (구현) |

오류 응답은 `{"error": {"code", "message"}}` 형태다. 입력 오류 400, 없는 글 404, 너무 큰 요청 413, 허용하지 않는 이미지 형식 415, DB 연결 실패 503.

## 6. 데이터 구조

<!-- 게시글/댓글 스키마, seed data 구성 -->

1차 화면·데이터 구성과 **현재 구현된 소스 파일·클래스 관계**는 [아키텍처 문서](docs/ARCHITECTURE.md)에 정리했다. 데이터 형태는 개발 중 변경 가능하다. 실습 노트북은 두 개다.

- [기본 기능 실습 노트북](notebooks/basic_board.ipynb): 입력 검사·Markdown·Flask API·이미지 업로드를 작은 셀로 확인한다. 기본 셀은 MongoDB 없이 실행되고, 마지막 DB 실습은 명시적으로 켜야 한다.
- [RAG 실습 노트북](notebooks/rag.ipynb): 현재 구현된 RAG 흐름(문서 변환 → chunk → 색인 → 검색 → 답변 → `/api/rag/ask`)을 예시 글 5개로 따라간다. 기본 셀은 Gemini·MongoDB·실제 Chroma 폴더를 쓰지 않고 임시 폴더와 가짜 embedding·LLM만 쓴다. 실제 Gemini 호출은 맨 아래 셀의 `RUN_GEMINI_EXERCISE`를 직접 `True`로 바꿀 때만 실행된다. 관찰용이며 자동 테스트나 seed 30개 기준의 재평가를 대신하지 않는다.

노트북을 실행할 때는 저장소의 `.venv`에 `ipykernel`을 설치하고 커널로 등록한다. 노트북 실행 UI가 없다면 별도로 설치한다.

```bash
.venv/bin/pip install ipykernel jupyterlab
.venv/bin/python -m ipykernel install --prefix .venv --name ai-board-assistant --display-name "Python (ai-board-assistant)"
.venv/bin/jupyter lab notebooks/basic_board.ipynb
# RAG 노트북은 같은 커널로 연다
.venv/bin/jupyter lab notebooks/rag.ipynb
```

코드는 책임별로 나눈다(화면 → HTTP API → 검증·저장소 → MongoDB·파일).

| 파일 | 역할 |
|---|---|
| `board/posts_api.py`, `board/uploads_api.py` | HTTP 요청·응답과 상태 코드만 |
| `board/posts_validation.py` | 게시글·note 입력 검증, 작성자 기본값(`unknown`) |
| `board/posts_store.py` | MongoDB 조회·변경과 응답 형태 직렬화 |
| `board/rendering.py` | Markdown·`<aside>` 렌더링, 코드블록 문법 강조(Pygments) |
| `board/image_store.py` | 업로드 이미지 형식·크기 검증과 저장 |
| `board/rag_documents.py` | 게시글 → RAG 문서·chunk 변환, 지문 |
| `board/rag_index.py` | Gemini embedding, Chroma 색인·검색, 재색인, 저장 시 색인 갱신(`RagSync`) |
| `board/term_vectors.py` | 관심사 유사 매칭용 용어·태그·제목 embedding 캐시(Chroma `interest_terms`, `post_chunks`와 별도) |
| `board/rag_answer.py`, `board/rag_api.py` | 근거 기준 적용·LLM 답변 생성, 검색 없는 일반 설명(`GeneralExplainer`) / `/api/rag/ask`·`/api/explain` HTTP 처리 |
| `board/study.py`, `board/study_store.py`, `board/study_api.py` | 학습 상태 계산·퀴즈·판단·AI 제안 LLM 호출 / 목적·확인 기록 저장(`study_profile`·`study_checks`) / `/api/study/*` HTTP 처리 |
| `board/graph_links.py`, `board/graph_api.py` | 홈 그래프 AI 추천 연결(시험 적용) 계산 / `/api/graph/links` HTTP 처리 |
| `board/static/js/*.js` | `main`(라우팅), `api`, `dom`, `view`(화면 전환 번호), `graph`, `posts`(목록·상세·삭제), `editor`(작성·수정·이미지 첨부), `mermaid`, `assistant`(상세 AI 질문 패널), `guide`(학습 가이드 화면·이해도 그래프·관심사 카드), `ask`(`#/ask` 노트에 질문하기), `concept`(개념 상세), `settings`(학습 설정) |

`tests/test_structure.py`가 API 파일의 MongoDB 직접 사용, 하위 모듈의 Flask 의존, 프런트엔드 책임 섞임을 검사한다.

## 7. RAG 구현 방식

### 문서 변환과 chunking
게시글의 제목·본문·태그와 사람 작성자 댓글을 문서로 바꾼다. 본문은 먼저 퀴즈와 같은 구간(`board/sections.py`의 `quiz_sections`: h1~h6 헤딩, 2,400자 초과 시 문장 경계)으로 나누고, 각 구간 **안에서만** 문단 기준 최대 1,200자 조각(약 200자 겹침)으로 다시 나눈다(구간을 넘는 병합·겹침 없음, 2026-12-15). 조각에는 원래 글의 ID·제목과 본문이면 구간 번호(`section_index`)·구간 제목을 남긴다. 조각 규칙 버전이 지문에 들어 있어 규칙이 바뀌면 `rag-reindex`가 모든 글을 다시 만든다.

### Embedding과 검색
`gemini-embedding-2`(768차원)로 벡터를 만들고 로컬 Chroma에 저장한다. 질문과 가까운 조각 상위 5개를 찾는다. 글을 저장·수정·삭제하거나 note를 추가·수정·삭제하면 색인도 갱신한다. 작성자가 `AI`인 note는 화면과 수정 추천에는 남기되 검색 문서에는 넣지 않는다.

### 프롬프트 구성
남은 조각만 `gemini-3.5-flash-lite`에 전달하며, 근거 밖 내용은 지어내지 말라고 지시한다. 답변은 안전한 Markdown HTML과 참고 글 ID·제목을 함께 돌려준다.

### 근거 부족 처리
유사도 `0.64` 미만은 **조각마다** 제외한다. 남은 조각이 없으면 LLM을 부르지 않고 근거 부족으로 답한다. 이 기준은 글 4개로 정한 임시값이므로 seed data 30개 이후 재평가한다. 수동 재색인은 **서버를 먼저 종료 → 명령 성공 확인 → 새로 시작** 순서로 한다. 상세 기준·검증 결과는 [RAG 테스트 기준](docs/RAG_TESTS.md)과 [아키텍처](docs/ARCHITECTURE.md#6-rag-설계--1차안)를 참고한다. 코드 흐름은 [RAG 실습 노트북](notebooks/rag.ipynb)으로 따라가 볼 수 있다.

## 8. MCP tool 목록

| Tool | 역할 | 입력 |
|---|---|---|
| | | |

### 입력값 검증
### 오류 응답
### 호출 로그

## 9. Agent 처리 흐름

<!-- 요청 이해 → 작업 판단 → tool 선택 → 실행 → 결과 확인 → 최종 답변 -->

### 요청 유형 분류
### 반복 제어 (최대 반복 횟수, 무한 반복 방지)
### 실패 처리
### 실행 로그

## 10. 통합 시나리오 실행 결과

<!-- 질문형 노트 초안 입력 → "AI로 점검" → Agent가 유사 글·MCP 상세 조회 후 제안 → 게시글 저장 -->

## 11. 테스트 질문 5개와 결과

| # | 질문 | 요청 유형 | 사용 tool | 결과 요약 |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

## 12. 구현하며 배운 점

## 13. 한계점과 개선 아이디어

- **Mermaid 색:** 검정·회색·Dusk Violet 토큰을 적용하지만, 글 원문의 `%%{init: …}%%`, `style`, `classDef` 지시는 이 테마보다 우선할 수 있다. 이런 지시로 바꾼 색은 대비를 보장하지 않는다.
- **수정·삭제 권한 없음:** 로그인이 없는 로컬 데모라 글 ID를 아는 누구나 `PUT`/`DELETE`로 수정·삭제할 수 있다. 삭제는 되돌릴 수 없고, 본문이 참조하던 업로드 이미지 파일은 지우지 않고 남긴다. note도 같은 이유로 ID를 아는 누구나 수정·삭제할 수 있다.
- **이미지 업로드:** 본문에는 `/uploads/…` 경로만 저장한다. 업로드 후 글을 저장하지 않고 나가거나 본문에서 이미지 Markdown을 지우면 파일이 폴더에 남으며, 아직 정리 기능이 없다. 형식은 파일 앞부분(시그니처)으로만 확인하고 이미지 전체를 해석·재인코딩하지 않는다.
- **Mermaid:** 페이지 CSP(`'self'`)를 완화하지 않으려고 다이어그램을 SVG 이미지로 넣는다. 그래서 다이어그램 글자를 선택하거나 클릭할 수 없고, 글꼴 차이로 줄바꿈이 원본 편집기와 조금 다를 수 있다.
