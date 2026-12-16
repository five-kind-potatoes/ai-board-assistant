"""정책 본문을 LLM이 읽고 직업 상태별 대상 여부를 판정 → eval_out/status_judge.json (DB는 안 바꿈)

대상: 모든 글 (직업 상태·특수 조건·국적). 특히 eligible_status '전체'(API '제한없음')는 믿을 수 없어서 본문으로 다시 판정함. API 값만으로는 직업 조건을 믿을 수 없어서 본문으로 다시 판정함.
사용: python scripts/judge_status.py [--limit N] [--workers 8]
결과: {post_id: {"eligible": [...], "exclude": [...], "reason": "...", "before": {...}}}  이미 판정한 글은 건너뜀(이어하기)
"""
import argparse, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db, rag

OUT = os.path.join("eval_out", "status_judge.json")
# 신청자가 꼭 해당해야 하는 특수 조건 (사용자 추가 조건과 맞춰 봄)
SPECIAL = ["신혼부부", "임신·출산", "자녀양육", "한부모", "장애인", "자립준비청년", "북한이탈주민", "다문화가족",
           "기초생활·차상위", "가족돌봄", "군장병", "예술인", "연구자", "농어촌 거주"]
PROMPT = """너는 청년정책 공고에서 '현재 직업 상태' 조건만 뽑는 검토자임.
상태 목록: {statuses}
규칙
- 취업·인턴·일경험·취업역량·면접·채용 연계처럼 '일자리를 얻도록 돕는' 정책은 이미 일하는 사람(재직자·공무원·공공기관)은 대상이 아님 → 본문에 다른 말이 없으면 eligible=["구직","대학생"]
- '일하는 청년'·'근로 청년'·'근로(사업)소득이 있는' 조건이면 구직·대학생·창업준비는 빼고 일하는 상태만 넣음 (전체 아님)
- 창업 교육·창업 공간·사업화 지원은 eligible=["창업준비","개인사업자"] (본문에 다른 말이 없으면)
- '전체'는 주거·생활비·문화·건강·금융처럼 직업과 상관없이 누구나 쓰는 지원이고 본문에 직업 조건이 없을 때만 씀
- 본문에 'OO 제외'가 있으면 그 상태는 eligible이 '전체'여도 exclude에 꼭 넣음
- 조건이 있으면 받을 수 있는 상태만 eligible에 넣음 (예: 미취업·구직자 → 구직 / 재직자·근로자 → 중소기업·중견기업·대기업·공무원·공공기관 중 해당 / 창업 → 창업준비·개인사업자 / 재학생 → 대학생)
- 명시적으로 빠지는 상태는 exclude에 넣음 (예: '공무원 제외', '재학생 제외')
- 본문만으로 판단이 안 되면 eligible=[] (확인 필요)
- 나이·지역·소득 조건은 무시함
- special: 신청자가 '반드시' 해당해야 하는 특수 조건만 이 목록에서 고름 (없으면 []): {special}
  예: 신혼부부 전용 → ["신혼부부"], 한부모 가정 → ["한부모"], 신혼부부 또는 자녀 가구 → ["신혼부부","자녀양육"] (둘 중 하나면 됨)
  '우대'·'가점'만 있는 조건은 넣지 않음
- nationality: 대한민국 국적자만이면 "내국인", 외국인도 신청 가능하다고 적혀 있으면 "외국인가능", 언급 없으면 "모름"
JSON 한 줄만 답함: {{"eligible": [...], "exclude": [...], "special": [...], "nationality": "...", "reason": "근거 한 문장"}}

정책명: {title}
분야: {category}
본문:
{body}"""


def judge(post):
    msg = PROMPT.format(statuses=", ".join(db.STATUSES), special=", ".join(SPECIAL), title=post["title"], category=post.get("category") or "",
                        body=(post.get("body") or "")[:3000])
    for _ in range(3):
        try:
            text = rag._llm.chat.completions.create(model=rag.LLM_MODEL, temperature=0, timeout=60,
                                                    messages=[{"role": "user", "content": msg}]).choices[0].message.content
            got = json.loads(re.search(r"\{.*\}", re.sub(r"<think>.*?</think>", "", text, flags=re.S), re.S).group(0))
            ok = set(db.STATUSES) | {"전체"}
            eligible = [s for s in got.get("eligible", []) if s in ok]
            if "전체" in eligible or set(eligible) >= set(db.STATUSES):   # 13개 다 나열해도 '전체'
                eligible = ["전체"]
            return {"eligible": eligible,
                    "exclude": [s for s in got.get("exclude", []) if s in db.STATUSES],
                    "special": [s for s in got.get("special", []) if s in SPECIAL],
                    "nationality": got.get("nationality") if got.get("nationality") in ("내국인", "외국인가능") else "",
                    "reason": str(got.get("reason", ""))[:200]}
        except Exception as e:
            err = f"{type(e).__name__}: {e}"[:200]
    return {"error": err}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    done = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    rows = db.get_conn().execute("SELECT * FROM posts").fetchall()
    todo = [dict(r) for r in rows if str(r["id"]) not in done or "error" in done[str(r["id"])]]
    if args.limit:
        todo = todo[:args.limit]
    print(f"대상 {len(rows)}개, 이번에 판정 {len(todo)}개")
    with ThreadPoolExecutor(args.workers) as ex:
        for i, (p, r) in enumerate(zip(todo, ex.map(judge, todo)), 1):
            r["before"] = {"eligible": p.get("eligible_status") or "", "exclude": p.get("exclude_status") or ""}
            done[str(p["id"])] = r
            if i % 50 == 0:
                json.dump(done, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                print(i)
    json.dump(done, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("저장:", OUT, "오류", sum("error" in v for v in done.values()))


if __name__ == "__main__":
    main()
