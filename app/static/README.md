# app/static/

- `css/style.css`: 전체 스타일. 한국 시장 관례대로 호재/상승은 빨강, 악재/하락은 파랑. 서비스 포인트 색은 청록.
- `js/main.js`: AI 도우미 팝업. 지금은 스텁이고, Day 3에 `/api/rag/ask`, Day 5에 `/api/agent/run`으로 연결합니다.
- `js/feed.js`: 홈 피드의 펼쳐보기, 키워드 롤링, 필터 (브라우저 안에서만 동작).
- `js/write.js`: 글쓰기 저장 (`POST /api/posts`), 검증 오류 표시, "AI로 점검" 스텁.
- `js/detail.js`: 상세 화면의 호재/악재 반응, 댓글 작성 (fetch로 API 호출), 공유, AI 분석 스텁.
- `js/market.js`: 마켓 탭. `/api/market/tickers`를 5초마다 불러 시세표를 채우고, 행을 누르면 TradingView 차트 위젯을 그 코인으로 바꿉니다.

