# rag/ : 검색 증강 생성

> **한눈에**: 게시글을 검색해 LLM 답변의 근거로 씀. **과제 7. RAG 구현**. LangChain 없이 직접 구현, 근거가 부족하면 LLM을 부르지 않음. 단계별 설계: [docs/rag/](../docs/rag/README.md)

```text
게시글(제목, 본문, 태그, 댓글) → 문서 변환 → chunk 분할 → embedding → Chroma 저장
질문 → embedding → top-k 검색 → context 구성 → LLM → 출처(게시글 ID, 제목) 포함 답변
```

| 파일 | 역할 | 상태 |
| --- | --- | --- |
| `aliases.py` | 코인 별칭 정규화 (ETH = 이더리움 = Ethereum) | 완료 |
| `documents.py` | 게시글 → Document(text + metadata) | 완료 |
| `chunking.py` | Document → chunk (500자, 문장 경계) | 완료 |
| `embedding.py`, `index.py` | 임베딩 API(gemini-embedding-2, 768차원) + Chroma 증분 색인 | 완료 |
| `retrieve.py`, `tune.py` | top-k 검색, 임계값 측정 | 완료 |
| `prompt.py`, `llm.py`, `ask.py`, `service.py` | 인용 프롬프트, Gemini 호출, 출처 검증, 호출 제한/캐시 | 완료 |
| `evaluate.py` | 질문 세트 종단 평가 | 완료 |

규칙
- 임베딩 모델은 한 번 정하면 바꾸지 않습니다. 바꾸면 전체 재색인이 필요합니다.
- 유사도가 기준보다 낮으면 "근거가 부족하다"고 답합니다.
- 정확한 숫자(시세, 개수)는 RAG가 아니라 `mcp_server/`의 tool로 답합니다.
