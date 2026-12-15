"""
rag.py — 질문 → 검색(retrieve) → 프롬프트(build_prompt) → 답변(ask)
시험: python rag.py "부산 사는 27살인데 월세 지원 얼마 받아?"
"""
from openai import OpenAI
import logging
import os
import re
import sys
import time

import chromadb
from dotenv import load_dotenv

load_dotenv()

CHROMA_PATH = "chroma_db"
COLLECTION = "policies"
EMBED_MODEL = "Qwen/Qwen3-Embedding-8B"   # rag_index.py와 같은 모델
# Qwen3 임베딩은 질문에만 지시문을 붙이면 검색이 더 잘 됨 (자료 쪽엔 안 붙임)
QUERY_INSTRUCT = "Instruct: 청년 지원 정책 질문에 맞는 정책 자료를 찾음\nQuery: "
TOP_K = 5            # 가져올 조각 수
MAX_DISTANCE = 0.35  # 코사인 거리 기준선. 이보다 먼 조각은 버림 (2026-12-12 재임베딩 후 시험: 정책 0.17~0.32, 무관 0.44)

SYSTEM_PROMPT = """너는 청년정책 안내 도우미야
규칙:
1. 아래 [자료]에 있는 내용만 근거로 답함. 자료에 없으면 "제공된 자료에서 찾지 못했습니다"라고 답함"
2. 문장마다 근거가 된 자료번호를 [1], [2]처럼 표시함
3. 금액은 자료에 적힌 대로 '최대 N원' 형식으로 말하고, 직접 계산하거나 추측하지 않음.
4. [사용자 조건]과 자료의 대상(나이, 지역, 소득, 상태)가 맞지 않으면 그점을 알려줌
5. 수혜 대상이 '확인필요'인 자료는 "개인에게 지원되지 않는 사업일 수 있습니다" 라고 덧붙임.
6. 한국어로 짧고 명확하게 답하고, 문장은 합니다 체로 끝냄.
7. 반드시 한국어로만 답함. 질문이 다른 언어여도 한국어로 답하고, 생각 과정은 쓰지 않고 답만 씀. """

# 모델·DB·LLM 연결은 한 번만 (요청마다 로드하면 매번 수십 초)
_embed = OpenAI(base_url="https://api.deepinfra.com/v1/openai",
                api_key=os.getenv("DEEPINFRA_API_KEY"))
_collection = chromadb.PersistentClient(path=CHROMA_PATH).get_or_create_collection(
    COLLECTION, metadata={"hnsw:space": "cosine"})
_llm = OpenAI(base_url=os.getenv("LLM_BASE_URL"), api_key=os.getenv("LLM_API_KEY"))
LLM_MODEL = os.getenv("LLM_MODEL", "auto")
log = logging.getLogger("rag")

# 문지기: 청년정책 질문인지 LLM에 물음. 라벨을 늘리려면 프롬프트와 CLASSIFY_LABELS만 고침
# 현재 ask()에서 호출 안 함 (2026-12-12: 정책 질문 오차단·질문당 약 2초 지연으로 비활성, Day5 Agent용으로 남김)
CLASSIFY_PROMPT = ("다음 질문이 청년정책(지원금·일자리·주거·교육·금융·복지·참여 등) 관련 질문인가? "
                   "'예' 또는 '아니오' 한 단어로만 답하라.\n질문: {question}")
CLASSIFY_LABELS = [("아니", "off_topic"), ("예", "policy"), ("네", "policy")]   # 응답 앞부분 → 라벨
CLASSIFY_TIMEOUT = 5   # 초. 넘으면 unknown으로 통과
OFF_TOPIC_ANSWER = "청년정책(지원금·일자리·주거·교육·금융·복지 등) 관련 질문에만 답할 수 있습니다."

SOURCE_NAMES = {"central_card": "중앙부처 과제카드"}

# ===== 질문 속 지명 → 시도 추정 =====
from scripts.import_youth_api import SIGUNGU_NAMES, sido_of   # 시군구 코드표(보령시→충남)를 그대로 씀

SIDO_ALIASES = {"서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주광역시": "광주", "광주": "광주",
                "대전": "대전", "울산": "울산", "세종": "세종", "경기": "경기", "강원": "강원", "충북": "충북",
                "충청북도": "충북", "충남": "충남", "충청남도": "충남", "전북": "전북", "전라북도": "전북",
                "전남": "전남", "전라남도": "전남", "경북": "경북", "경상북도": "경북", "경남": "경남",
                "경상남도": "경남", "제주": "제주"}
