"""
preprocess.py — Chroma 적재 전 데이터 전처리

하는 일
  1) SQLite 정책 글 → 검색용 문서(text) + 메타데이터로 정리
  2) data/*.pdf, data/*.txt (시도·중앙 청년정책 시행계획, 과제카드) → 페이지별 텍스트 → 정리 → 청크
     - .txt는 PDF에서 미리 뽑은 텍스트본. '- 12 -' 같은 쪽번호 줄을 기준으로 페이지를 나눔
     - 파일명 규칙: {시도영문}_2026.pdf / central_2026.pdf / central_card_{번호}_{분야영문}.txt
  3) 결과를 data/chunks.json 한 파일로 저장 (rag_index.py가 읽어서 임베딩·upsert 함)

실행
  python preprocess.py            # 전체 실행 + 샘플 3개 출력
  python preprocess.py --show 10  # 샘플 10개 출력
  (PDF 캐시가 없으면 표·그림 추출에 파일당 2~10분 걸림. data/_cache/*.v2.json이 있으면 수십 초)
  필요 패키지(캐시가 없을 때만): pdfplumber, tesseract-ocr(한국어)

chunks.json 형태
  [{"id": "post-3", "text": "...", "metadata": {"source": "post", "post_id": 3, ...}},
   {"id": "doc-busan_2026-p12-0", "text": "[과제명]\n...", "metadata": {"source": "pdf", "doc_type": "plan", "file": ..., "page": 12, "sido": "부산", "title": ...}}]
"""
import argparse
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path


import db

DATA_DIR = Path("data")
OUT_PATH = DATA_DIR / "chunks.json"
OVERRIDES_PATH = DATA_DIR / "beneficiary_overrides.json"   # 사람이(또는 Claude가) 직접 정한 분류 → 규칙보다 우선
IMAGE_NOTES_PATH = DATA_DIR / "image_notes.json"   # 그림 쪽 내용 정리 (OCR 대신 사람이 읽고 적은 글, 키 '파일명|쪽')
REPORT_PATH = DATA_DIR / "beneficiary_report.csv"   # 과제별 개인/기관 분류 결과 (검토용)
CACHE_DIR = DATA_DIR / "_cache"   # PDF 글자 추출 결과 캐시 (.gitignore 대상)

CHUNK_SIZE = 700      # 청크 최대 글자 수 (임베딩 모델 Qwen3-Embedding-8B(DeepInfra)는 3.2만 토큰까지 받으므로 넉넉함)
CHUNK_OVERLAP = 100   # 앞 청크 끝부분을 다음 청크 앞에 겹쳐 붙이는 글자 수 (문맥 끊김 방지)
MIN_CHUNK_LEN = 50    # 이보다 짧은 청크는 버림 (목차 한 줄, 표 머리 등 의미 없는 조각)

# 파일명에 들어있는 단어 → 시도 이름 (seed.json의 sido 표기와 맞춤)
SIDO_KEYWORDS = {
    "seoul": "서울", "서울": "서울", "busan": "부산", "부산": "부산",
    "daegu": "대구", "대구": "대구", "incheon": "인천", "인천": "인천",
    "gwangju": "광주", "광주": "광주", "daejeon": "대전", "대전": "대전",
    "ulsan": "울산", "울산": "울산", "sejong": "세종", "세종": "세종",
    "gyeonggi": "경기", "경기": "경기", "gangwon": "강원", "강원": "강원",
    "chungbuk": "충북", "충북": "충북", "chungnam": "충남", "충남": "충남",
    "jeonbuk": "전북", "전북": "전북", "jeonnam": "전남", "전남": "전남",
    "gyeongbuk": "경북", "경북": "경북", "gyeongnam": "경남", "경남": "경남",
    "jeju": "제주", "제주": "제주",
}

