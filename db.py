"""
db.py - 청년정책 게시판 DB 모듈 (SQLite)

- posts    : 정책 1개 = 글 1개 (지원금·나이·지역·분야를 별도 컬럼으로 저장)
- comments : 정책 글에 달리는 댓글 (post_id로 posts와 연결)
app.py의 API 라우트가 이 파일의 함수를 불러서 DB를 읽고 씀.
"""
import sqlite3

DB_PATH = "board.db"  # DB 파일 경로 (app.py를 실행한 폴더 기준으로 생성됨)


def get_conn():
    """
    DB 연결을 열어 반환함. 모든 함수가 이 함수로 연결을 얻음.
    반환: sqlite3.Connection
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # 결과를 row["title"]처럼 컬럼명으로 꺼낼 수 있게 함
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite는 FK 검사가 기본 OFF라 연결마다 켜야 함 (CASCADE 동작 조건)
    return conn


# 나중에 추가된 posts 칼럼들. 예전 board.db에 없으면 init_db()가 자동으로 추가함 (자동 마이그레이션)
_PERIOD_GLOB = "apply_period GLOB '[0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9] ~ [0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9]'"
ADDED_COLUMNS = {
    "apply_type": "TEXT DEFAULT 'apply'",
    "eligible_status": "TEXT",
    "exclude_status": "TEXT",
    "income_limit": "INTEGER",
    "gender": "TEXT",
    "source_id": "TEXT",  # 외부 출처 고유번호 (온통청년 plcyNo). 다시 가져올 때 중복 판단용
    "support_years": "INTEGER",  # 최대 지원 기간(년). support_amount(연액) × 이 값 = 전체 최대액. 빈값=1년/모름
    "summary": "TEXT",                  # summarize_thread 캐시: 요약문
    "summary_updated_at": "TEXT",       # 요약 만든 시각
    "summary_comment_count": "INTEGER", # 요약 만들 때 댓글 수 (바뀌면 다시 요약)
    "special_need": "TEXT",   # 꼭 해당해야 하는 특수 조건 (쉼표 구분, SPECIAL 중. 여러 개면 하나만 맞아도 됨). 빈값=없음
    "nationality": "TEXT",    # '내국인'(국적자만) | '외국인가능' | 빈값(모름)
    "api_eligible_status": "TEXT",   # 온통청년 API 원본 대상 상태 (LLM 검토 전 값, 비교·되돌리기용)
    "api_exclude_status": "TEXT",    # 온통청년 API 원본 제외 상태
    # 신청 시작·마감일 'YYYY-MM-DD'. apply_period가 'YYYY.MM.DD ~ YYYY.MM.DD'일 때만 값, 상시·공고 확인은 NULL.
    # 생성 칼럼이라 apply_period를 바꾸면 자동으로 따라 바뀜 (따로 채우는 코드 없음)
    "apply_start": f"TEXT GENERATED ALWAYS AS (CASE WHEN {_PERIOD_GLOB} THEN replace(substr(apply_period, 1, 10), '.', '-') END) VIRTUAL",
    "apply_end": f"TEXT GENERATED ALWAYS AS (CASE WHEN {_PERIOD_GLOB} THEN replace(substr(apply_period, 14, 10), '.', '-') END) VIRTUAL",
}


def init_db():
    """
    posts, comments 테이블을 만듦. 서버 시작 전 1회 실행 (python db.py).
    예전 스키마의 board.db면 빠진 칼럼을 ALTER TABLE로 추가함 (기존 데이터 유지, 새 칼럼 값은 빈값)
    입력: 없음 / 반환: 이번에 추가한 칼럼 이름 리스트 (없으면 [])
    """
    conn = get_conn()
    # IF NOT EXISTS: 이미 테이블이 있으면 건너뜀 → 여러 번 실행해도 데이터 안 날아감
    conn.execute("""
   CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT,
        agency TEXT,
        category TEXT,
        sido TEXT,
        sigungu TEXT,
        age_min INTEGER,
        age_max INTEGER,
        support_amount INTEGER,
        support_type TEXT,
        apply_period TEXT,
        apply_url TEXT,
        tags TEXT,
        apply_type TEXT DEFAULT 'apply',
        eligible_status TEXT,  -- 대상 상태 (쉼표 구분, '전체'=상태 제한 없음 확인됨, 빈값=모름)
        exclude_status TEXT,   -- 제외 상태 (쉼표 구분)
        gender TEXT,           -- '남성' | '여성' | 빈값(성별 무관)
        income_limit INTEGER,  -- 소득 상한 (기준 중위소득 %, 예: 60 → 60% 이하). 빈값=없음/모름  -- 'apply'=신청 필요, 'auto'=자동 지급, 'loan'=대출
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    # comments.post_id → posts.id 참조. 정책 글이 지워지면 댓글도 같이 삭제됨 (ON DELETE CASCADE)
    conn.execute("""CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        author TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    )""")
    # 자동 마이그레이션: 현재 칼럼 목록과 비교해 없는 칼럼만 추가
    existing = {row["name"] for row in conn.execute("PRAGMA table_xinfo(posts)")}
    added = []
    for name, col_type in ADDED_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE posts ADD COLUMN {name} {col_type}")
            added.append(name)
    conn.commit()  # 변경 사항을 파일에 실제로 저장
    conn.close()
    return added


