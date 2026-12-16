# app/ : Flask 웹 앱

> **한눈에**: 게시판 화면과 JSON API. **과제 5. 구현할 웹 기능**. 라우트는 얇게, 데이터는 `db/`, AI는 `rag/`·`agent/`에서 가져다 씀.

| 경로 | 내용 |
| --- | --- |
| `__init__.py` | 앱 팩토리 `create_app()` |
| `routes/pages.py` | HTML 화면: 홈 뉴스룸 `/` (`?tab=&sort=&coin=`), 더보기 조각 `/feed/more`, 새 소식 확인 `/feed/new_count`·`/feed/new`, 게시글 상세 `/posts/<id>`, 글쓰기 `/posts/new`, 마켓 `/market` |
| `routes/api.py` | `/api/...` JSON API (과제 필수 6개 + 반응, 시세) |
| `templates/` | Jinja 템플릿. `base.html`에 공통 레이아웃과 면책 문구 |
| `static/` | CSS, JS (챗봇 팝업, 더보기), 로고(`img/`), 외부 폰트·테마(`vendor/`: Astryx 테마와 Figtree 폰트) |
| `feed.py` | 홈 피드 20개씩 끊기(더보기). 최신순은 "작성시각_ID" 커서, 많이 본 순은 건너뛸 개수 커서 |
| `view_helpers.py` | 화면용 헬퍼: 호재/악재 비율, 인기 점수, 한국어 날짜, 많이 언급된 코인 |
| `market.py` | 시세 탭: 업비트 원화 시세 조회 + 3초 캐시 (`get_price` tool도 같이 씀) |

- 게시글·댓글·반응 저장: `db/`(SQLite)