# 중앙행정기관 자료는 지역 제한 없음 → seed.json과 같은 '전국'으로 표기
CENTRAL_KEYWORD = "central"
# 과제카드 파일명 분야 → 한글 분야 (메타데이터 category)
CATEGORY_KEYWORDS = {
    "jobs": "일자리", "education": "교육·직업훈련", "housing": "주거",
    "welfare": "금융·복지·문화", "participation": "참여·기반",
}
# 과제(사업) 제목으로 보이는 줄: 'Ⅳ-1-1-(1) 청년미래적금', '과제명 청년미래적금'
TITLE_RES = [
    re.compile(r"^[ⅠⅡⅢⅣⅤⅥ]-\d+-\d+-\(\d+\)\s+(.{2,60})$"),
    re.compile(r"^과제명\s+(.{2,60})$"),
    # 시도 시행계획: '1-1-부산-1 청년 사회진입 활동비 지원 사업 자체' (끝의 자체·국비 등 구분어는 뗌)
    re.compile(r"^\d+-\d+-[가-힣]+-\d+\s+(.{2,60}?)(?:\s+(?:자체|공통|국비|국고|공모|위임|매칭|보조|시비|도비))?$"),
    # 충남 형식: '[1-1-충남-3] 충남일자리종합센터 운영 자체', '1-3-3[2-3-7] 경력단절청년재취업지원 공통'
    re.compile(r"^(?:\d+-\d+-\d+\s*)?\[\d+-\d+-(?:[가-힣]+-)?\d+\]\s*(.{2,60}?)(?:\s+(?:자체|공통|국비|국고|공모|위임|매칭|보조|시비|도비))?$"),
]
# 목차 줄: '1. 일자리 ······· 14' 처럼 점선이 이어지는 줄
TOC_RE = re.compile(r"(?:[·․‥…\.]\s?){5,}")   # '· · · ·'처럼 띄어 쓴 점선도 잡음

# 쪽번호로 보이는 줄: "12", "- 12 -", "12 / 80", "p.12"
PAGE_NUM_RE = re.compile(r"^(-\s*)?\d{1,4}(\s*-)?$|^\d{1,4}\s*/\s*\d{1,4}$|^p\.?\s*\d{1,4}$", re.I)


# ───────────────────────── 공통 ─────────────────────────

def normalize(text):
    """
    글자 단위 정리.
    - NFC 정규화: PDF에서 한글이 자모 분리(ㅎ+ㅏ+ㄴ)로 나오는 경우를 완성형으로 합침
    - 제어문자·이상한 공백(\xa0, 전각 공백 등)을 일반 공백으로 바꿈
    - 연속 공백을 1칸으로 줄임 (줄바꿈은 유지)
    """
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ 　​\t\f\v]", " ", text)
    text = "".join(ch for ch in text if ch == "\n" or unicodedata.category(ch)[0] != "C")
    text = re.sub(r"[ ]{2,}", " ", text)
    return text


def clean_metadata(meta):
    """
    Chroma 메타데이터 정리.
    Chroma는 값으로 str/int/float/bool만 받고 None이면 오류가 나므로 None·빈 문자열은 뺌.
    """
    return {k: v for k, v in meta.items() if v is not None and v != ""}


# ───────────────────────── 정책 글 ─────────────────────────

def build_post_docs():
    """
    SQLite posts → 검색용 문서 목록.
    - db.list_posts()에는 body가 없어서 get_conn()으로 필요한 컬럼을 직접 읽음
    - 문서(text)에는 제목·본문 외에 분야·지역·지원내용·태그도 넣음
      → "부산 주거 지원"처럼 조건 단어로 물어봐도 검색에 걸리게 하기 위함
    - id는 post-{id} 고정 → 다시 실행해도 upsert로 같은 자리에 덮어씀
    """
    conn = db.get_conn()
    rows = conn.execute(
        "SELECT id, title, body, agency, category, sido, sigungu, age_min, age_max, "
        "support_type, tags, apply_type FROM posts ORDER BY id"
    ).fetchall()
    conn.close()

    docs = []
    for r in rows:
        p = dict(r)
        if "시행계획" in (p["tags"] or ""):  # 시행계획에서 옮긴 글은 원문 청크가 이미 있어 건너뜀(중복 검색 방지)
            continue
        region = " ".join(x for x in [p["sido"], p["sigungu"]] if x)
        lines = [
            f"정책명: {p['title']}",
            f"기관: {p['agency'] or ''} / 분야: {p['category'] or ''} / 지역: {region}",
            f"나이: 만 {p['age_min'] or '?'}~{p['age_max'] or '?'}세 / 지원: {p['support_type'] or ''}",
            f"태그: {p['tags'] or ''}",
            normalize(p["body"] or "").strip(),
        ]
        docs.append({
            "id": f"post-{p['id']}",
            "text": "\n".join(lines).strip(),
            "metadata": clean_metadata({
                "source": "post",
                "beneficiary": "개인",   # 게시판 정책은 개인 지원만 올리므로 고정
                "post_id": p["id"],
                "title": p["title"],
                "sido": p["sido"],
                "category": p["category"],
                "apply_type": p["apply_type"],
                "age_min": p["age_min"],
                "age_max": p["age_max"],
            }),
        })
    return docs


# ───────────────────────── PDF ─────────────────────────