# '시·군'을 뗀 짧은 이름 중 일반 낱말과 겹치는 것 (예: 예산군→'예산', 장수군→'장수'). 이건 '예산군'처럼 전체 이름만 인식
STEM_STOP = {"음성", "고령", "영양", "예산", "영동", "진도", "부여", "공주", "인제", "보은", "장수", "남해", "양산",
             "상주", "고양", "영광", "장성", "광주", "광주시"}   # 광주시(경기)는 광주광역시를 줄여 부를 때와 헷갈림


def _build_places():
    """지명 → 시도. 여러 시도에 같은 이름이 있으면(중구·서구·고성군 등) 넣지 않음"""
    by_name = {}
    for code, name in SIGUNGU_NAMES.items():
        by_name.setdefault(name, set()).add(sido_of(code))
        if name[-1] in "시군" and len(name) >= 3:             # '목포시' → '목포'
            by_name.setdefault(name[:-1], set()).add(sido_of(code))
    places = {n: next(iter(s)) for n, s in by_name.items() if len(s) == 1 and n not in STEM_STOP}
    places.update(SIDO_ALIASES)
    return places


PLACES = _build_places()
_PLACE_RE = re.compile("|".join(sorted(map(re.escape, PLACES), key=len, reverse=True)))   # 긴 이름부터 (남양주 > 양주)


def guess_regions(question):
    """질문 속 지명 → ({시도, ...}, [찾은 지명]). 예: '목포 청년 월세' → ({'전남'}, ['목포'])"""
    names = list(dict.fromkeys(_PLACE_RE.findall(question or "")))
    return {PLACES[n] for n in names}, names


def _where(sidos):
    regions = sorted(set(sidos)) + ["전국"]
    return {"$and": [
        {"sido": {"$in": regions}},
        {"beneficiary": {"$in": ["개인", "확인필요"]}},
    ]}

def search_regions(question, sido=None):
    """검색할 시도 목록과 안내 문구. 질문에 지명이 있으면 고른 시도보다 질문 지명을 우선함
    반환 ([시도, ...], note) — note는 고른 시도와 다른 지역으로 찾았을 때만 문장, 아니면 None"""
    guessed, names = guess_regions(question)
    if not guessed:
        return ([sido] if sido else []), None
    note = None
    if sido and sido not in guessed:
        note = f"※ 선택한 시도({sido})와 다른 지역({', '.join(sorted(guessed))} {' '.join(names)}) 기준으로 답합니다."
    return sorted(guessed), note


def retrieve(question, sido=None, k=TOP_K, regions=None):
    """질문과 뜻이 가까운 조각 k개 → 기준선 넘는 조각 버림 → 같은 정책(제목+시도) 중복 제거. [{text, meta, distance}]
    regions를 주면 그 시도들 + 전국에서 찾음 (없으면 sido + 전국)"""
    resp = _embed.embeddings.create(model=EMBED_MODEL, input=[QUERY_INSTRUCT + question],
                                    encoding_format="float")
    qvec = [resp.data[0].embedding]
    regions = regions if regions is not None else ([sido] if sido else [])
    res = _collection.query(query_embeddings=qvec, n_results=k * 2, where=_where(regions))  # 중복 빼고도 k개 남게 넉넉히
    docs, seen = [], set()
    # query는 질문 여러 개를 받는 구조라 [0]으로 첫 질문 결과를 꺼냄
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        key = (re.sub(r"\s|\(.*?\)", "", meta.get("title", "")), meta.get("sido"))   # 온통청년에 다른 번호로 중복 등록된 정책
        if dist > MAX_DISTANCE or (meta.get("source") == "post" and key in seen):
            continue
        seen.add(key)
        docs.append({"text": text, "meta": meta, "distance": round(dist, 3)})
    return docs[:k]

def source_label(meta):
    """출처 문구. 예: '부산 시행계획 21쪽 · 청년 사회진입 활동비'"""
    if meta.get("source") == "post":
        return f"게시판 #{meta.get('post_id')} · {meta.get('title', '')}"
    file = meta.get("file", "")
    name = next((v for k, v in SOURCE_NAMES.items() if file.startswith(k)), None)
    name = name or f"{meta.get('sido', '')} 시행계획"
    title = f" · {meta['title']}" if meta.get("title") else ""
    return f"{name} {meta.get('page', '?')}쪽{title}"

