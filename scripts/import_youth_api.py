"""온통청년 Open API 청년정책을 받아 게시판 DB(posts)에 넣음.
- 키: .env 의 YOUTH_API_KEY
- 중복: source_id(정책번호 plcyNo)가 이미 있으면 건너뜀 → 여러 번 실행해도 안전
        기존 글(시행계획 등)과 정책명(공백·괄호 제거)+시도가 같아도 건너뜀
- 지역: zipCd(시군구 코드, 쉼표로 여러 개)로 시도·시군구 결정
        15개 시도 이상 → '전국', 2~14개 시도 → 시도마다 글 1개씩(source_id = 정책번호:시도)
- 검토: 저장 전에 LLM이 본문을 읽고 대상 상태·특수 조건·국적을 다시 판정(judge_status.judge)하고,
        본문 근거 단어 검사(apply_status_judge.merged)를 통과한 값만 씀. API 원본은 api_eligible_status·api_exclude_status에 보관
        임베딩은 이 다음에 rag_index.py로 (검토된 값으로 들어감)
사용: python scripts/import_youth_api.py --dry-run --limit 5   (DB에 안 넣고 변환·검토 결과만 출력)
      python scripts/import_youth_api.py                       (전체 가져와서 검토 후 저장)
      python scripts/import_youth_api.py --no-review           (LLM 검토 없이 API 값 그대로)
"""
import argparse, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor

import requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import db

API_URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"
PAGE_SIZE = 500

# 시군구 코드 앞 2자리 → 앱의 시도 값. 12(전남광주통합특별시)는 sido_of()에서 광주/전남으로 나눔
SIDO = {"11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전", "31": "울산",
        "36": "세종", "41": "경기", "42": "강원", "51": "강원", "43": "충북", "44": "충남", "45": "전북",
        "52": "전북", "46": "전남", "47": "경북", "48": "경남", "50": "제주"}

# 시군구 코드 → 이름. 4자리 키는 구가 있는 시(예: 4111x 수원시의 구들 → 수원시)
# 2026.7.1 개편 반영: 인천 제물포·영종·서해·검단구, 전남광주통합특별시(12xxx: 121xx 전남 시, 122xx~123xx 광주 구, 127xx~128xx 전남 군)
# shortcut: 12300(북구)은 코드표 공지에서 직접 못 보고 순서로 넣음, 행정표준코드표 내려받으면 대조
SIGUNGU_NAMES = dict(pair.split(":") for pair in """
11110:종로구 11140:중구 11170:용산구 11200:성동구 11215:광진구 11230:동대문구 11260:중랑구 11290:성북구 11305:강북구
11320:도봉구 11350:노원구 11380:은평구 11410:서대문구 11440:마포구 11470:양천구 11500:강서구 11530:구로구 11545:금천구
11560:영등포구 11590:동작구 11620:관악구 11650:서초구 11680:강남구 11710:송파구 11740:강동구
26110:중구 26140:서구 26170:동구 26200:영도구 26230:부산진구 26260:동래구 26290:남구 26320:북구 26350:해운대구
26380:사하구 26410:금정구 26440:강서구 26470:연제구 26500:수영구 26530:사상구 26710:기장군
27110:중구 27140:동구 27170:서구 27200:남구 27230:북구 27260:수성구 27290:달서구 27710:달성군 27720:군위군
28125:제물포구 28140:제물포구 28155:영종구 28177:미추홀구 28185:연수구 28200:남동구 28237:부평구 28245:계양구
28275:서해구 28290:검단구 28710:강화군 28720:옹진군
12110:목포시 12130:여수시 12150:순천시 12170:나주시 12190:광양시
12210:동구 12240:서구 12270:남구 12300:북구 12330:광산구 12710:담양군 12720:곡성군 12730:구례군 12740:고흥군
12750:보성군 12760:화순군 12770:장흥군 12780:강진군 12790:해남군 12800:영암군 12810:무안군 12820:함평군 12830:영광군
12840:장성군 12850:완도군 12860:진도군 12870:신안군
30110:동구 30140:중구 30170:서구 30200:유성구 30230:대덕구
31110:중구 31140:남구 31170:동구 31200:북구 31710:울주군
4111:수원시 4113:성남시 41150:의정부시 4117:안양시 4119:부천시 41210:광명시 41220:평택시 41250:동두천시 4127:안산시
4128:고양시 41290:과천시 41310:구리시 41360:남양주시 41370:오산시 41390:시흥시 41410:군포시 41430:의왕시 41450:하남시
4146:용인시 41480:파주시 41500:이천시 41550:안성시 41570:김포시 4159:화성시 41610:광주시 41630:양주시 41650:포천시
41670:여주시 41800:연천군 41820:가평군 41830:양평군
51110:춘천시 51130:원주시 51150:강릉시 51170:동해시 51190:태백시 51210:속초시 51230:삼척시 51720:홍천군 51730:횡성군
51750:영월군 51760:평창군 51770:정선군 51780:철원군 51790:화천군 51800:양구군 51810:인제군 51820:고성군 51830:양양군
4311:청주시 43130:충주시 43150:제천시 43720:보은군 43730:옥천군 43740:영동군 43745:증평군 43750:진천군 43760:괴산군
43770:음성군 43800:단양군
4413:천안시 44150:공주시 44180:보령시 44200:아산시 44210:서산시 44230:논산시 44250:계룡시 44270:당진시 44710:금산군
44760:부여군 44770:서천군 44790:청양군 44800:홍성군 44810:예산군 44825:태안군
5211:전주시 52130:군산시 52140:익산시 52180:정읍시 52190:남원시 52210:김제시 52710:완주군 52720:진안군 52730:무주군
52740:장수군 52750:임실군 52770:순창군 52790:고창군 52800:부안군
4711:포항시 47130:경주시 47150:김천시 47170:안동시 47190:구미시 47210:영주시 47230:영천시 47250:상주시 47280:문경시
47290:경산시 47730:의성군 47750:청송군 47760:영양군 47770:영덕군 47820:청도군 47830:고령군 47840:성주군 47850:칠곡군
47900:예천군 47920:봉화군 47930:울진군 47940:울릉군
4812:창원시 48170:진주시 48220:통영시 48240:사천시 48250:김해시 48270:밀양시 48310:거제시 48330:양산시 48720:의령군
48730:함안군 48740:창녕군 48820:고성군 48840:남해군 48850:하동군 48860:산청군 48870:함양군 48880:거창군 48890:합천군
50110:제주시 50130:서귀포시
""".split())
# 위 표에 없는 코드(인천 옛 중구 28110·서구 28260, 대전 30000, 세종 36110 등)는 시군구 빈값 = 시도 단위


