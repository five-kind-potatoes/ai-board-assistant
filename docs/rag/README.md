# RAG 직접 구현 노트

LangChain 없이 RAG를 단계별로 직접 만들면서, 단계마다 개념, 설계 선택, 약점을 정리합니다.
각 단계는 코드(`rag/`), 이 문서, 테스트(`tests/test_rag_*.py`)가 한 세트입니다.

```text
게시글(DB)
  │ 1. 문서 변환        rag/documents.py, rag/aliases.py
  ▼
Document(text + metadata)
  │ 2. 청킹             rag/chunking.py
  ▼
Chunk 여러 개
  │ 3. 임베딩 + 저장     rag/embedding.py, rag/index.py (Chroma)
  ▼
벡터 DB
  │ 4. 검색             질문 임베딩 → top-k → 메타데이터 필터 → 점수 임계값
  ▼
근거 chunk
  │ 5. 프롬프트 + 답변   인용(게시글 ID, 제목) 포함 프롬프트 → LLM → 답변 / "근거 부족"
  ▼
POST /api/rag/ask
```

단계 2~5의 상세 설명은 코드 주석(핵심 로직마다 한국어)과 측정 결과 문서([docs/tests/rag](../tests/rag/README.md))에 있습니다.

| 단계 | 문서 | 상태 |
| --- | --- | --- |
| 1 | [01-documents.md](01-documents.md) 게시글 → 문서 변환 | 완료 |
| 2 | 청킹 (`rag/chunking.py`) | 완료, 테스트 요약은 [docs/tests/rag](../tests/rag/README.md) |
| 3 | 임베딩 + Chroma (`rag/embedding.py`, `rag/index.py`) | 완료 |
| 4 | top-k 검색 + 임계값 (`rag/retrieve.py`) | 완료 |
| 5 | 인용 프롬프트 + 답변 API (`rag/ask.py`) | 완료 |

테스트는 모두 오프라인으로 돕니다. LLM과 임베딩 호출은 3단계부터 가짜(mock)로 바꿔 끼울 수 있게 만듭니다.