# 글 등록 시 받을 수 있는 컬럼 목록 (id, created_at은 DB가 자동으로 채움)
# add_post()에서 INSERT 컬럼명·값 순서를 이 리스트 하나로 맞춤
POST_FIELDS = ["title", "body", "agency", "category", "sido", "sigungu",
               "age_min", "age_max", "support_amount", "support_type",
               "apply_period", "apply_url", "tags", "apply_type",
               "eligible_status", "exclude_status", "income_limit", "gender", "source_id", "support_years"]


def list_posts(q=None):
    """
    정책 목록 조회 (최신순) + 키워드 검색.
    사용처: GET /api/posts?q=검색어 → 화면 '보조금 게시판' 탭의 목록 + 검색창
    입력: q (str, 선택) - 띄어쓰기로 여러 단어 입력 시 모든 단어를 포함한 글만 (AND 검색)
    검색 대상: 제목, 본문, 태그, 분야, 지역(시도·시군구), 기관
    반환: [{id, title, sido, category, tags, support_amount, apply_type}, ...]
    """
    sql = "SELECT id, title, sido, category, tags, support_amount, apply_type FROM posts"
    params = []
    words = (q or "").split()
    if words:
        # 단어마다 '6개 칼럼 중 하나라도 포함' 조건을 만들고 AND로 묶음
        cols = ["title", "body", "tags", "category", "sido", "sigungu", "agency"]
        one = "(" + " OR ".join(f"IFNULL({c}, '') LIKE ?" for c in cols) + ")"
        sql += " WHERE " + " AND ".join([one] * len(words))
        for w in words:
            params += [f"%{w}%"] * len(cols)   # ? 자리표시자로 값 전달 → SQL 인젝션 방지
    sql += " ORDER BY id DESC"
    conn = get_conn()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]  # sqlite3.Row → dict 변환 (Flask jsonify가 dict만 처리함)


def get_post(post_id):
    """
    정책 1건 상세 + 해당 글의 댓글 목록 조회.
    사용처: GET /api/posts/<id> → 정책 행 클릭 시 뜨는 상세 모달
    입력: post_id (int)
    반환: posts 전체 컬럼 dict + "comments" 리스트 / 없는 id면 None (→ 라우트에서 404 처리)
    """
    conn = get_conn()
    # ? 자리표시자: 값을 SQL 문자열에 직접 붙이지 않음 → SQL 인젝션 방지
    row = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()
    if row is None:
        conn.close()
        return None
    post = dict(row)
    comments = conn.execute(
        "SELECT * FROM comments WHERE post_id = ? ORDER BY id", (post_id,)
    ).fetchall()
    post["comments"] = [dict(c) for c in comments]  # 상세 응답에 댓글을 같이 담음
    conn.close()
    return post


def add_post(data):
    """
    정책 글 등록.
    사용처: POST /api/posts → '+ 정책 등록' 모달 폼
    입력: data (dict, 요청 JSON). POST_FIELDS에 없는 키는 무시, 빠진 키는 NULL로 저장
    반환: 새로 생긴 글의 id (int)
    """
    data = {**data, "apply_type": data.get("apply_type") or "apply"}  # 미지정이면 '신청 필요'로 저장
    cols = ", ".join(POST_FIELDS)                  # "title, body, agency, ..."
    marks = ", ".join(["?"] * len(POST_FIELDS))    # "?, ?, ?, ..." (컬럼 수만큼)
    values = [data.get(f) for f in POST_FIELDS]    # 없는 키는 None → DB에 NULL
    conn = get_conn()
    cur = conn.execute(f"INSERT INTO posts ({cols}) VALUES ({marks})", values)
    conn.commit()
    new_id = cur.lastrowid  # 방금 INSERT된 행의 id (AUTOINCREMENT 값)
    conn.close()
    return new_id


