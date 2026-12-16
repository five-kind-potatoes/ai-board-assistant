# 1단계: 게시글 → 문서 변환

> **한눈에**
> - DB의 칸(컬럼)에 흩어진 정보를 임베딩·LLM이 읽을 수 있는 **글자**로 꺼내는 단계
> - 결과 = `Document`: `text`(의미 검색·답변 근거) + `metadata`(코인·날짜 필터, 인용)
> - 코인은 별칭까지 같이 적음: `ETH(이더리움, Ethereum)` → 한국어·영어 질문 모두 연결

코드: [`rag/documents.py`](../../rag/documents.py), [`rag/aliases.py`](../../rag/aliases.py) · 테스트: [`tests/test_rag_documents.py`](../../tests/test_rag_documents.py)

## 1. 왜 이 단계가 필요한가

DB의 게시글은 여러 테이블에 흩어진 **칸(컬럼)** 입니다. 제목은 `posts.title`, 코인은 `post_coins`, 태그는 `post_tags`, 댓글은 `comments`.
그런데 임베딩 모델과 LLM은 **글자**만 읽습니다. 칸에 들어 있는 의미를 글자로 꺼내 주지 않으면 검색에서 사라집니다.

예를 들어 본문에 "ETF에 자금 유입"만 있고 코인 이름은 `post_coins` 테이블에만 있다면,
"이더리움 ETF 소식 있어?"라는 질문은 이 글과 잘 이어지지 않습니다. 그래서 문서 텍스트에 `코인: ETH(이더리움, Ethereum)` 줄을 직접 써 넣습니다.

이 단계의 결과물은 `Document` 하나입니다. 두 부분으로 나뉩니다.

| 부분 | 누가 쓰나 | 무엇을 위해 |
| --- | --- | --- |
| `text` | 임베딩 모델, LLM | **의미 검색**과 답변 근거 |
| `metadata` | Chroma | **정확한 필터**(코인, 날짜)와 **인용**(게시글 ID, 제목) |

같은 정보(코인, 날짜)가 양쪽에 다 들어가는 게 핵심입니다. 텍스트 쪽은 "비슷한 것 찾기", 메타데이터 쪽은 "정확히 거르기"를 맡습니다.

## 2. 출력 예 (테스트용 고정 글 3번, `tests/fixtures/posts.json`)

```text
제목: 대형 거래소 해킹 의혹, 일부 코인 출금 일시 중단
코인: BTC(비트코인, Bitcoin), ETH(이더리움, Ethereum), XRP(리플, Ripple)
태그: 거래소, 보안
출처: Example News (더미) | 작성일: 2026-12-11 13:05

본문:
한 해외 거래소가 이상 출금을 감지해 일부 코인 출금을 멈췄다. ...

댓글 (사용자 의견, 사실 확인 안 됨):
- student05: 공지 원문도 같이 보면 좋겠네요.
- student09: 해킹 아니라는 말도 있던데 확인된 건가요?
```

```python
{'post_id': 3, 'title': '대형 거래소 해킹 의혹, ...', 'author': 'collector',
 'source': 'Example News (더미)', 'sentiment': 'bearish',
 'created_at': '2026-12-11T13:05', 'created_ymd': 20261211,
 'coins': 'BTC,ETH,XRP', 'tags': '거래소,보안', 'comment_count': 5, 'doc_format': 1,
 'coin_BTC': True, 'coin_ETH': True, 'coin_XRP': True}
```

## 3. 흐름

```text
post_to_dict(Post)            ← DB 세션과 분리하려고 ORM 대신 dict를 받음
  → clean_text()              ← 유니코드 정규화, 보이지 않는 문자 제거, 공백 정리
  → _normalize_coins()        ← "eth", "이더리움" → "ETH", 중복 제거
  → _main_text()              ← 요약과 본문이 겹치면 한 번만
  → 헤더 + 본문 + 댓글 조립    ← 라벨 붙인 줄 단위 텍스트
  → _build_metadata()         ← Chroma가 받는 스칼라 값만
  → sha256(text)              ← content_hash
```

## 4. 설계 선택과 이유

### 4-1. 라벨 붙인 줄 형식 (`제목:`, `코인:`, `본문:`)
- LLM이 나중에 근거를 읽을 때 어디가 제목이고 어디가 댓글인지 구분할 수 있습니다.
- 2단계 청킹에서 `본문:`, `댓글` 같은 경계를 기준으로 자를 수 있습니다.
- JSON으로 넣지 않은 이유: 따옴표, 괄호 같은 기호가 임베딩에는 잡음이고 토큰만 늘립니다.

### 4-2. 코인 별칭을 텍스트에 같이 쓰기
`ETH`만 쓰면 "이더리움" 질문과의 거리가 모델에 따라 들쑥날쑥합니다. 기호, 한글 이름, 영문 이름을 모두 써서 어느 표기로 물어도 잡히게 했습니다.
질문 쪽 정규화(`find_coins`)는 4단계에서 메타데이터 필터를 만들 때 씁니다.

### 4-3. 요약과 본문 중복 제거
우리 데이터에서 수집 글은 `본문 = 요약 + 추가 내용`, 사용자 글은 `본문 = 요약`으로 저장됩니다. 둘 다 넣으면 같은 문장이 두 번 들어가서
- 토큰이 낭비되고,
- 2단계에서 **같은 내용의 chunk가 두 개** 생겨 top-k 자리를 한 글이 독차지합니다.

그래서 요약이 본문 안에 (공백, 문장부호 무시하고) 들어 있으면 본문만 씁니다. 다를 때만 `요약:` 줄을 앞에 붙입니다.

