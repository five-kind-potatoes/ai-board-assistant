"""eval_out/status_judge.json(LLM 판정)을 DB에 반영. 사용: python scripts/apply_status_judge.py [DB경로=board.db]
board.db면 먼저 board.db.bak_before_judge로 백업.
- 직업 상태: API 값이 '전체'이거나 빈값인 글만 LLM 판정으로 바꿈 (API에 특정 상태가 적힌 글은 그대로)
- 제외 상태: 기존 값 + LLM이 찾은 제외를 합침
- special_need, nationality: LLM 판정 그대로
코드 검사 (LLM 오판 막기): 본문에 근거 단어가 없으면 LLM 판정을 받지 않음
- '전체'였던 글을 좁히거나 '확인 필요'로 바꾸려면 본문에 직업 관련 단어(JOB_WORDS)가 있어야 함
- 특수 조건마다 본문에 그 조건 단어(SPECIAL_WORDS)가 있어야 함"""
import json, os, re, shutil, sqlite3, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import db

JOB_WORDS = re.compile(r"미취업|취업\s*준비|구직|실업|재직|근로|근무|직장|취업\s*중|일하는|창업|사업자|자영업|재학|휴학|대학|졸업|학생"
                       r"|프리랜서|농업|어업|공무원")
SPECIAL_WORDS = {"신혼부부": r"신혼|혼인|결혼", "임신·출산": r"임신|출산|산모|임산부|난임", "자녀양육": r"자녀|아동|육아|양육|영유아",
                 "한부모": r"한부모|미혼모|미혼부", "장애인": r"장애", "자립준비청년": r"자립준비|보호종료|퇴소|보호\s*연장",
                 "북한이탈주민": r"북한이탈|탈북|북향민", "다문화가족": r"다문화|결혼이민|이주", "기초생활·차상위": r"기초생활|차상위|수급자|저소득",
                 "가족돌봄": r"가족돌봄|돌봄", "군장병": r"장병|병사|군\s*복무|전역|입대|군인|간부", "예술인": r"예술", "연구자": r"연구|박사|석사",
                 "농어촌 거주": r"농어촌|농촌|어촌"}

# 특수 조건 단어가 이런 말 근처에만 나오면 필수가 아니라 우대·금액 차등 (예: '미혼 3억원, 신혼 4억원', '신혼부부 우대')
OPTIONAL_NEAR = re.compile(r"우대|가산|가점|우선|추가\s*지원|상향|인상|미혼(?![모부])|비혼")


def required_special(s, text):
    """특수 조건 s가 본문에 필수 조건으로 나오는지: 우대·차등 문맥이 아닌 곳에 한 번이라도 나오면 True"""
    if s == "신혼부부" and re.search(r"미혼(?![모부])|비혼", text):
        return False                     # 미혼도 대상이면 신혼은 필수 조건이 아님 (금액·소득 기준만 다름)
    for m in re.finditer(SPECIAL_WORDS[s], text):
        if not OPTIONAL_NEAR.search(text[max(0, m.start() - 25): m.end() + 25]):
            return True
    return False


def checked(j, text, before):
    """LLM 판정 중 본문 근거가 있는 것만 남김 → (eligible, special)"""
    eligible = j["eligible"]
    if "전체" in db._split(before) and eligible != ["전체"] and not JOB_WORDS.search(text):
        eligible = ["전체"]          # 직업 단어가 없는데 좁히면 LLM 오판으로 봄
    special = [s for s in j.get("special", []) if required_special(s, text)]
    return eligible, special


# 고용보험·기업 연계 사업 (공무원은 고용보험 대상이 아니고 기업 부담금·채용기업 사업에도 안 들어감)
EMPLOYER_WORDS = re.compile(r"고용보험|육아휴직\s*급여|사업주|참여\s*기업|채용\s*기업|기업\s*\d+\s*만|기업\s*부담|내일채움"
                            r"|청년\s*(근로자|노동자)|근로자\s*등|기업\s*재직|사업장|고용이음")   # '청년근로자' 사업은 관내 기업 근로자용


def no_civil_servant(text, eligible, exclude):
    """'재직자' 대상이라 공무원이 들어갔어도 고용보험·기업 연계 사업이면 공무원 제외 → (eligible, exclude)"""
    if "공무원" in db._split(eligible) and EMPLOYER_WORDS.search(text):
        eligible = ",".join(s for s in db._split(eligible) if s != "공무원")
        exclude = ",".join(dict.fromkeys(db._split(exclude) + ["공무원"]))
    return eligible, exclude


def merged(j, title, body, eligible, exclude):
    """LLM 판정 j + 기존(API) 값 → DB에 쓸 {eligible_status, exclude_status, special_need, nationality}"""
    new_eligible, special = checked(j, f"{title} {body or ''}", eligible or "")
    if "전체" in db._split(eligible) or not eligible:
        eligible = ",".join(new_eligible)
    exclude = ",".join(s for s in dict.fromkeys(db._split(exclude) + j["exclude"]) if s not in db._split(eligible))
    eligible, exclude = no_civil_servant(f"{title} {body or ''}", eligible, exclude)
    return {"eligible_status": eligible, "exclude_status": exclude,
            "special_need": ",".join(special), "nationality": j.get("nationality", "")}


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "board.db")
    if os.path.basename(path) == "board.db" and not os.path.exists(path + ".bak_before_judge"):
        shutil.copy2(path, path + ".bak_before_judge")
    db.DB_PATH = path
    db.init_db()                      # special_need, nationality 칼럼 추가
    judge = json.load(open(os.path.join(ROOT, "eval_out", "status_judge.json"), encoding="utf-8"))
    con = sqlite3.connect(path)
    n = 0
    for pid, j in judge.items():
        if "error" in j:
            continue
        row = con.execute("SELECT title, body, eligible_status, exclude_status FROM posts WHERE id=?", (int(pid),)).fetchone()
        if not row:
            continue
        f = merged(j, *row)
        con.execute("UPDATE posts SET eligible_status=?, exclude_status=?, special_need=?, nationality=? WHERE id=?",
                    (f["eligible_status"], f["exclude_status"], f["special_need"], f["nationality"], int(pid)))
        n += 1
    con.commit()
    print("반영", n, "/", len(judge), "→", path)


if __name__ == "__main__":
    main()
