# tests/

pytest 테스트입니다. 실행: `pytest`

- `fixtures/posts.json`, `fixtures/load.py`: 테스트 전용 고정 게시글 33개 (실제 앱은 쓰지 않음). `app` fixture가 테스트마다 새 DB에 넣습니다. 빈 DB가 필요하면 `empty_app`
- `fixtures/rss_sample.xml`: 수집기 테스트용 가짜 RSS (네트워크 없이 실행)
- `test_collector.py`: URL 정규화, 발췌, 시간 변환, 중복 제거, 피드 실패 격리, 수집 후 증분 색인
- `test_pages.py`, `test_api.py`: 화면과 API 스모크 테스트, `test_rag_*.py`: RAG 단계별 테스트
- 예정: MCP tool 요청/응답 테스트 (과제 8은 테스트 코드로 tool 동작을 보여도 됨), Agent 안전장치 테스트, 테스트 질문 5개