def guess_sido(path):
    """파일명에서 시도 이름을 추측함 (예: busan_2026.pdf → 부산). 못 찾으면 빈 문자열."""
    name = path.stem.lower()
    if CENTRAL_KEYWORD in name:
        return "전국"
    for key, sido in SIDO_KEYWORDS.items():
        if key in name:
            return sido
    return ""


def guess_doc_info(path):
    """
    파일명 → 자료 종류·분야.
    - central_card_* → doc_type='card'(과제카드), category=분야
    - 그 외 → doc_type='plan'(시행계획 본문), category 없음
    """
    name = path.stem.lower()
    if "card" in name:
        category = next((v for k, v in CATEGORY_KEYWORDS.items() if k in name), "")
        return "card", category
    return "plan", ""


def read_txt_pages(path):
    """
    텍스트본(.txt) → 페이지 목록. 반환: [(쪽번호, [줄, ...]), ...]
    텍스트본에는 페이지 구분 문자가 없어서 '- 12 -' 쪽번호 줄이 나올 때마다 새 페이지로 봄.
    첫 쪽번호 앞(표지·요약·목차)은 0쪽으로 둠.
    """
    text = normalize(path.read_text(encoding="utf-8", errors="ignore"))
    pages, cur_no, cur = [], 0, []
    for ln in text.split("\n"):
        m = re.match(r"^\s*-\s*(\d{1,4})\s*-\s*$", ln)
        if m:
            pages.append((cur_no, cur))
            cur_no, cur = int(m.group(1)), []
        else:
            cur.append(ln.strip())
    pages.append((cur_no, cur))
    return [(no, lines) for no, lines in pages if any(lines)]


# ── PDF 표·이미지 처리 ────────────────────────────────────────────────
# 표: pdfplumber로 표를 따로 뽑아 '행 이름 — 열 이름: 값' 문장으로 바꿈 (칸이 한 줄로 뭉개지는 문제 해결)
# 그림: 글자가 거의 없는 쪽과 큰 그림(쪽 면적 10% 이상)만 tesseract OCR(한국어)로 글자를 읽음
# 두 작업 모두 느려서(파일당 1~3분) 결과를 data/_cache/{파일명}.v2.json에 저장함.
# → 캐시가 있으면 pdfplumber·tesseract가 설치돼 있지 않아도 됨
TABLE_MARK = "• "          # clean_page가 목록 기호로 보고 줄을 이어 붙이지 않게 앞에 붙임
OCR_MIN_CHARS = 20         # OCR 결과에 한글이 이보다 적으면 버림 (도형·장식 그림)
BIG_IMAGE_RATIO = 0.10     # 쪽 면적 대비 이 비율 이상인 그림만 OCR
EMPTY_CELL_RATIO = 0.4     # 빈 칸이 이 비율을 넘으면 표가 아니라 도식(화살표 흐름도 등)으로 보고 원문 글자 유지


def _cell(v):
    return re.sub(r"\s+", " ", v or "").strip()


def table_to_lines(rows):
    """
    표(행 목록) → 문장 줄 목록. 도식처럼 보이면 None (원래 글자 그대로 둠).
    - 병합 칸(None)은 왼쪽(머리 행)·위쪽(본문 행) 값으로 채움
    - 2열 표: '항목: 내용'
    - 3열 이상: 첫 행(필요하면 둘째 행까지)을 머리로 보고 '행 이름 — 열 이름: 값, ...'
    """
    rows = [list(r) for r in rows if r and any(_cell(c) for c in r)]
    if len(rows) < 2 or max(len(r) for r in rows) < 2:
        return None
    ncol = max(len(r) for r in rows)
    rows = [r + [None] * (ncol - len(r)) for r in rows]
    cells = [c for r in rows for c in r]
    empty = sum(1 for c in cells if not _cell(c))
    if empty / len(cells) > EMPTY_CELL_RATIO or any("⇨" in (c or "") or "→" == _cell(c) for c in cells):
        return None

    # 위쪽 병합(None) 채우기 — 본문 행의 첫 열 등
    grid = []
    for i, r in enumerate(rows):
        line = []
        for j, c in enumerate(r):
            if c is None and i > 0:
                line.append(grid[i - 1][j])
            else:
                line.append(_cell(c))
        grid.append(line)

    if ncol == 2:
        return [f"{TABLE_MARK}{a}: {b}" if a and b else f"{TABLE_MARK}{a or b}" for a, b in grid if a or b]

    # 머리 행: 첫 행. 둘째 행 첫 칸이 병합(None)이면 2단 머리로 보고 합침
    header = []
    last = ""
    for c in rows[0]:
        last = _cell(c) if c is not None else last
        header.append(last)
    body_start = 1
    if rows[1][0] is None and len(rows) > 2:
        header = [(h + " " + _cell(s)).strip() if _cell(s) and _cell(s) != h else h
                  for h, s in zip(header, rows[1])]
        body_start = 2

    out = []
    for r in grid[body_start:]:
        name = r[0]
        pairs = [f"{h}: {v}" for h, v in zip(header[1:], r[1:]) if v and v != name]
        if not pairs:
            if name:
                out.append(f"{TABLE_MARK}{name}")
            continue
        head = f"{header[0]} {name}" if header[0] and name and header[0] != name else (name or header[0])
        out.append(f"{TABLE_MARK}{head} — " + ", ".join(pairs))
    return out or None


