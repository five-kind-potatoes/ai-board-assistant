import functools
import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request, render_template

import db
from estimate import calc_estimate, is_etc, read_extra   # '나 얼마 받아?' 계산 (mcp_server.py와 같이 씀)

load_dotenv()  # .env 파일의 ADMIN_KEY 등을 환경변수로 읽음

app = Flask(__name__)
# 관리자 키: 정책 글 등록·수정·삭제에 필요 (글이 바뀌면 임베딩도 다시 해야 하므로 관리자만 허용)
app.config["ADMIN_KEY"] = os.environ.get("ADMIN_KEY", "")


def require_admin(view):
    """요청 헤더 X-Admin-Key가 ADMIN_KEY와 같을 때만 통과, 아니면 403 (키 미설정이면 항상 403)"""
    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        key = app.config.get("ADMIN_KEY")
        if not key or request.headers.get("X-Admin-Key") != key:
            return jsonify({"error": "ADMIN_ONLY"}), 403
        return view(*args, **kwargs)
    return wrapper

# 서버 시작 시 테이블 준비 + 예전 board.db면 빠진 칼럼 자동 추가 (500 오류 방지)
_added = db.init_db()
if _added:
    print(f"[알림] 예전 DB라 칼럼 {_added} 를 추가함. 대상·소득 조건 값까지 반영하려면 python run.py --reset 실행")

@app.route("/")                                  # 메인 화면 (일반 사용자)
def home():
    return render_template("index.html", admin=False)

@app.route("/admin")                             # 관리자 화면 (키 입력 후 정책 등록·삭제 가능)
def admin_home():
    return render_template("index.html", admin=True)

@app.route("/api/admin/check", methods=["GET"])  # 관리자 키 확인용
@require_admin
def admin_check():
    return jsonify({"ok": True})

@app.route("/api/posts", methods=["GET"])        # 목록 (?q=검색어 로 키워드 검색)
def posts_list():
    q = request.args.get("q", "").strip()
    posts = db.list_posts(q)
    # 상세필터 ('나 얼마 받아?' 탭과 같은 항목, 전부 선택). 하나라도 있으면 search_policies로 거름
    a = request.args
    age = int(a["age"]) if a.get("age", "").isdigit() else None
    gender = a.get("gender") if a.get("gender") in ("남성", "여성") else None
    status = a.get("status") if a.get("status") in db.STATUSES else None
    inc = a.get("income", "")
    income = "unknown" if inc == "unknown" else int(inc) if inc.isdigit() else None
    sido = a.get("sido") or None
    sigungu = a.get("sigungu") if a.get("sigungu") not in (None, "", "전체") else None
    category = a.get("category") if a.get("category") not in (None, "", "all", "전체") else None
    if any(v is not None for v in (age, gender, status, income, sido, sigungu, category)):
        ok = {p["id"] for p in db.search_policies(age, sido, category, None, status, income, gender, sigungu)}
        posts = [p for p in posts if p["id"] in ok]
    etc = {p["id"] for p in db.search_policies() if is_etc(p)}   # 기타 탭용 (본문까지 봐야 해서 전체 행으로 판정)
    return jsonify([dict(p, etc=p["id"] in etc) for p in posts])

@app.route("/api/posts/<int:post_id>", methods=["GET"])   # 상세 + 댓글
def posts_detail(post_id):
    post = db.get_post(post_id)
    if post is None:
        return jsonify({"error": "NOT_FOUND"}), 404
    return jsonify(dict(post, etc=is_etc(post)))

@app.route("/api/posts", methods=["POST"])       # 새 글 (관리자)
@require_admin
def posts_create():
    data = request.get_json() or {}
    if not data.get("title"):
        return jsonify({"error": "TITLE_REQUIRED"}), 400
    new_id = db.add_post(data)
    return jsonify({"id": new_id}), 201

@app.route("/api/posts/<int:post_id>", methods=["PUT"])     # 글 수정 (관리자)
@require_admin
def posts_update(post_id):
    data = request.get_json() or {}
    if "title" in data and not data["title"]:
        return jsonify({"error": "TITLE_REQUIRED"}), 400
    if not db.update_post(post_id, data):
        return jsonify({"error": "NOT_FOUND"}), 404
    return jsonify({"id": post_id})

@app.route("/api/posts/<int:post_id>", methods=["DELETE"])  # 글 삭제 (관리자, 댓글도 같이 삭제)
@require_admin
def posts_delete(post_id):
    if not db.delete_post(post_id):
        return jsonify({"error": "NOT_FOUND"}), 404
    return jsonify({"deleted": post_id})

@app.route("/api/posts/<int:post_id>/comments", methods=["POST"])  # 댓글 (누구나)
def comments_create(post_id):
    if db.get_post(post_id) is None:
        return jsonify({"error": "NOT_FOUND"}), 404
    data = request.get_json() or {}
    if not data.get("author") or not data.get("content"):
        return jsonify({"error": "AUTHOR_CONTENT_REQUIRED"}), 400
    new_id = db.add_comment(post_id, data["author"], data["content"])
    return jsonify({"id": new_id}), 201