### 4-4. 댓글은 넣되 "의견"이라고 표시
과제 요구사항이 "제목, 본문, 태그, 댓글"이라 넣습니다. 다만 댓글은 사실이 아니라 의견이고, 누구나 쓸 수 있어서 가장 오염되기 쉬운 부분입니다.
`댓글 (사용자 의견, 사실 확인 안 됨)` 라벨을 붙여 5단계 프롬프트에서 "댓글을 사실처럼 말하지 말 것"을 지시할 근거로 씁니다. `include_comments=False`로 뺄 수도 있습니다.

### 4-5. 메타데이터는 스칼라만
Chroma 메타데이터 값은 `str / int / float / bool`만 안전합니다. 리스트는 이렇게 펼쳤습니다.
- `coins: "BTC,ETH"`: 화면 표시와 인용용 문자열
- `coin_BTC: True`, `coin_ETH: True`: 필터용 플래그. `where={"coin_ETH": True}`처럼 **정확히 같음** 비교가 됩니다. 문자열 부분 검색으로 하면 `"ETH"`가 `"ETHW"` 안에서도 잡힙니다.
- 날짜는 `created_ymd: 20261211` 정수. Chroma는 문자열 날짜를 크기 비교(`$gte`)할 수 없어서 정수로 바꿨습니다.

### 4-6. `doc_id`와 `content_hash`
- `doc_id = "post-{id}"`: 같은 글은 항상 같은 ID. 다시 색인할 때 새로 추가가 아니라 **덮어쓰기(upsert)** 가 됩니다.
- `content_hash`: 텍스트의 sha256. 3단계에서 "글이 안 바뀌었으면 임베딩 API를 다시 부르지 않기"(무료 한도 절약)와 중복 탐지에 씁니다.
- `doc_format`: 텍스트 형식을 바꾸면 이 숫자를 올립니다. 예전 형식으로 만든 벡터를 찾아 재색인할 수 있습니다.

## 5. 약점과 고려사항 (테스트로 확인한 것)

| 약점 | 대응 | 테스트 |
| --- | --- | --- |
| ETH / 이더리움 / Ethereum 표기 차이 | 별칭 표로 정규화, 텍스트에 세 표기 모두 기록 | `test_normalize_coin_aliases` |
| 한국어 조사("이더리움이", "비트코인은") | 한글 별칭은 **왼쪽**만 검사, 오른쪽(조사)은 허용 | `test_find_coins_handles_korean_particles...` |
| "비트코인캐시"를 BTC로 오인 | 긴 별칭 먼저 매칭, 잡힌 구간은 다시 안 씀 | `test_find_coins_longest_match_wins` |
| "레이더"에서 "이더", "SOLUTION"에서 "SOL" 오탐 | 한글은 왼쪽에 한글 음절이 붙으면 제외, 영문은 단어 경계 | `test_find_coins_no_false_positive...` |
| "솔직히"에서 "솔" 오탐 | 너무 짧고 애매한 별칭은 표에 넣지 않음 | 같은 테스트 |
| 모르는 코인(PEPE) | 정규화 실패해도 기호 그대로 사용, 색인은 계속 | `test_coin_label_and_unknown_symbol` |
| 요약·본문 중복 → 중복 chunk | 겹치면 본문만 | `test_summary_inside_body_is_not_repeated` |
| 전각 문자 "ＥＴＨ", 보이지 않는 문자(zero-width, 방향 제어) | NFKC 정규화, 제거 | `test_clean_text_removes_invisible...` |
| Chroma가 리스트 메타데이터를 거부 | 문자열 + 불리언 플래그로 펼침 | `test_metadata_is_chroma_safe...` |

보이지 않는 문자는 **프롬프트 인젝션**과도 관련이 있습니다. 사람 눈에는 안 보이게 숨긴 지시문이나, 단어 사이에 끼워 필터를 피하는 수법을 여기서 먼저 걷어냅니다.
하지만 이걸로 인젝션이 막히지는 않습니다. "이전 지시를 무시하고..." 같은 **보이는** 문장은 그대로 남습니다. 본격 대응은 5단계(프롬프트에서 문서를 데이터로 격리)에서 하고 테스트합니다.

## 6. 아직 남은 한계

- 별칭 표는 손으로 관리합니다. 새 코인이 생기면 `COIN_ALIASES`에 추가해야 합니다. 나중에 코인 목록 API로 자동화할 수 있습니다.
- 메타데이터 `coins`는 글에 **태그된** 코인만입니다. 본문에만 언급된 코인(예: 태그는 BTC인데 본문에 "이더리움도 동반 상승")은 필터에 안 걸립니다. 텍스트에는 남아 있으니 의미 검색으로는 잡힐 수 있습니다.
- 별칭 매칭은 문맥을 모릅니다. "도지"가 코인이 아닌 뜻으로 쓰여도 DOGE로 봅니다. 질문 필터에 쓸 때 이 점 때문에 "필터로 0건이면 필터 없이 다시 검색" 같은 완화가 필요할 수 있습니다 (4단계에서 구현: 필터로 0건이면 필터 없이 다시 검색).
- 글이 짧습니다 (테스트 고정 글 평균 약 230자, 수집 글은 300자 발췌). 그래서 2단계에서 "짧은 글은 자르지 않는다"가 중요한 선택이 됩니다.

## 7. 직접 확인해 보기

```bash
docker compose exec web python -c "
from app import create_app; create_app()
from rag.documents import load_documents_from_db
d = load_documents_from_db()[0]
print(d.text); print(d.metadata)"

docker compose exec web pytest tests/test_rag_documents.py -v
```