def sido_of(code):
    if code[:2] == "12":                      # 전남광주통합특별시 → 앱은 광주·전남 분리 유지
        return "광주" if "12200" <= code < "12400" else "전남"
    return SIDO.get(code[:2])


def sigungu_of(code):
    return SIGUNGU_NAMES.get(code) or SIGUNGU_NAMES.get(code[:4], "")


def regions(zip_cd):
    """zipCd → [(sido, sigungu), ...]. 시도마다 1개. 시군구는 코드가 그 시군구 하나뿐일 때만 채움"""
    codes = [c.strip() for c in (zip_cd or "").split(",") if c.strip()]
    by_sido = {}
    for c in codes:
        s = sido_of(c)
        if s:
            by_sido.setdefault(s, set()).add(sigungu_of(c))
    if not by_sido or len(by_sido) >= 15:
        return [("전국", "")]
    return [(s, next(iter(g)) if len(g) == 1 else "") for s, g in by_sido.items()]


def category_of(p):
    """온통청년 대·중분류 → 앱 분야 (취업·주거·금융·창업·교육·건강·문화·청년활동)"""
    l, m = p["lclsfNm"].split(",")[0], p["mclsfNm"].split(",")[0]
    if l.startswith("일자리"):
        return "창업" if m == "창업" else "취업"
    if l.startswith("주거"):
        return "주거"
    if l.startswith("교육"):
        return "교육"
    if l.startswith("참여"):
        return "청년활동"
    if m == "건강":
        return "건강"
    return "금융" if "금융" in m else "문화"


def income_of(p):
    """소득 상한(기준 중위소득 %). 소득기타·추가자격·지원내용에서 'OO 중위소득 N% 이하' 첫 값. 없으면 None"""
    text = " ".join(p.get(k) or "" for k in ("earnEtcCn", "addAplyQlfcCndCn", "plcySprtCn"))
    m = re.search(r"중위소득\s*(\d+)\s*%\s*(?:이하|이내)", text)
    return int(m.group(1)) if m else None