@app.route("/api/estimate", methods=["GET"])     # 나 얼마 받아? (조건별 최대 수령액)
def estimate():
    age = request.args.get("age", type=int)        # 숫자가 아니면 None
    if age is None:
        return jsonify({"error": "AGE_REQUIRED"}), 400
    status = request.args.get("status")
    if status not in db.STATUSES:                   # 현재 상태는 필수 + 정해진 선택지 중 하나
        return jsonify({"error": "STATUS_REQUIRED"}), 400
    gender = request.args.get("gender")
    if gender not in ("남성", "여성"):                # 성별 필수
        return jsonify({"error": "GENDER_REQUIRED"}), 400
    income_raw = request.args.get("income", "")      # 중위소득: 숫자(%) 또는 'unknown'(모름), 필수
    if income_raw == "unknown":
        income = "unknown"
    elif income_raw.isdigit():
        income = int(income_raw)
    else:
        return jsonify({"error": "INCOME_REQUIRED"}), 400
    sido = request.args.get("sido") or None          # 고른 시도 + 전국 정책
    sigungu = request.args.get("sigungu") or None    # '전체'면 시군구 제한 없음
    if sigungu == "전체":
        sigungu = None
    category = request.args.get("category") or None  # 'all'이면 분야 제한 없음
    if category in ("all", "전체"):
        category = None
    extra = read_extra(request.args.get("extra", "")[:200])   # 추가 조건(신혼·자녀·북향민·외국인 등) → LLM 1번
    return jsonify(calc_estimate(age, sido, category, status, income, gender, sigungu, extra))


MAX_QUESTION_LEN = 300  # 임베딩·LLM 비용과 입력 길이 상한 보호 (화면 maxlength는 우회 가능해서 서버에서도 막음)


def read_question(data):
    """질문·조건 입력 검증 → (message, profile, 오류 응답 또는 None)"""
    message = (data.get("message") or "").strip()
    if len(message) > MAX_QUESTION_LEN:
        return None, None, (jsonify({"error": "질문은 300자 이내로 입력해 주세요"}), 400)
    profile = data.get("profile")
    if profile is not None and not isinstance(profile, dict):
        return None, None, (jsonify({"error": "profile 형식이 잘못됨"}), 400)
    return message, profile, None


@app.route("/api/agent/run", methods=["POST"])   # AI 질문: Agent가 도구(MCP tool + RAG 검색)를 골라 써서 답함
def agent_run():
    data = request.get_json() or {}
    message, profile, err = read_question(data)
    if err:
        return err
    draft = data.get("draft")   # 작성 화면 'AI로 점검': {title, body, sido}
    if draft is not None and not (isinstance(draft, dict) and (draft.get("title") or "").strip()):
        return jsonify({"error": "점검할 글의 제목을 입력해 주세요"}), 400
    if not message and not draft:
        return jsonify({"error": "질문을 입력해 주세요"}), 400
    try:
        import agent  # 첫 질문 때 import: Chroma·API 클라이언트 준비가 서버 시작을 막지 않게 함
        scope = data.get("scope_ids") or []   # '나 얼마 받아?' 결과 정책 id → 채팅은 그 안에서 먼저 답함
        scope = [i for i in scope if isinstance(i, int)][:2000] if isinstance(scope, list) else []
        r = agent.run(message, profile, draft, scope or None)
        return jsonify({k: r[k] for k in ("answer", "sources", "tools_used", "type", "stop")})
    except Exception as e:
        app.logger.exception("agent_run 실패")
        return jsonify({"error": str(e)}), 500


@app.route("/api/posts/<int:post_id>/ask", methods=["POST"])   # 상세 팝업 '이 사업에 대해 물어보기'
def post_ask(post_id):
    data = request.get_json() or {}
    message, profile, err = read_question(data)
    if err:
        return err
    if not message:
        return jsonify({"error": "질문을 입력해 주세요"}), 400
    try:
        from rag import ask_post
        r = ask_post(post_id, message, profile)
    except Exception as e:
        app.logger.exception("post_ask 실패")
        return jsonify({"error": str(e)}), 500
    if r is None:
        return jsonify({"error": "없는 정책"}), 404
    return jsonify(r)


@app.route("/api/rag/ask", methods=["POST"])     # 과제 명세용: 도구 없이 RAG만 (검색 → LLM 답변)
def rag_ask():
    data = request.get_json() or {}
    message, profile, err = read_question(data)
    if err:
        return err
    if not message:
        return jsonify({"error": "질문을 입력해 주세요"}), 400
    try:
        from rag import ask
        return jsonify(ask(message, profile))   # {answer, sources}
    except Exception as e:
        app.logger.exception("rag_ask 실패")
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True)
