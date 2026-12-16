# RAG 직접 구현 노트

> **한눈에**
> - LangChain 없이 5단계를 직접 구현: 문서 변환 → 청킹 → 임베딩·색인 → 검색 → 인용 답변
> - 근거가 유사도 0.68 미만이면 LLM을 부르지 않고 "근거 부족"
> - LLM이 쓴 인용 번호는 코드가 다시 검사 (없는 번호는 삭제)
> - 단계마다 코드(`rag/`) + 테스트(`tests/test_rag_*.py`) 한 세트, 테스트는 모두 오프라인(가짜 임베더·LLM)

## 흐름

```text
게시글(DB)
  │ 1. 문서 변환        rag/documents.py, rag/aliases.py
  ▼
Document (text + metadata)
  │ 2. 청킹             rag/chunking.py
  ▼
Chunk 여러 개
  │ 3. 임베딩 + 저장     rag/embedding.py, rag/index.py (Chroma)
  ▼
벡터 DB
  │ 4. 검색             rag/retrieve.py: 질문 임베딩 → 코인 필터 → 임계값 → top-k
  ▼
근거 chunk
  │ 5. 프롬프트 + 답변   rag/prompt.py, rag/llm.py, rag/ask.py, rag/service.py
  ▼
POST /api/rag/ask (Agent에서는 로컬 tool ask_board로 호출)
```

## 단계별 핵심 결정

| 단계 | 결정 | 이유 | 약점 |
| --- | --- | --- | --- |
| 1 문서 변환 | 제목·코인(별칭 포함)·태그·출처·작성일을 텍스트 머리말로, 같은 정보를 metadata에도 | 텍스트 = 의미 검색, metadata = 정확한 필터·인용 | 별칭 사전(`aliases.py`)에 없는 코인 이름은 못 찾음 |
| 2 청킹 | 최대 500자, 문장 경계, 1문장 겹침, chunk마다 머리말 반복, 댓글은 본문과 따로 | 잘린 chunk도 "무슨 글의 일부인지" 알게, 의견(댓글)과 사실(본문) 분리 | 문장 분리가 마침표 기준이라 표·목록은 거칠게 잘림 |
| 3 임베딩·색인 | `gemini-embedding-2` 768차원, 배치·재시도, 내용 해시 같으면 건너뜀, 컬렉션 이름에 모델+차원 | 무료 한도 절약, 모델을 바꿔도 옛 벡터와 섞이지 않음 | 모델 변경 시 전체 재색인 (`--full`) |
| 4 검색 | 후보 2k개 → 임계값 0.68 → 댓글은 본문도 통과해야 → 글당 최대 2개 → 상위 5개. 질문에 코인이 있으면 필터(OR), 결과 없으면 필터 해제 | 한 글이 근거를 독차지하지 않게, 댓글을 사실처럼 쓰지 않게 | 날짜 필터 없음 ("이번 주"를 이해 못 함) |
| 5 답변 | 규칙은 system, 근거는 `<document>`로 감싸고 `< > &` 이스케이프, JSON 출력, 인용 번호 검증, 분당 10회 + 10분 캐시 | 프롬프트 인젝션 방어, 지어낸 출처 차단, 무료 한도 보호 | 근거 부족 판단을 LLM에도 일부 맡김 |

## 단계별 문서

| 단계 | 설명 | 상세 |
| --- | --- | --- |
| 1 | [01-documents.md](01-documents.md) 게시글 → 문서 변환 | 개념, 실제 출력 예, 한계 |
| 2~5 | 위 표 + 코드 주석(핵심 로직마다 한국어) | 측정 결과: [docs/tests/rag](../tests/rag/README.md) |

## 명령

```powershell
docker compose exec web python -m rag.index          # 바뀐 글만 색인 (수집기가 자동으로도 함)
docker compose exec web python -m rag.index --full   # 전체 재색인 (임베딩 모델을 바꿨을 때)
docker compose exec web python -m rag.tune           # 임계값 측정 (data/rag_eval.json)
docker compose exec web python -m rag.evaluate       # 질문 세트 종단 평가
```