# 정책취업요건코드(jobCd) → 앱 '현재 상태' 값 (db.STATUSES)
JOB_STATUS = {"0013001": ["중소기업", "중견기업", "대기업", "공무원", "공공기관"],  # 재직자
              "0013002": ["개인사업자"], "0013003": ["구직"], "0013004": ["프리랜서", "특고"],
              "0013006": ["창업준비", "개인사업자"], "0013008": ["농업인"]}
EXCLUDE_WORDS = {"공무원": r"공무원", "대학생": r"재학생|휴학생|대학생", "개인사업자": r"사업자\s*등록|자영업"}


def status_of(p):
    """(eligible_status, exclude_status). 취업요건 '제한없음'이면 '전체', 일용·단기·기타만 있으면 빈값(공고 확인 필요)"""
    jobs, school, sbiz = (set((p.get(k) or "").split(",")) for k in ("jobCd", "schoolCd", "sbizCd"))
    if "0013010" in jobs:
        eligible = ["전체"]
    else:
        eligible = [s for j in sorted(jobs) for s in JOB_STATUS.get(j, [])]
        if "0013001" in jobs and "0014001" in sbiz:       # 재직자 + 중소기업 특화 → 중소기업만
            eligible = [s for s in eligible if s not in ("중견기업", "대기업", "공무원", "공공기관")]
        if "0049005" in school:                            # 대학 재학
            eligible.append("대학생")
        if "0014006" in sbiz:                              # 농업인 특화
            eligible.append("농업인")
    limit = p.get("ptcpPrpTrgtCn") or ""
    exclude = [s for s, rx in EXCLUDE_WORDS.items() if re.search(rx, limit) and s not in eligible]
    return ",".join(dict.fromkeys(eligible)), ",".join(exclude)


LOAN_CODES = ("0042003", "0042007")   # 정책제공방법: 직접대출, 대출보증
AUTO_RE = re.compile(r"별도\s*(?:의\s*)?신청\s*(?:없이|불필요|절차\s*없이)|신청\s*불필요|자동\s*(?:지급|지원|선정|적용)")


def apply_type_of(p):
    """loan: 대출·대부·융자 상품(대출이자 '지원'은 현금이라 제외) / auto: 신청 없이 지급 / 나머지 apply"""
    title = p["plcyNm"]
    sprt = (p.get("plcySprtCn") or "").strip()
    if (p.get("plcyPvsnMthdCd") in LOAN_CODES or (re.search(r"대출|대부|융자", title) and "이자" not in title)
            or sprt.startswith("융자")):   # 예: '직업훈련 생계비대부사업', 지원내용 '융자, 이차보전 지원'
        return "loan"
        return "loan"
    if AUTO_RE.search((p.get("plcyAplyMthdCn") or "") + (p.get("plcySprtCn") or "")):
        return "auto"
    return "apply"


UNIT = {"억": 10**8, "천만": 10**7, "백만": 10**6, "십만": 10**5, "만": 10**4, "천": 10**3, "": 1}
AMOUNT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(억|천만|백만|십만|만|천)?\s*원(?!\s*(?:이하|이상|미만|초과))")
# 개인이 받는 돈이 아닌 금액이 들어 있는 줄 (예산·사업비·자격 기준·사업장 지원)
SKIP_WORDS = ("사업비", "예산", "총액", "재산", "자산", "주택가격", "매출", "소득", "보증금", "연봉", "임금",
              "인건비", "사업장", "기업당", "기업별", "업체당", "개소당", "단체당", "지자체", "개소", "운영비", "장비비", "억원이하", "납입")
LOAN_WORDS = ("대출", "융자", "금리", "보증")


