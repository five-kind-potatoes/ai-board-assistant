# data/

- `rag_eval.json`: RAG 검색 평가 질문 (`python -m rag.tune`, `python -m rag.evaluate`).
  ⚠️ 지금 질문은 예전 더미 게시글 기준입니다. 실제 수집 뉴스가 쌓이면 질문을 새로 만들고 임계값(`RAG_MIN_SIMILARITY`)을 다시 측정해야 합니다.

게시글 데이터는 이 폴더에 없습니다. 수집기(`collector/`)가 RSS에서 실제 뉴스를 가져와 DB에 넣습니다.
