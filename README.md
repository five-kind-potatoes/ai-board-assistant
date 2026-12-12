# 🥔 감자밭 협업 AI 매니저
다정다감(다정한 다섯 감자들, five-kind-potatoes) 팀의 협업 도우미예요. GitHub 기록과 감자밭 회고를 함께 읽고, 협업이 잘 굴러가도록 조언과 리포트를 줘요.

개발 계획과 설계는 [docs/development-plan.md](docs/development-plan.md)에 있어요.

## 기술 스택
HTML/CSS/JavaScript · Flask · MongoDB · OpenAI 임베딩 API

## 시작하기

### 1. 준비물
- Python 3.10 이상
- MongoDB

Mac에서는 Homebrew로 MongoDB를 설치하고 실행할 수 있어요.
```bash
brew tap mongodb/brew
brew install mongodb-community
brew services start mongodb-community
```

### 2. 프로젝트 세팅
```bash
git clone https://github.com/five-kind-potatoes/ai-board-assistant.git
cd ai-board-assistant

python3 -m venv .venv          # 가상환경 만들기
source .venv/bin/activate      # 가상환경 켜기 (프롬프트 앞에 (.venv)가 붙어요)
pip install -r requirements.txt

cp .env.example .env           # 환경 변수 파일 만들기
```

### 3. 실행
```bash
source .venv/bin/activate
python app.py
```
브라우저에서 http://127.0.0.1:5001 을 열어요.

처음 실행하면 팀원 감자 5명(Hailey, Lee, Brian, Jay, Ron)이 자동으로 심어져요. 오른쪽 위에서 "나는 OO"를 고르고, **설정**에서 프로젝트 주제와 발표일을 입력하세요.

> macOS에서는 5000번 포트를 AirPlay가 쓰고 있어서 5001번 포트를 써요.

### VS Code 팁
`Cmd+Shift+P` → **Python: Select Interpreter**에서 `.venv`를 고르면 import 경고가 사라져요.

## 코드 구조
요청은 **routes → services → repositories → MongoDB** 순서로 흘러요.
- **routes/**: 요청을 읽고 검사한 뒤, 결과를 JSON으로 돌려줘요. DB를 직접 건드리지 않아요.
- **services/**: 쿼리 하나로 끝나지 않는 규칙을 모아요. 단순 조회는 routes에서 repositories를 바로 불러도 돼요.
- **repositories/**: MongoDB 쿼리만 있어요. Flask를 모르는 순수 함수라서 AI 에이전트 도구나 테스트에서도 그대로 써요.

## 환경 변수 (`.env`)
| 이름 | 설명 | 기본값 |
|---|---|---|
| `MONGO_URI` | MongoDB 주소 | `mongodb://localhost:27017` |
| `MONGO_DB` | 사용할 DB 이름 | `potato_field` |
| `OPENAI_API_KEY` | OpenAI API 키 (7단계 RAG부터) | 없음 |
| `OPENAI_CHAT_MODEL` | 답변에 쓸 모델 | 없음 |
| `OPENAI_EMBED_MODEL` | 임베딩에 쓸 모델 | 없음 |

`.env`에는 API 키 같은 비밀 값이 들어가요. GitHub에 올라가지 않도록 `.gitignore`에 넣어 뒀으니 커밋하지 마세요.

## 폴더 구조
```
potato-field-manager/
├── app.py              # Flask 앱 시작점 (기능별 라우트 등록)
├── db.py               # MongoDB 연결, 인덱스, 초기 데이터
├── helpers.py          # routes에서 같이 쓰는 도구 (오류 응답, 날짜 검사 등)
├── routes/             # ① 요청과 응답: 입력 검사, JSON 응답, 화면 주소
│   ├── pages.py        #   화면(HTML)
│   ├── project.py      #   프로젝트 정보, 팀원
│   ├── records.py      #   개인 기록
│   ├── core_times.py   #   코어타임
│   ├── posts.py        #   회고 게시판 (글, 댓글)
│   └── sprints.py      #   스프린트
├── services/           # ② 여러 단계의 규칙 (예: 글을 지우면 댓글도 지운다)
├── repositories/       # ③ DB 접근: MongoDB 쿼리는 여기에만 있어요 (컬렉션별 파일)
├── requirements.txt
├── .env.example        # 환경 변수 예시
├── docs/               # 개발 계획, 설계 문서
├── templates/          # HTML 템플릿
└── static/
    ├── css/
    └── js/             # 화면별 JavaScript (fetch로 API 호출)
```