def update_post(post_id, data):
    """
    정책 글 수정 (관리자 전용). data에 들어 있는 POST_FIELDS 칼럼만 바꿈
    사용처: PUT /api/posts/<id>
    반환: 수정됐으면 True, 없는 글이면 False
    """
    fields = [f for f in POST_FIELDS if f in data]
    conn = get_conn()
    if fields:
        sets = ", ".join(f"{f} = ?" for f in fields)          # "title = ?, sido = ?"
        cur = conn.execute(f"UPDATE posts SET {sets} WHERE id = ?", [data[f] for f in fields] + [post_id])
    else:
        cur = conn.execute("SELECT id FROM posts WHERE id = ?", (post_id,))
    conn.commit()
    ok = cur.rowcount > 0 if fields else cur.fetchone() is not None
    conn.close()
    return ok


def delete_post(post_id):
    """
    정책 글 삭제 (관리자 전용). 댓글은 ON DELETE CASCADE로 같이 지워짐
    사용처: DELETE /api/posts/<id>
    반환: 삭제됐으면 True, 없는 글이면 False
    """
    conn = get_conn()
    cur = conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def add_comment(post_id, author, content):
    """
    댓글 등록.
    사용처: POST /api/posts/<id>/comments → 상세 모달 하단 댓글 폼
    입력: post_id (int), author (str), content (str)
    반환: 새 댓글 id (int)
    주의: FK가 켜져 있어 없는 post_id면 sqlite3.IntegrityError 발생 (라우트에서 404/400 처리 권장)
    """
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO comments (post_id, author, content) VALUES (?, ?, ?)",
        (post_id, author, content),
    )
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id



# '나 얼마 받아?' 현재 상태 선택지 (프론트 드롭다운과 같은 값)
STATUSES = ["구직", "중소기업", "중견기업", "대기업", "공무원", "공공기관", "프리랜서", "특고", "창업준비", "개인사업자", "농업인", "어업인", "대학생"]


# 신청자가 꼭 해당해야 하는 특수 조건. 정책은 scripts/judge_status.py(LLM)가, 사용자는 '추가 조건' 입력을 estimate.read_extra가 이 목록으로 바꿈
SPECIAL = ["신혼부부", "임신·출산", "자녀양육", "한부모", "장애인", "자립준비청년", "북한이탈주민", "다문화가족",
           "기초생활·차상위", "가족돌봄", "군장병", "예술인", "연구자", "농어촌 거주"]


def match_special(post, extra):
    """특수 조건·국적 판정. extra = {"special": [...], "foreigner": bool} (사용자 추가 조건, 없으면 None)
    반환: "ok"(조건 없음/충족) | "need"(특수 조건 필요 → 합계 제외, 따로 표시) | "excluded"(외국인인데 내국인 전용)"""
    extra = extra or {}
    if extra.get("foreigner") and post.get("nationality") == "내국인":
        return "excluded"
    need = _split(post.get("special_need"))
    if need and not set(need) & set(extra.get("special") or []):
        return "need"
    return "ok"


def _split(text):
    """'구직,학생' → ['구직', '학생'] (빈값이면 빈 리스트)"""
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def match_status(post, status):
    """
    현재 상태로 정책 대상 여부 판정.
    판정 순서: exclude_status에 있으면 제외 → eligible_status가 '전체'거나 상태를 포함하면 대상
              → eligible·exclude가 둘 다 비어 있으면 '모름'(빼지 않고 공고 확인 필요 표시) → 나머지 비대상
    반환: "eligible" | "unknown" | "excluded"
    """
    eligible, exclude = _split(post.get("eligible_status")), _split(post.get("exclude_status"))
    if status in exclude:
        return "excluded"
    # 공무원은 영리업무 겸직 금지로 사업자등록 불가 → 창업 분야 정책은 대상 목록과 상관없이 제외
    if status == "공무원" and post.get("category") == "창업" and status not in eligible:
        return "excluded"
    if "전체" in eligible or status in eligible:
        return "eligible"
    if not eligible:            # 대상 목록이 없으면 제외만 확인된 상태 → 판단 불가
        return "unknown"
    return "excluded"