def snippet(text, n=200):
    """화면 말풍선용 원문 앞부분. 첫 줄이 [제목]이면 빼고 공백 정리"""
    lines = text.split("\n")
    if lines and lines[0].startswith("[") and lines[0].rstrip().endswith("]"):
        lines = lines[1:]
    s = " ".join(" ".join(lines).split())
    return s[:n] + ("…" if len(s) > n else "")

def build_prompt(question, docs, profile=None):
    """[사용자 조건] + [자료] 번호 목록 + [질문]"""
    p = profile or {}
    cond = (f"성별 {p.get('gender', '-')}, 만 {p.get('age', '-')}세, 지역 {p.get('sido', '-')}, "
            f"분야 {p.get('category', '-')}, 현재 상태 {p.get('status', '-')}, 중위소득 {p.get('income', '-')}")
    blocks = []
    for n, d in enumerate(docs, start=1):
        who = d["meta"].get("beneficiary", "")
        blocks.append(f"[{n}] (출처: {source_label(d['meta'])} / 수혜 대상: {who})\n{d['text']}")
    return f"[사용자 조건]\n{cond}\n\n[자료]\n" + "\n\n".join(blocks) + f"\n\n[질문]\n{question}"


def classify_question(question):
    """{label: policy|off_topic|unknown, raw, ms}. 오류·애매하면 unknown (정책 질문을 막는 게 더 나쁨)"""
    t0 = time.perf_counter()
    raw, label = "", "unknown"
    try:
        resp = _llm.with_options(timeout=CLASSIFY_TIMEOUT, max_retries=0).chat.completions.create(
            model=LLM_MODEL, temperature=0, max_tokens=300,   # 생각하는 모델은 생각에도 토큰을 씀. 10이면 생각 도중 잘림
            messages=[{"role": "user", "content": CLASSIFY_PROMPT.format(question=question)}])
        raw = resp.choices[0].message.content or ""
        # 생각 과정 태그 제거 → 마지막 줄의 따옴표·공백 제거 후 앞부분으로 판정
        lines = re.sub(r"<think>.*?(</think>|$)", "", raw, flags=re.S).strip().splitlines() or [""]
        ans = lines[-1].strip(" \t'\"*.")
        label = next((lab for pre, lab in CLASSIFY_LABELS if ans.startswith(pre)), "unknown")
    except Exception as e:
        raw = f"ERROR: {e}"
    result = {"label": label, "raw": raw, "ms": round((time.perf_counter() - t0) * 1000)}
    log.info("classify %s %dms raw=%r q=%r", label, result["ms"], raw, question)
    return result


def search(question, profile=None):
    """검색만 함 (LLM 호출 X). Agent의 rag_search와 ask()가 같이 씀
    반환 {"note", "docs": retrieve 결과, "sources": 화면용 출처}"""
    sido = (profile or {}).get("sido")
    regions, note = search_regions(question, sido)
    docs = retrieve(question, regions=regions)
    sources = [{"no": n, "label": source_label(d["meta"]), "distance": d["distance"],
                "snippet": snippet(d["text"]), "post_id": d["meta"].get("post_id")}   # 게시판 글이면 번호 (PDF는 None)
               for n, d in enumerate(docs, start=1)]
    return {"note": note, "docs": docs, "sources": sources}


def ask(question, profile=None):
    """RAG 전체. 반환 {"answer", "sources"}. 근거가 0개면 LLM을 부르지 않음 (비용·환각 방지)"""
    found = search(question, profile)
    docs, note = found["docs"], found["note"]
    if not docs:
        return {"answer": "제공된 자료에서 관련 정책을 찾지 못하였습니다. 질문을 바꾸거나 지역을 확인해 주길 바랍니다.",
                "sources": []}
    resp = _llm.chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "system", "content": SYSTEM_PROMPT},
                  {"role": "user", "content": build_prompt(question, docs, profile)}],
        temperature=0.2,   # 낮을수록 자료에 충실하고 덜 지어냄
    )
    answer = resp.choices[0].message.content
    return {"answer": f"{note}\n\n{answer}" if note else answer, "sources": found["sources"]}


if __name__ == "__main__":
    q = sys.argv[1] if len(sys.argv) > 1 else "부산 사는 27살 구직자인데 받을 수 있는 지원금 알려줘"
    for d in retrieve(q, sido="부산"):
        print(d["distance"], source_label(d["meta"]))
    print("\n" + ask(q, {"sido": "부산", "age": 27, "status": "구직"})["answer"])