def parse_amount(text, loan=False):
    """지원내용 글 → 1인 1년 최대 수령액(원, 연 기준). 못 찾으면 None(현물·기타)
    - '월 30만원 × 6개월' → 180만원 (같은 줄의 'N개월'을 곱함, 최대 12개월. 기간이 없으면 12개월분)
    - 여러 해 총액('2년간 2,000만원')은 1년치로 나눔. 시급·시간당·1일 금액은 연액을 알 수 없어 뺌
    - 여러 금액이면 가장 큰 값 (예: 여성 200만원·남성 30만원 → 200만원)
    - 대출·융자 줄의 1천만원 이상 금액은 loan=True(대출 정책)일 때만 씀 → 대출 한도
    """
    best = None
    month_re = r"(\d+)\s*개월(?!\s*(?:이상|이후|이내|미만|근속))"   # 'N개월 이상'은 조건이라 기간 아님
    whole = re.search(month_re, text or "")             # 같은 줄에 기간이 없으면 글 전체에서 찾은 기간을 씀
    for line in re.split(r"[\n/○❍•▪■□◆◇※]", (text or "").replace("\r", "")):
        if any(w in line.replace(" ", "") for w in SKIP_WORDS):
            continue
        if re.search(r"시급|시간당", line):   # 시급 단가는 총액이 아님 (예: 근로장학금 12,790원)
            continue
        months = re.search(month_re, line)
        years = re.search(r"(\d)\s*년간", line)
        n = int(months.group(1)) if months else 12 * int(years.group(1)) if years else None
        monthly_n = n or (int(whole.group(1)) if whole else None)
        loan_line = any(w in line for w in LOAN_WORDS)
        for m in AMOUNT_RE.finditer(line):
            num = float(m.group(1).replace(",", "") or 0)
            won = int(num * UNIT[m.group(2) or ""])
            before = line[max(0, m.start() - 6):m.start()]
            after = line[m.end():m.end() + 4]
            # 일 단가는 지급일수를 몰라 연액이 아님 (예: 구직급여 '상한액은 1일 66,000원')
            if re.search(r"1\s*일\s*$|일당|하루|일\s*(?:최대|상한|한도)\s*$", before) or re.match(r"\s*/\s*일", after):
                continue
            if "제외" in line[m.end():m.end() + 10]:   # '본인부담금 3만원(월)을 제외한 월임대료 전액' → 3만원은 내는 돈
                continue
            # 저축 매칭 통장은 '월'이 안 적혀도 월 저축액임 (예: '청년 10만원 저축시 1:1 市 매칭 지원')
            match_saving = won < 10**6 and re.search(r"저축|적립", line) and re.search(r"매칭|동일|같은\s*금액|두\s*배|1\s*:\s*1", line)
            if (re.search(r"월", before) and "개월" not in before) or re.match(r"\s*/\s*(인\s*/\s*)?월", after) or match_saving:
                won *= min(monthly_n or 12, 12)          # 월 지급 → 1년치 (기간이 1년보다 짧으면 그 기간만)
            elif n and n > 12 and not loan_line:
                won = won * 12 // n              # 여러 해 총액 → 1년치
            if loan_line and won >= 10**7 and not loan:
                continue
            if 10_000 <= won <= (5 * 10**8 if loan else 10**8):   # 만원 미만, 1억(대출 5억) 초과는 오인식으로 봄
                best = max(best or 0, won)
    return best