def match_income(post, income):
    """
    중위소득 조건 판정.
    입력: income = 내 중위소득 % (int) 또는 "unknown"(모름)
    반환: "ok"(조건 없음/충족) | "unknown"(소득 기준 있는데 판단 불가) | "excluded"(상한 초과)
    """
    limit = post.get("income_limit")
    has_rule = limit is not None or "중위소득" in (post.get("tags") or "")  # 상한값 모르는 소득 기준 정책도 포함
    if not has_rule:
        return "ok"
    if income == "unknown" or limit is None:
        return "unknown"
    return "ok" if income <= limit else "excluded"


def search_policies(age=None, sido=None, category=None, apply_type=None, status=None, income=None, gender=None, sigungu=None,
                    extra=None):
    """
    조건에 맞는 정책 검색. (나중에 MCP 도구 search_policy에서 그대로 재사용할 함수)
    사용처: GET /api/estimate → '나 얼마 받아?' 탭의 자동 지급 / 신청 시 박스
    입력: age (int, 만 나이), sido (str, 예: "서울"), category (str, 예: "주거"),
          apply_type ("apply" | "auto" | "loan"), status (STATUSES 중 하나).
          모두 선택값이며 None이면 그 조건은 안 따짐
    규칙: - 나이: age_min <= age <= age_max (값이 비어 있는 쪽은 제한 없음으로 봄)
          - 지역: 입력한 시도 + '전국' 정책
          - 시군구: sigungu가 있으면 시도 단위 글(시군구 빈값) + 그 시군구 글만. None이면 시도 안 글 전부
          - 상태: match_status()로 판정해 'excluded'는 빼고, 각 정책에 status_check 값을 붙임
          - 성별: gender('남성'|'여성'). 정책 gender가 비어 있으면 무관, 다르면 제외
          - 소득: income(중위소득 %, int) 또는 'unknown'. match_income()으로 'excluded'는 빼고 income_check 붙임
          - 특수 조건·국적: match_special()로 'excluded'는 빼고 special_check 붙임 (extra = 사용자 추가 조건)
    반환: posts 전체 컬럼 dict 리스트 (지원금 큰 순)
    """
    sql = "SELECT * FROM posts WHERE 1=1"  # 조건을 AND로 하나씩 이어 붙이기 위한 시작점
    params = []
    if age is not None:
        sql += " AND (age_min IS NULL OR age_min <= ?) AND (age_max IS NULL OR age_max >= ?)"
        params += [age, age]
    if sido:
        sql += " AND sido IN (?, '전국')"
        params.append(sido)
        sql += " AND (tags IS NULL OR tags NOT LIKE ?)"   # 'OO 외 거주자' 대상 이주 사업은 OO 주민에게 안 보임
        params.append(f"%{sido} 외 거주자%")
    if sigungu:
        sql += " AND (sigungu IS NULL OR sigungu = '' OR sigungu = ?)"
        params.append(sigungu)
    if category:
        sql += " AND category = ?"
        params.append(category)
    if gender:
        sql += " AND (gender IS NULL OR gender = '' OR gender = ?)"  # 성별 무관 정책 + 내 성별 정책
        params.append(gender)
    if apply_type:
        sql += " AND COALESCE(apply_type, 'apply') = ?"  # 비어 있으면 신청 필요로 취급
        params.append(apply_type)
    sql += " ORDER BY COALESCE(support_amount, 0) DESC, id"
    conn = get_conn()
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    posts = [dict(r) for r in rows]
    if status:
        for p in posts:
            p["status_check"] = match_status(p, status)  # eligible | unknown | excluded
        posts = [p for p in posts if p["status_check"] != "excluded"]
    if income is not None:
        for p in posts:
            p["income_check"] = match_income(p, income)  # ok | unknown | excluded
        posts = [p for p in posts if p["income_check"] != "excluded"]
    for p in posts:
        p["special_check"] = match_special(p, extra)
    return [p for p in posts if p["special_check"] != "excluded"]

# python db.py 로 직접 실행할 때만 테이블 생성 (app.py에서 import할 때는 실행 안 됨)
if __name__ == "__main__":
    init_db()
    print("DB 생성 완료")
