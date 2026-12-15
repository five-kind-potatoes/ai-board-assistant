from mcp.server.mcpserver import MCPServer # mcp 2.x: FastMCP → MCPServer로 이름 바뀜
from difflib import SequenceMatcher
from scripts.import_youth_api import norm           # 온통청년 가져올 때 쓴 제목 정규화 규칙 재사용
import db
import re
from datetime import date, datetime        # 기존 date 줄에 datetime 추가
import json, time, functools, inspect
from pathlib import Path

MAX_RESULTS = 10
DUP_THRESHOLD = 0.9       # 이 점수 이상 → duplicate
SIMILAR_THRESHOLD = 0.75  # 이 점수 이상 → similar
SUMMARY_PROMPT = """다음은 청년정책 게시글과 댓글이다. 한국어로만 3~5줄로 요약하라.
- 첫 줄: 누가(대상) 무엇을(지원 내용·금액) 받는지
- 다음 줄: 신청 방법·기간 등 핵심 조건
- 댓글이 있으면 마지막 줄: 댓글에서 나온 질문·의견 요지
글에 없는 내용은 쓰지 말고, 생각 과정 없이 요약만 쓴다.

[글]
{post}

[댓글]
{comments}"""

mcp = MCPServer("youth-board")

LOG_PATH = Path(__file__).parent / "logs" / "mcp_calls.jsonl"

def summarize_result(result):
    """로그용 결과 요약 (본문 전체 대신 핵심만)"""
    if "error" in result:
        return f"{result['error']}: {result.get('message', '')}"
    if "posts" in result:
        return f"{result['count']}건"
    if "candidates" in result:
        return f"verdict={result['verdict']}, 후보 {len(result['candidates'])}건, embedding={result['embedding']}"
    if "summary" in result:
        return f"요약 {len(result['summary'])}자 ({result['source']})"
    return f"{result.get('id')}번 글, 댓글 {len(result.get('comments', []))}개"   # get_post