def parse_years(text):
    """지원내용 글 → 최대 지원 기간(년). 'N년간', '최대 N년', '13개월 이상 기간'을 찾고 가장 긴 값. 1년 이하·못 찾으면 None"""
    t = text or ""
    years = [int(y) for y in re.findall(r"(\d{1,2})\s*년\s*(?:간|동안)|최대\s*(\d{1,2})\s*년(?!도)", t) for y in y if y]
    years += [-(-int(m) // 12) for m in re.findall(r"(\d+)\s*개월(?!\s*(?:이상|이후|이내|미만|근속))", t)]
    best = max([y for y in years if 1 < y <= 10], default=None)   # 10년 넘으면 오인식으로 봄
    return best


INFRA_CODES = ("0042001", "0042012")   # 정책제공방법: 인프라 구축, 경제적 규제 → 기관 사업
# 청년이 직접 참여하는 교육·인턴·상담·활동 → 기관 점수가 높아도 개인으로 남김 (사용자 결정 2026-12-14)
PARTICIPATE_RE = re.compile(r"교육|강의|특강|아카데미|인턴|일\s?경험|멘토링|컨설팅|상담|모집|선발|입주|체험|연수|봉사|캠프|동아리|아침밥|참가자|참여자")
INSTITUTION_TITLE_RE = re.compile(r"홍보|제안소|채용\s?확대|공유대학|연구소|협의체|위원회|포럼|정책\s?(?:연구|수립)|실태\s?조사|거버넌스|기반\s?(?:구축|조성)")


def beneficiary_of(p):
    """'개인' | '기관' | '확인필요'. 시행계획 글과 같은 classify_beneficiary 점수 + 온통청년 코드로 보정"""
    from preprocess import classify_beneficiary
    title = p["plcyNm"]
    if INSTITUTION_TITLE_RE.search(title):
        return "기관"
    if PARTICIPATE_RE.search(title + " " + (p.get("plcySprtCn") or "")):
        return "개인"
    text = (f"지원대상: {p.get('addAplyQlfcCndCn', '')}\n지원내용: {p.get('plcySprtCn', '')}\n"
            f"{p.get('plcyExplnCn', '')}")
    label = classify_beneficiary(text, title)[0]
    if label != "개인" and (p.get("plcyPvsnMthdCd") in INFRA_CODES or "정책인프라구축" in p.get("mclsfNm", "")):
        return "기관"
    return label


# 'OO 외 거주 청년' 대상 이주·정착 사업 → 그 시도에 이미 사는 사람은 대상이 아님
# '타 지역 거주자도 전입 시 가능'은 주민도 대상이라 안 봄. '도내·외 거주'처럼 내·외를 같이 쓴 것도 제외
OUTSIDE_RE = re.compile(r"(\S{1,15}?)\s?(?<![내,·])외\s?(?:지역\s?)?(?:에\s?)?거주")


def outside_tags(p, sido):
    """['경북 외 거주자'] 같은 태그. 거주 시도를 못 정하면 []"""
    text = " ".join(str(p.get(k) or "") for k in ("addAplyQlfcCndCn", "plcyExplnCn", "plcySprtCn"))
    m = OUTSIDE_RE.search(text)
    if not m:
        return []
    from rag import guess_regions, SIDO_ALIASES
    homes, names = guess_regions(m.group(1) or "")
    # '경북 외'처럼 시도 이름일 때만. '관외'·'시 외'는 시군 단위라 다른 시군 주민은 대상일 수 있음
    if not names or any(n not in SIDO_ALIASES for n in names):
        return []
    return [f"{h} 외 거주자" for h in sorted(homes)]


def age_of(v):
    return int(v) if (v or "").isdigit() and int(v) > 0 else None


def ymd(s):
    s = s.strip()
    return f"{s[:4]}.{s[4:6]}.{s[6:]}" if len(s) == 8 else s


# 행사·교육·상담처럼 돈을 주지 않는 사업 (온통청년 키워드 '보조금'이 붙어 와도 떼어냄)
EVENT_RE = re.compile(r"행사|축제|한마당|자조모임|만남|청년의\s*날|공연|박람회|포럼|특강|캠프|네트워킹|교육\s*프로그램|멘토링|상담|현물")
MONEY_RE = re.compile(r"지원금|수당|자금|장려금|\d\s*(?:만|천)?\s*원|실비|비용|수수료|바우처|포인트|치료비|사업화|인건비|활동비|인턴|적금|투자|창업|자산형성|제작비|사업비|지원사업|활동 지원|예술가 지원")


def not_paid(text):
    return bool(EVENT_RE.search(text)) and not MONEY_RE.search(text)


def convert(p):
    """API 정책 1건 → posts 글 dict 리스트 (지역 수만큼)"""
    sprt = (p.get("plcySprtCn") or "").replace("\r", "").strip()
    body = f"{p['plcyExplnCn'].strip()}\n\n원문 요약: {sprt}"
    if p.get("addAplyQlfcCndCn", "").strip():
        body += f"\n\n추가 자격: {p['addAplyQlfcCndCn'].strip()}"
    body += "\n\n※ 출처: 온통청년(youthcenter.go.kr). 세부 자격·소득 기준은 공고문 확인 필요."
    income = income_of(p)
    tags = ["온통청년"] + [t for t in p.get("plcyKywdNm", "").split(",") if t]
    if not_paid(p.get("plcyNm", "") + " " + sprt):
        tags = [t for t in tags if t != "보조금"]
    if income or p.get("earnCndSeCd") in ("0043002", "0043003"):   # 소득 기준 있음 → '소득 조건 확인 필요' 배지 대상
        tags.append("중위소득")
    kind = apply_type_of(p)
    eligible, exclude = status_of(p)
    aply = p.get("aplyYmd") or ""
    posts = []
    regs = gwangju_fix(regions(p.get("zipCd")), p["plcyNm"])
    if regs == [("전국", "")]:   # 예: 전남광주통합특별시 '대학생 무한도전 벤처창업 원정대'가 지역코드 없이 전국으로 들어옴
        regs = [local_of(p.get("sprvsnInstCdNm"), p["plcyNm"] + body) or ("전국", "")]
    for sido, sigungu in regs:
        posts.append({
            "title": p["plcyNm"].strip(),
            "body": body,
            "agency": agency(sido, sigungu, p.get("sprvsnInstCdNm", "")),
            "category": category_of(p),
            "sido": sido,
            "sigungu": sigungu,
            "age_min": age_of(p.get("sprtTrgtMinAge")),
            "age_max": age_of(p.get("sprtTrgtMaxAge")),
            # shortcut: 지원내용 글에서 정규식으로 뽑은 값(약 28%만 잡힘). 틀린 값은 관리자 화면에서 수정
            "support_amount": parse_amount(sprt, loan=kind == "loan"),
            "support_type": sprt.split("\n")[0][:100],
            "support_years": parse_years(sprt),
            "apply_period": " ~ ".join(ymd(x) for x in aply.split("~")) if aply else "상시·공고 확인",
            # 신청·참고 링크가 없으면 온통청년 정책 상세 페이지
            "apply_url": p.get("aplyUrlAddr") or p.get("refUrlAddr1")
                         or f"https://www.youthcenter.go.kr/youthPolicy/ythPlcyTotalSearch/ythPlcyDetail/{p['plcyNo']}",
            "tags": ",".join(dict.fromkeys(tags + outside_tags(p, sido))),
            "apply_type": kind,
            "eligible_status": eligible,
            "exclude_status": exclude,
            "income_limit": income,
            "gender": "여성" if re.search(r"여성|여대생", p["plcyNm"]) else "",
            "source_id": p["plcyNo"] if len(regs) == 1 else f"{p['plcyNo']}:{sido}",
        })
    return posts


def gwangju_fix(regs, title):
    """통합특별시가 코드 27개를 다 넣고 등록한 글: 제목에 한쪽 지역만 있으면 그쪽만 남김 ('광주특별시'는 통합시 약칭이라 제외)"""
    if {s for s, _ in regs} != {"광주", "전남"}:
        return regs
    t = title.replace("광주특별시", "")
    gj, jn = "광주" in t, bool(re.search(r"전남|전라남도", t))
    if gj != jn:
        return [r for r in regs if r[0] == ("광주" if gj else "전남")]
    return regs


AGENCY_SIDO = {"서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주광역": "광주", "대전": "대전", "울산": "울산",
               "세종": "세종", "경기": "경기", "강원": "강원", "충청북도": "충북", "충북": "충북", "충청남도": "충남", "충남": "충남",
               "전북": "전북", "전라북도": "전북", "전라남도": "전남", "전남광주": "통합", "전남": "전남", "경상북도": "경북",
               "경북": "경북", "경상남도": "경남", "경남": "경남", "제주": "제주"}


def local_of(dept, text):
    """지역코드가 '전국'인데 주관기관이 시·도면 그 (시도, 시군구). 타지역 거주자 대상(출향 등)이면 None → 전국 유지"""
    parts = (dept or "").split()
    s = next((v for k, v in AGENCY_SIDO.items() if parts and parts[0].startswith(k)), None)
    if not s or re.search(r"출향|외\s*거주|타\s*지역\s*(?:거주|청년)|관외", text):
        return None
    if s == "통합":   # 전남광주통합특별시: 본문으로 광주/전남 판단 (광주·전남 분리 유지)
        t = text.replace("전남광주통합특별시", "").replace("광주특별시", "")
        s = "전남" if re.search(r"전남|전라남도|22개\s*시군|도내", t) else "광주" if "광주" in t else None
        if not s:
            return None
    sg = parts[1] if len(parts) > 1 and re.fullmatch(r"\S+[시군]", parts[1]) else ""
    return s, sg


def agency(sido, sigungu, dept):
    """'지역경제과'처럼 부서명만 오면 앞에 지역을 붙임 (이미 지역명이 들어 있으면 그대로)"""
    place = sigungu or ("" if sido == "전국" else sido)
    return dept if not place or place in dept else f"{place} {dept}".strip()


def norm(title):
    return re.sub(r"[\s()\[\]（）·ㆍ'\"‘’“”]", "", title or "")


def fetch_all(key, limit=None):
    items, page = [], 1
    while True:
        r = requests.get(API_URL, params={"apiKeyNm": key, "pageNum": page, "pageSize": PAGE_SIZE, "rtnType": "json"}, timeout=60)
        r.raise_for_status()
        data = r.json()
        if data.get("resultCode") != 200:
            raise SystemExit(f"API 오류: {data.get('resultMessage')}")
        batch = data["result"]["youthPolicyList"]
        items += batch
        if not batch or len(items) >= data["result"]["pagging"]["totCount"] or (limit and len(items) >= limit):
            return items[:limit] if limit else items
        page += 1


def review_all(posts):
    """정책번호 → 글 dict. LLM 판정 + 본문 근거 단어 검사 → {정책번호: 바꿀 칼럼}. 지역만 다른 글은 정책번호당 1번만 판정"""
    from scripts.judge_status import judge
    from scripts.apply_status_judge import merged
    keys = list(posts)
    with ThreadPoolExecutor(10) as ex:
        results = list(ex.map(lambda k: judge(posts[k]), keys))
    return {k: merged(j, posts[k]["title"], posts[k]["body"], posts[k]["eligible_status"], posts[k]["exclude_status"])
            for k, j in zip(keys, results) if "error" not in j}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="DB에 안 넣고 변환 결과만 출력")
    ap.add_argument("--limit", type=int, help="앞에서 N건만 처리")
    ap.add_argument("--no-review", action="store_true", help="LLM 검토 없이 API 값 그대로 저장")
    args = ap.parse_args()

    load_dotenv(".env")
    key = os.environ.get("YOUTH_API_KEY", "").strip()
    if not key:
        raise SystemExit(".env 에 YOUTH_API_KEY 가 없음")

    items = fetch_all(key, args.limit)
    db.init_db()  # source_id 칼럼이 없으면 추가됨
    conn = db.get_conn()
    have_ids = {r[0] for r in conn.execute("SELECT source_id FROM posts WHERE source_id IS NOT NULL")}
    have_titles = {(norm(r[0]), r[1]) for r in conn.execute("SELECT title, sido FROM posts WHERE source_id IS NULL")}
    conn.close()

    added = dup_id = dup_title = skip_inst = 0
    new = []   # (API 정책, 글) — 검토는 새로 넣을 글만
    for p in items:
        if beneficiary_of(p) == "기관":
            skip_inst += 1     # 기관 운영 사업(연구소·홍보·위원회 등)은 청년 개인 지원이 아니라 안 넣음
            continue
        for post in convert(p):
            if post["source_id"] in have_ids:
                dup_id += 1
                continue
            if (norm(post["title"]), post["sido"]) in have_titles:
                dup_title += 1     # 기존 글(시행계획 등)과 같은 정책 → 새로 안 넣음
                continue
            new.append((p, post))
            have_ids.add(post["source_id"])  # 제목 겹침은 기존 글하고만 봄 (API 안에는 시군마다 같은 이름 정책이 많음)
            added += 1
    reviews = {} if args.no_review else review_all({p["plcyNo"]: post for p, post in new})
    for i, (p, post) in enumerate(new):
        fields = {"api_eligible_status": post["eligible_status"], "api_exclude_status": post["exclude_status"]}
        fields.update(reviews.get(p["plcyNo"], {}))
        if args.dry_run:
            if i < 5:
                print(json.dumps({**post, **fields}, ensure_ascii=False, indent=1))
            continue
        pid = db.add_post({**post, **fields})
        conn = db.get_conn()   # 검토 칼럼은 POST_FIELDS(관리자 폼)에 없어서 따로 씀
        conn.execute(f"UPDATE posts SET {', '.join(k + '=?' for k in fields)} WHERE id=?", [*fields.values(), pid])
        conn.commit()
        conn.close()
    if reviews:
        print(f"LLM 검토 {len(reviews)}건 (실패 {sum(1 for p, _ in new if p['plcyNo'] not in reviews)}건은 API 값 그대로)")
    label = "추가 예정" if args.dry_run else "추가"
    print(f"API {len(items)}건 → {label} {added}건, 이미 있음(정책번호) {dup_id}건, 기존 글과 제목·시도 겹침 {dup_title}건, 기관 사업 제외 {skip_inst}건")


if __name__ == "__main__":
    main()