def _ocr(page, bbox):
    """쪽의 bbox 영역을 그림으로 그려 tesseract(kor) OCR. tesseract가 없으면 빈 글자."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("tesseract"):
        return ""
    try:
        img = page.crop(bbox).to_image(resolution=200)
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            img.save(f.name)
            res = subprocess.run(["tesseract", f.name, "-", "-l", "kor", "--psm", "6"],
                                 capture_output=True, text=True, timeout=120)
        text = normalize(res.stdout)
    except Exception as e:
        print(f"      OCR 실패: {e}")
        return ""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    # 한글이 거의 없는 줄(깨진 글자·기호)은 버림
    lines = [ln for ln in lines if len(re.findall(r"[가-힣]", ln)) >= 2]
    if sum(len(re.findall(r"[가-힣]", ln)) for ln in lines) < OCR_MIN_CHARS:
        return ""
    return " ".join(lines)


def _inside(obj, boxes):
    cx = (obj["x0"] + obj["x1"]) / 2
    cy = (obj["top"] + obj["bottom"]) / 2
    return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)


def extract_pdf_page(page):
    """
    PDF 1쪽 → 줄 목록.
    표는 그 자리에 문장 줄로 바꿔 넣고(위→아래 순서 유지), 그림 OCR 글자는 그 자리에 '• [그림] ...'으로 넣음.
    """
    tables = []
    for t in page.find_tables():
        try:
            lines = table_to_lines(t.extract())
        except Exception:
            lines = None
        if lines:
            tables.append((t.bbox, lines))
    boxes = [b for b, _ in tables]

    # OCR 대상: 글자가 거의 없는 쪽 전체, 또는 큰 그림
    area = page.width * page.height
    raw_text = page.extract_text() or ""
    inserts = list(tables)
    if len(raw_text.strip()) < 50:
        txt = _ocr(page, (0, 0, page.width, page.height))
        if txt:
            inserts.append(((0, 0, page.width, page.height), [f"{TABLE_MARK}[그림] {txt}"]))
    else:
        for im in page.images:
            x0, top = max(im["x0"], 0), max(im["top"], 0)
            x1, bottom = min(im["x1"], page.width), min(im["bottom"], page.height)
            if x1 <= x0 or bottom <= top or (x1 - x0) * (bottom - top) < area * BIG_IMAGE_RATIO:
                continue
            txt = _ocr(page, (x0, top, x1, bottom))
            if txt:
                inserts.append(((x0, top, x1, bottom), [f"{TABLE_MARK}[그림] {txt}"]))

    if not inserts:
        return [ln.strip() for ln in normalize(raw_text).split("\n")]

    # 표 영역 밖 글자만 남긴 뒤, 위→아래 구간별로 글자와 표 문장을 번갈아 배치
    outside = page.filter(lambda o: o.get("object_type") != "char" or not _inside(o, boxes))
    inserts.sort(key=lambda x: x[0][1])
    out, y = [], 0
    for bbox, lines in inserts:
        top = max(bbox[1], y)
        if top > y:
            seg = outside.crop((0, y, page.width, top)).extract_text() or ""
            out += [ln.strip() for ln in normalize(seg).split("\n")]
        out += ["", *lines, ""]
        y = max(y, bbox[3])
    if y < page.height:
        seg = outside.crop((0, y, page.width, page.height)).extract_text() or ""
        out += [ln.strip() for ln in normalize(seg).split("\n")]
    return out


def apply_image_notes(path, pages):
    """
    그림 OCR 줄('• [그림] ...') → data/image_notes.json의 정리 글로 바꿈.
    무료 OCR은 인포그래픽 글자를 많이 틀리게 읽어서, 그림이 있는 쪽은 직접 보고 적은 글을 씀.
    - 키 '파일명|쪽'에 글이 있으면 그 글로 교체, 빈 글("")이면 그림 줄 삭제(내용 없는 장식 그림)
    - 키가 없으면 OCR 줄도 버림 (깨진 글자가 검색을 흐리지 않게)
    """
    notes = json.loads(IMAGE_NOTES_PATH.read_text(encoding="utf-8")) if IMAGE_NOTES_PATH.exists() else {}
    out = []
    for no, lines in pages:
        note = notes.get(f"{path.name}|{no}")
        kept, done = [], False
        for ln in lines:
            if ln.startswith(f"{TABLE_MARK}[그림]"):
                if note and not done:
                    kept.append(f"{TABLE_MARK}[그림] {note}")
                    done = True
                continue
            kept.append(ln)
        if note and not done:   # OCR이 글자를 못 읽은 그림 쪽 → 쪽 끝에 정리 글 추가
            kept += ["", f"{TABLE_MARK}[그림] {note}"]
        out.append((no, kept))
    return out


def read_pdf_pages(path):
    """표·그림 반영된 페이지 목록 (캐시 읽기/만들기 → 그림 정리 글 적용)"""
    return apply_image_notes(path, _read_pdf_pages_cached(path))


def read_pdf_title_pages(path):
    """
    과제 제목 찾기 전용 페이지 글자 (pypdf 추출, data/_cache/{파일명}.json).
    pdfplumber는 '[1-1-충남-3]' 번호와 제목을 다른 줄로 뽑는 등 줄 순서가 달라서,
    제목 찾기는 검증이 끝난 pypdf 결과로 함 → 수동 분류(beneficiary_overrides.json)의 과제명과 그대로 맞음.
    반환: {쪽번호: [줄, ...]}
    """
    cache = CACHE_DIR / f"{path.stem}.json"
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return {no: lines for no, lines in json.loads(cache.read_text(encoding="utf-8"))}
    from pypdf import PdfReader   # 캐시가 없을 때만 필요
    pages = []
    for no, page in enumerate(PdfReader(str(path)).pages, start=1):
        try:
            text = normalize(page.extract_text() or "")
        except Exception:
            text = ""
        pages.append((no, [ln.strip() for ln in text.split("\n")]))
    CACHE_DIR.mkdir(exist_ok=True)
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return dict(pages)


def _read_pdf_pages_cached(path):
    """
    PDF → 페이지 목록. 반환: [(쪽번호, [줄, ...]), ...] (쪽번호는 PDF 물리 페이지 순서)
    표·그림 처리 포함 버전(v2). 결과를 data/_cache/{파일명}.v2.json에 저장해 두고,
    PDF가 바뀌지 않았으면 다음 실행부터 캐시를 읽음 (캐시만 있으면 pdfplumber 설치 불필요).
    """
    cache = CACHE_DIR / f"{path.stem}.v2.json"
    if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        return [tuple(x) for x in json.loads(cache.read_text(encoding="utf-8"))]

    import pdfplumber   # 캐시가 없을 때만 필요
    pages = []
    with pdfplumber.open(str(path)) as pdf:
        for no, page in enumerate(pdf.pages, start=1):
            try:
                lines = extract_pdf_page(page)
            except Exception as e:  # 깨진 페이지 1장 때문에 전체가 멈추지 않게 건너뜀
                print(f"      {path.name} {no}쪽 추출 실패: {e}")
                lines = []
            pages.append((no, lines))
            page.flush_cache()
    CACHE_DIR.mkdir(exist_ok=True)
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return pages


def line_key(line):
    """
    머리말·꼬리말 비교용 키.
    줄 맨 앞이나 맨 끝에 붙은 쪽번호만 #으로 바꿈 → '시행계획 | 3', '시행계획 | 4'를 같은 줄로 셈.
    본문 중간 숫자('월 10만원', '2월부터')는 그대로 둠 → 숫자만 다른 본문이 지워지지 않음.
    """
    return re.sub(r"^\d{1,4}(?=\D)|(?<=\D)\d{1,4}$", "#", line)


def find_repeated_lines(pages, edge=3, ratio=0.3):
    """
    머리말·꼬리말 찾기.
    각 페이지의 위·아래 edge줄에서, 전체 페이지의 ratio(30%) 이상에 똑같이 나오는 줄을
    머리말·꼬리말로 판단함 (예: '2026 부산광역시 청년정책 시행계획').
    비교는 line_key()로 함 (줄 끝·앞 쪽번호만 무시).
    """
    if len(pages) < 3:
        return set()
    counter = Counter()
    for _, lines in pages:
        body = [ln for ln in lines if ln]
        edges = set(body[:edge] + body[-edge:])
        counter.update(line_key(ln) for ln in edges)
    limit = max(2, int(len(pages) * ratio))
    return {ln for ln, n in counter.items() if n >= limit}


def clean_page(lines, repeated):
    """
    페이지 1장 정리.
    - 머리말·꼬리말·쪽번호 줄 제거
    - PDF는 문장 중간에서 줄이 끊기므로 줄들을 이어 붙이고, 빈 줄은 문단 경계로 남김
    - 목록 기호(□ ○ - · ※ ① 등)나 '1.' '가.'로 시작하는 줄은 새 줄로 유지 (항목 구분 보존)
    반환: 문단 목록
    """
    bullet = re.compile(r"^([□■○●◦▪▶►※\-·•*]|[①-⑳]|\d{1,2}[.)]|[가-하][.)])\s*")
    paragraphs, buf = [], []
    for ln in lines:
        if not ln:
            if buf:
                paragraphs.append(" ".join(buf))
                buf = []
            continue
        if PAGE_NUM_RE.match(ln) or line_key(ln) in repeated or TOC_RE.search(ln):
            continue
        if bullet.match(ln) and buf:
            paragraphs.append(" ".join(buf))
            buf = []
        buf.append(ln)
    if buf:
        paragraphs.append(" ".join(buf))
    return [re.sub(r"\s{2,}", " ", p).strip() for p in paragraphs if p.strip()]


def split_long(text, size):
    """
    size보다 긴 문단을 문장 단위로 나눔.
    한국어 공문 문장 끝('다.', '함.', '음.', '임.', '.', '?', '!') 뒤에서 자름.
    문장 하나가 size보다 길면 size 글자씩 강제로 자름.
    """
    sentences = re.split(r"(?<=[다함음임됨\.\?!])\.?\s+", text)
    out, cur = [], ""
    for s in sentences:
        while len(s) > size:
            out.append(s[:size])
            s = s[size:]
        if len(cur) + len(s) + 1 > size and cur:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return out


def chunk_paragraphs(paragraphs, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """
    문단을 차례로 모아 size 이하 청크로 만듦.
    - 문단 중간을 최대한 자르지 않음 (문단 경계에서 끊음)
    - 다음 청크 앞에 이전 청크 끝 overlap 글자를 붙여 문맥을 이어줌
    """
    pieces = []
    for p in paragraphs:
        pieces.extend(split_long(p, size - overlap) if len(p) > size - overlap else [p])

    chunks, cur = [], ""
    for piece in pieces:
        if cur and len(cur) + len(piece) + 1 > size:
            chunks.append(cur)
            tail = cur[-overlap:]
            tail = tail[tail.find(" ") + 1:] if " " in tail else tail  # 단어 중간에서 시작하지 않게
            cur = f"{tail.strip()}\n{piece}"
        else:
            cur = f"{cur}\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return chunks


def find_title(lines, current):
    """페이지 안에서 과제 제목 줄을 찾으면 그 제목, 없으면 이전 제목을 그대로 씀 (과제가 여러 쪽에 걸침)."""
    for ln in lines:
        for r in TITLE_RES:
            m = r.match(ln)
            if m:
                current = m.group(1).strip()
    return current


def build_doc_chunks(path):
    """
    자료 1개(.pdf/.txt) → 청크 목록.
    - 청크는 페이지 안에서만 만듦 → 메타데이터 page로 출처('12쪽') 표시
    - 과제 제목을 찾으면 청크 맨 앞에 [제목]을 붙임 → '청년미래적금 얼마야?' 같은 질문이 잘 걸림
    - id: doc-{파일명}-p{쪽}-{순번}
    """
    sido = guess_sido(path)
    doc_type, category = guess_doc_info(path)
    pages = read_pdf_pages(path) if path.suffix.lower() == ".pdf" else read_txt_pages(path)
    repeated = find_repeated_lines(pages)
    title_pages = read_pdf_title_pages(path) if path.suffix.lower() == ".pdf" else {}

    out, title, empty = [], "", 0
    for page_no, lines in pages:
        if not any(lines):
            empty += 1
            continue
        title = find_title(title_pages.get(page_no, lines), title)
        paragraphs = clean_page(lines, repeated)
        for i, text in enumerate(chunk_paragraphs(paragraphs)):
            if len(text) < MIN_CHUNK_LEN:
                continue
            if title and not text.startswith(f"[{title}]"):
                text = f"[{title}]\n{text}"
            out.append({
                "id": f"doc-{path.stem}-p{page_no}-{i}",
                "text": text,
                "metadata": clean_metadata({
                    "source": "pdf",
                    "doc_type": doc_type,
                    "file": path.name,
                    "page": page_no,
                    "sido": sido,
                    "category": category,
                    "title": title,
                }),
            })
    return out, len(pages), len(repeated), empty


# ───────────────────────── 수혜 대상 분류 (개인/기관) ─────────────────────────
# 시행계획 예산에는 청년 개인에게 가는 돈(수당·장학금·월세 등)과
# 대학·기관·지자체에 가는 돈(센터 운영, 시설 구축, 사업단 지원 등)이 섞여 있음.
# '나 얼마 받아?'는 개인이 받는 돈만 다뤄야 하므로 과제(제목) 단위로 키워드 점수를 매겨 분류함.
#   개인     : 개인 쪽 점수가 기관 쪽보다 확실히 높음
#   기관     : 기관 쪽 점수가 확실히 높음
#   확인필요 : 비슷하거나 단서가 적음 (검색에서 후순위, 답변 시 '확인 필요' 표시)

# 지원대상·지원내용이 적힌 줄 → 이 줄의 단서는 3배로 셈
TARGET_RE = re.compile(r"(사업\s?대상|지원\s?대상|정책\s?대상|지원\s?내용|사업\s?내용|지원\s?방법|지원\s?규모)\s*\)?\s*[:：]?\s*(.{0,150})")

PERSONAL_PATTERNS = [
    r"1인", r"인당", r"월\s?\d+\s?만\s?원", r"\d+\s?만\s?원\s?[×x]", r"수당", r"장려금", r"장학금",
    r"바우처", r"활동비", r"적금", r"기여금", r"대출", r"이자", r"보증금", r"월세", r"임차", r"지급",
    r"재학생", r"졸업생", r"구직자", r"미취업", r"무주택", r"가입자", r"신혼", r"대상자\(개인\)",
    r"\d+\s?명", r"청년\s?(?:개인|본인|가구)", r"현금", r"포인트", r"교통비", r"수강료", r"응시료",
    r"축하금", r"정착금", r"학자금", r"연금", r"임대료", r"지원금(?!\s?교부)", r"\d+\s?만\s?원",
]
# 과제 제목만 봐도 성격이 드러나는 단어 → 제목에 있으면 4점 추가
TITLE_PERSONAL_RE = re.compile(r"수당|장학금|축하금|지원금|장려금|월세|임대료|임차|보증금|이자|학자금|바우처|적금|연금|정착금|활동비|교통비|응시료|면접")
TITLE_INSTITUTION_RE = re.compile(r"구축|조성|건립|센터|플랫폼|기업\s?육성|제도\s?개선|협의|박람회|축제|영화제|네트워크|거버넌스|위원회|홍보")
INSTITUTION_PATTERNS = [
    r"대학(?!생|원생|교\s?재학|교\s?졸업|\s?재학|\s?졸업)", r"기관(?!\s?취업)", r"기업(?!인|가)", r"법인", r"단체",
    r"센터\s?(?:운영|건립|구축|조성|설치|지정)", r"구축", r"건립", r"조성", r"인프라", r"운영비", r"시설",
    r"리모델링", r"지자체", r"[시군구]\s?[·‧]\s?[군구]", r"사업단", r"학교", r"공모\s?선정", r"개소",
    r"플랫폼\s?(?:구축|고도화)", r"출연", r"보조금\s?교부", r"컨소시엄",
]
PERSONAL_RES = [re.compile(x) for x in PERSONAL_PATTERNS]
INSTITUTION_RES = [re.compile(x) for x in INSTITUTION_PATTERNS]


def score(text, patterns):
    """text에 나온 패턴 종류 수 (같은 단어가 여러 번 나와도 1번으로 셈 → 긴 과제가 유리해지지 않게)."""
    return sum(1 for r in patterns if r.search(text))


def classify_beneficiary(section_text, title=""):
    """
    과제 본문 → ('개인' | '기관' | '확인필요', 개인점수, 기관점수).
    지원대상·지원내용 줄은 가중치 3, 본문 전체는 가중치 1(최대 4점), 제목 단어는 4점.
    """
    targets = " ".join(m.group(2) for m in TARGET_RE.finditer(section_text))
    # 본문 전체 점수는 최대 4점까지만 반영 → 성과지표·추진실적이 긴 과제에서 본문 단어가 결과를 좌우하지 않게
    p = score(targets, PERSONAL_RES) * 3 + min(score(section_text, PERSONAL_RES), 4)
    i = score(targets, INSTITUTION_RES) * 3 + min(score(section_text, INSTITUTION_RES), 4)
    p += 4 if TITLE_PERSONAL_RE.search(title) else 0
    i += 4 if TITLE_INSTITUTION_RE.search(title) else 0
    if p >= 4 and p >= i * 1.5:
        return "개인", p, i
    if i >= 4 and i >= p * 1.5:
        return "기관", p, i
    return "확인필요", p, i


def load_overrides():
    """
    수동 분류 파일 읽기. 형식: {"overrides": {"파일명|과제명": "개인" | "기관" | "확인필요"}}
    파일이 없으면 빈 dict → 규칙 분류만 사용함.
    """
    if not OVERRIDES_PATH.exists():
        return {}
    raw = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8")).get("overrides", {})
    # 키의 띄어쓰기는 무시함 → PDF 추출 방식이 바뀌어 '청년 월세'↔'청년월세'로 달라져도 같은 과제로 봄
    return {re.sub(r"\s+", "", k): v for k, v in raw.items()}


def tag_beneficiary(chunks):
    """
    같은 파일·같은 과제 제목의 청크를 묶어 한 번에 분류하고, 결과를 각 청크 메타데이터에 붙임.
    제목을 못 찾은 청크(표지·총괄·목차 등)는 '확인필요'.
    반환: 과제별 분류 결과 목록 (보고서 저장용)
    """
    groups = {}
    for c in chunks:
        m = c["metadata"]
        key = (m["file"], m.get("title", ""))
        groups.setdefault(key, []).append(c)

    overrides = load_overrides()
    report = []
    for (file, title), cs in groups.items():
        if not title:
            label, p, i = "확인필요", 0, 0
        else:
            label, p, i = classify_beneficiary("\n".join(c["text"] for c in cs), title)
        rule_label = label
        manual = overrides.get(re.sub(r"\s+", "", f"{file}|{title}"))
        if manual:  # 수동 분류가 있으면 규칙 결과를 덮어씀
            label = manual
        for c in cs:
            c["metadata"]["beneficiary"] = label
        report.append({"file": file, "title": title, "beneficiary": label,
                       "by": "수동" if manual else "규칙", "rule_result": rule_label,
                       "personal": p, "institution": i, "chunks": len(cs),
                       "page": cs[0]["metadata"].get("page")})
    return report


# ───────────────────────── 실행 ─────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", type=int, default=3, help="출력할 샘플 청크 수")
    args = parser.parse_args()

    DATA_DIR.mkdir(exist_ok=True)
    items = build_post_docs()
    print(f"[글] 정책 글 {len(items)}건")

    docs = sorted(list(DATA_DIR.glob("*.pdf")) + list(DATA_DIR.glob("*.txt")))
    if not docs:
        print("[자료] data/ 폴더에 PDF·TXT가 없음 → 시행계획 자료를 넣고 다시 실행할 것")
    for path in docs:
        chunks, n_pages, n_rep, empty = build_doc_chunks(path)
        sido = guess_sido(path) or "(미상)"
        print(f"[자료] {path.name}: {n_pages}쪽 → 청크 {len(chunks)}개 (시도={sido}, 머리말·꼬리말 {n_rep}종 제거)")
        if empty:
            print(f"      글자가 안 나온 쪽 {empty}개 → 그림·스캔 페이지일 가능성 있음")
        items.extend(chunks)

    # 수혜 대상 분류 + 검토용 CSV 저장 (엑셀로 열어 '확인필요'를 직접 고칠 수 있음)
    doc_chunks = [x for x in items if x["metadata"]["source"] == "pdf"]
    report = tag_beneficiary(doc_chunks)
    if report:
        import csv
        with open(REPORT_PATH, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(report[0].keys()))
            w.writeheader()
            w.writerows(report)
        cnt = Counter(r["beneficiary"] for r in report if r["title"])
        total = sum(cnt.values()) or 1
        print("[분류] 과제 " + str(total) + "개: " + ", ".join(f"{k} {v}개({v * 100 // total}%)" for k, v in cnt.most_common()))
        print(f"       검토용 목록: {REPORT_PATH}")

    OUT_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    lengths = [len(x["text"]) for x in items]
    if lengths:
        print(f"저장: {OUT_PATH} (총 {len(items)}개, 길이 최소 {min(lengths)} / 평균 {sum(lengths)//len(lengths)} / 최대 {max(lengths)}자)")

    # 샘플: 글 1개 + PDF 앞쪽에서 몇 개
    pdf_items = [x for x in items if x["metadata"]["source"] == "pdf" and x["metadata"].get("page", 0) > 20]
    samples = items[:1] + pdf_items[: max(0, args.show - 1)]
    for x in samples:
        print("\n" + "─" * 60)
        print(x["id"], x["metadata"])
        print(x["text"][:400] + ("…" if len(x["text"]) > 400 else ""))


if __name__ == "__main__":
    main()