def logged(func):
    """tool 이름·입력·결과 요약·오류·소요시간을 logs/mcp_calls.jsonl에 한 줄씩 남김.
    stdio 방식은 stdout이 통신 통로라 print 대신 파일에 씀"""
    sig = inspect.signature(func)

    @functools.wraps(func)   # 이름·docstring·인자 정보 유지 → MCP 입력 스키마 그대로
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        try:
            result = func(*args, **kwargs)
        except Exception as e:   # 예상 못 한 오류도 로그 남기고 오류 응답으로
            result = {"error": "INTERNAL_ERROR", "message": f"{type(e).__name__}: {e}"}
        args_in = sig.bind(*args, **kwargs).arguments
        record = {
            "time": datetime.now().isoformat(timespec="seconds"),
            "tool": func.__name__,
            "input": {k: v[:200] if isinstance(v, str) else v for k, v in args_in.items()},   # 긴 본문은 200자까지만
            "ok": "error" not in result,
            "error": result.get("error"),
            "result": summarize_result(result),
            "ms": round((time.perf_counter() - start) * 1000),
        }
        LOG_PATH.parent.mkdir(exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return result
    return wrapper

def to_dot_date(name, value):
    """'2026-03-01' → '2026.03.01' (DB의 apply_period가 점 형식이라 맞춰서 문자열 비교)"""
    try:
        return date.fromisoformat(value).strftime("%Y.%m.%d")
    except ValueError:
        return None

def llm_summary(prompt):
    """서버 LLM(.env LLM_*)으로 요약. rag.py의 LLM 연결을 재사용 (import가 무거워 필요할 때만)"""
    import rag
    resp = rag._llm.with_options(timeout=60).chat.completions.create(
        model=rag.LLM_MODEL, temperature=0.2, messages=[{"role": "user", "content": prompt}])
    text = resp.choices[0].message.content or ""
    return re.sub(r"<think>.*?(</think>|$)", "", text, flags=re.S).strip()   # 생각 과정 태그 제거


def similar_posts(text, n=10):
    """뜻이 가까운 게시판 글 n개 → {post_id: 코사인 거리}. rag.py와 같은 임베딩 모델·Chroma 컬렉션 재사용"""
    import rag
    vec = rag._embed.embeddings.create(model=rag.EMBED_MODEL, input=[text],
                                       encoding_format="float").data[0].embedding
    res = rag._collection.query(query_embeddings=[vec], n_results=n, where={"source": "post"})
    return {m["post_id"]: d for m, d in zip(res["metadatas"][0], res["distances"][0])}

@mcp.tool()
@logged
def get_post(post_id: int) -> dict:
    """게시글 id로 본문과 댓글 전체를 조회함"""
    if post_id < 1:
        return {"error": "INVALID_ARGUMENT", "message": "post_id는 1 이상의 정수"}
    post = db.get_post(post_id)
    if post is None:
        return {"error": "NOT_FOUND", "message": f"{post_id}번 글이 없음"}
    return post

@mcp.tool()
@logged
def search_posts(keyword: str = "", tag: str = "", date_from: str = "", date_to: str = "",
                 sido: str = "", category: str = "", limit: int = MAX_RESULTS) -> dict:
    """청년정책 게시글 검색. 조건을 최소 1개 줘야 함. 본문 없이 id·제목·금액만 돌려주므로 자세한 내용은 get_post(id)로 봄.
    keyword: 띄어쓰기로 여러 단어 → 모두 포함한 글 / tag: 태그 하나 (예: 중위소득)
    date_from, date_to: YYYY-MM-DD, 사업기간이 이 범위와 겹치는 글 (날짜가 적힌 글만 걸림)
    sido: 서울·부산·전국 등 / category: 주거·취업·금융·농업·교육·창업·건강·문화·참여 / limit: 1~10"""
    if not any([keyword, tag, date_from, date_to, sido, category]):
        return {"error": "INVALID_ARGUMENT", "message": "검색 조건을 최소 1개 줘야 함"}
    if not 1 <= limit <= MAX_RESULTS:
        return {"error": "INVALID_ARGUMENT", "message": f"limit은 1~{MAX_RESULTS}"}
    d_from = to_dot_date("date_from", date_from) if date_from else None
    d_to = to_dot_date("date_to", date_to) if date_to else None
    if (date_from and not d_from) or (date_to and not d_to):
        return {"error": "INVALID_ARGUMENT", "message": "날짜는 YYYY-MM-DD 형식"}

    where, params = [], []
    for w in keyword.split():                                   # 단어마다 AND
        where.append("(title LIKE ? OR IFNULL(body,'') LIKE ? OR IFNULL(tags,'') LIKE ?)")
        params += [f"%{w}%"] * 3
    if tag:
        where.append("(',' || IFNULL(tags,'') || ',') LIKE ?")   # 쉼표로 감싸 태그 단위로 일치
        params.append(f"%,{tag},%")
    if sido:
        where.append("sido = ?")
        params.append(sido)
    if category:
        where.append("category = ?")
        params.append(category)
    if d_from or d_to:
        where.append("apply_period GLOB '[0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9] ~ *'")  # 날짜 형식 글만
        if d_from:
            where.append("substr(apply_period, 14, 10) >= ?")   # 끝나는 날 >= date_from
            params.append(d_from)
        if d_to:
            where.append("substr(apply_period, 1, 10) <= ?")    # 시작하는 날 <= date_to
            params.append(d_to)

    sql = ("SELECT id, title, sido, category, support_amount, apply_period, support_type FROM posts"
           " WHERE " + " AND ".join(where) + " ORDER BY id DESC LIMIT ?")
    conn = db.get_conn()
    rows = conn.execute(sql, params + [limit]).fetchall()
    conn.close()
    return {"count": len(rows), "posts": [dict(r) for r in rows]}

@mcp.tool()
@logged
def detect_duplicate(title: str, body: str = "", sido: str = "", source_id: str = "") -> dict:
    """새로 올릴 글과 비슷한 기존 게시글을 찾음. 점수 0~1과 판단 근거를 돌려줌.
    verdict: duplicate(같은 정책, 0.9 이상) | similar(비슷함, 0.75 이상) | none
    title: 새 글 제목(필수) / body: 본문 / sido: 시도 / source_id: 온통청년 정책번호(plcyNo)"""
    title = title.strip()
    if not title:
        return {"error": "INVALID_ARGUMENT", "message": "title은 필수"}

    conn = db.get_conn()
    rows = conn.execute("SELECT id, title, sido, source_id FROM posts").fetchall()
    conn.close()

    try:
        dists = similar_posts(f"정책명: {title}\n지역: {sido}\n{body}")
        embedding = "ok"
    except Exception as e:          # 임베딩 API가 죽어도 규칙만으로 판단
        dists, embedding = {}, f"unavailable ({type(e).__name__})"

    t_norm = norm(title)
    results = []
    for r in rows:
        reasons, score = [], 0.0
        sid = r["source_id"] or ""
        if source_id and (sid == source_id or sid.startswith(source_id + ":")):   # 지역별로 나뉜 글은 'plcyNo:시도'
            score = 1.0
            reasons.append("정책번호 같음")
        title_sim = SequenceMatcher(None, t_norm, norm(r["title"])).ratio()      # 제목 글자 유사도 0~1
        if title_sim == 1.0 and sido and r["sido"] == sido:
            score = max(score, 0.95)
            reasons.append("정규화한 제목 + 시도 같음")
        elif title_sim >= 0.8:
            score = max(score, min(round(title_sim * 0.9, 3), 0.89))   # 제목만 비슷하면 최대 0.89 → 중복 단정은 안 함
            reasons.append(f"제목 유사도 {title_sim:.2f}" + ("" if r["sido"] == sido else f" (시도: {r['sido']})"))
        if r["id"] in dists:
            emb_sim = 1 - dists[r["id"]]                       # 거리 → 유사도 (1에 가까울수록 비슷)
            score = max(score, min(round(emb_sim, 3), 0.89))   # 뜻만 비슷하면 최대 similar
            reasons.append(f"본문 의미 유사도 {emb_sim:.2f}")
        if reasons:
            verdict = "duplicate" if score >= DUP_THRESHOLD else "similar" if score >= SIMILAR_THRESHOLD else "none"
            results.append({"post_id": r["id"], "title": r["title"], "sido": r["sido"],
                            "score": score, "verdict": verdict, "reasons": reasons})

    results.sort(key=lambda x: -x["score"])
    results = results[:5]
    return {"verdict": results[0]["verdict"] if results else "none", "embedding": embedding, "candidates": results}

@mcp.tool()
@logged
def summarize_thread(post_id: int) -> dict:
    """게시글과 댓글을 3~5줄로 요약함. 한 번 만든 요약은 저장해 두고 댓글 수가 바뀔 때만 다시 만듦.
    source: cache(저장된 요약) | generated(이번에 새로 만듦)"""
    if post_id < 1:
        return {"error": "INVALID_ARGUMENT", "message": "post_id는 1 이상의 정수"}
    post = db.get_post(post_id)
    if post is None:
        return {"error": "NOT_FOUND", "message": f"{post_id}번 글이 없음"}

    n = len(post["comments"])
    if post.get("summary") and post.get("summary_comment_count") == n:     # 캐시가 있고 아직 신선함
        return {"post_id": post_id, "summary": post["summary"], "source": "cache",
                "comment_count": n, "updated_at": post["summary_updated_at"]}

    body = (f"제목: {post['title']}\n지역: {post['sido'] or ''} {post['sigungu'] or ''}\n"
            f"지원: {post['support_type'] or ''}\n기간: {post['apply_period'] or ''}\n{(post['body'] or '')[:3000]}")
    comments = "\n".join(f"- {c['author']}: {c['content']}" for c in post["comments"][-30:]) or "(없음)"
    try:
        summary = llm_summary(SUMMARY_PROMPT.format(post=body, comments=comments))
    except Exception as e:
        return {"error": "LLM_ERROR", "message": f"요약 생성 실패: {type(e).__name__}"}
    if not summary:
        return {"error": "LLM_ERROR", "message": "LLM이 빈 요약을 돌려줌"}

    now = datetime.now().isoformat(timespec="seconds")
    conn = db.get_conn()
    conn.execute("UPDATE posts SET summary = ?, summary_updated_at = ?, summary_comment_count = ? WHERE id = ?",
                 (summary, now, n, post_id))
    conn.commit()
    conn.close()
    return {"post_id": post_id, "summary": summary, "source": "generated", "comment_count": n, "updated_at": now}


if __name__ == "__main__":
    mcp.run()
