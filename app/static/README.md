# app/static/

> **한눈에**: 화면 스타일(CSS), 화면 동작(JS 5개), 로고(SVG), 외부 테마·폰트(vendor). 빌드 도구 없이 그대로 서빙.

| 파일 | 내용 |
| --- | --- |
| `css/style.css` | 전체 스타일. 색·모서리·그림자는 Astryx 테마 변수 사용. 브랜드 파랑, 호재/상승 = 빨강, 악재/하락 = 파랑 (한국 시장 관례) |
| `js/main.js` | AI 도우미 팝업: 질문 → `POST /api/agent/run` → 답변, 참고 글, 사용한 tool 표시 (모든 화면) |
| `js/feed.js` | 홈: "더보기"(`/feed/more`), "새 소식 N개" 알림(60초마다 `/feed/new_count`) |
| `js/detail.js` | 상세: 호재/악재 반응, 댓글 작성, 공유, "요약 보기"(AI 도우미 팝업으로 질문) |
| `js/write.js` | 글쓰기: 저장(`POST /api/posts`), 검증 오류 표시, "AI로 점검"(`POST /api/agent/run`) + 제목·태그 적용 버튼 |
| `js/market.js` | 시세 탭: `/api/market/tickers`를 5초마다 불러 시세표 갱신, 행을 누르면 TradingView 차트 변경 |
| `img/logo.svg`, `img/logo-mark.svg`, `img/logo-text.svg` | CoinBrief 로고: 상단 바용 전체 로고, 파비콘용 CB 마크, 글자만 (단독 사용용 원본) |
| `vendor/astryx/` | Astryx neutral 테마 CSS + Figtree 폰트 (외부 파일, 직접 수정 금지) |
