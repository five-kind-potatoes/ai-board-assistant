# sentiment/ — 뉴스 호재/악재/중립 분류

수집한 뉴스마다 LLM(Gemini Flash-Lite)이 호재(bullish)/악재(bearish)/중립(neutral)을 붙입니다.
홈의 시장 분위기 막대, 이후 MCP tool `get_sentiment_stats`, 주간 리포트, "AI로 점검"이 이 값을 씁니다.

| 파일 | 하는 일 |
| --- | --- |
| `prompt.py` | 라벨 기준, 시스템 프롬프트, 출력 JSON 스키마, 기사 → 메시지 변환 (인젝션 방어) |
| `classify.py` | 대기 글 꺼내기 → 10건씩 LLM 호출 → 검증 → 저장 / 실패 처리. `python -m sentiment.classify` |
| `fake.py` | 키워드 규칙 가짜 분류기 (키 없이 연습, `--fake`) |
| `evaluate.py` | 사람이 라벨 붙인 실제 기사로 정확도 채점 |

## 흐름

```
collector.run_once()
  1. RSS 수집 → 저장 (새 글: sentiment=neutral, sentiment_status=pending)
  2. sentiment.run_classification()          ← 이 폴더
       pending 글 최신순 최대 50건 → 10건씩 → Gemini (JSON 스키마 강제, temperature 0)
       → parse_response()로 검증 → 통과: status=llm + 이유 저장 / 누락·불량: 실패 횟수 +1
  3. Chroma 색인
```

## 상태 값 (`posts.sentiment_status`)

| 값 | 뜻 | 홈 지표에 포함 |
| --- | --- | --- |
| `pending` | 수집됐지만 아직 분류 전. `sentiment`는 임시 neutral | ✗ |
| `llm` | LLM이 분류. `sentiment_reason`, `sentiment_model`, `sentiment_at` 채워짐 | ✓ |
| `user` | 사용자가 글쓰기에서 직접 고름. LLM이 다시 분류하지 않음 | ✓ |
| `failed` | 3번 실패해서 멈춤. `--retry-failed`로 다시 대기로 | ✗ |

예전 DB 파일은 앱이 시작할 때 `db/upgrade.py`가 빠진 컬럼만 추가합니다. 이때 기존 수집 글은 `pending`, 사용자 글은 `user`가 됩니다.

## 실패 처리

| 상황 | 처리 |
| --- | --- |
| 429 한도 초과, 5xx, 시간 초과 | 재시도(1→2→4초) 후에도 실패하면 이번 회차 중단. 글은 pending, 실패 횟수는 그대로 (글 탓이 아님) |
| 400/401/403/404 (키·모델 설정 오류) | 회차 중단. 실패 횟수 그대로 |
| 키 없음 | 분류만 건너뜀. 수집·색인은 계속 |
| JSON 아님, 빈 응답 | 그 묶음 10건 실패 횟수 +1, 다음 묶음은 계속 |
| 일부 기사 누락, 잘못된 라벨, 지어낸 id | 맞는 것만 저장. 나머지는 실패 횟수 +1 |

## 프롬프트 인젝션 방어

기사 제목·발췌문은 바깥에서 온 믿을 수 없는 텍스트입니다.
1. 규칙은 시스템 지시에만, 기사는 `<articles>` 블록 안 JSON 데이터로만 넣습니다.
2. `<` `>`를 `<` `>`로 바꿔서 기사가 블록을 닫거나 새 태그를 여는 척을 못 합니다.
3. 결과는 코드가 검증합니다. 저장되는 건 "보낸 id + 세 라벨 중 하나 + 60자 이유"뿐이라, LLM이 속아도 다른 글을 덮어쓰거나 이상한 값을 넣을 수 없습니다.

## 무료 한도 예산

- 한 회차 최대 5회 호출, 호출 사이 4초 (분당 15회 한도 아래).
- 30분 주기에서 새 글은 보통 10~20건 → 회차당 1~2회, 하루 약 50~100회. RAG 챗봇과 같은 모델 한도(하루 약 500회, Google 비공개·외부 측정치)를 나눠 씁니다. 정확한 한도는 AI Studio에서 확인합니다.
- 기존 글 백필: `python -m sentiment.classify --backfill` (72건이면 8회 호출).

## 명령

```bash
docker compose exec web python -m sentiment.classify               # 한 회차 분량 (최대 50건)
docker compose exec web python -m sentiment.classify --backfill    # 대기 글이 없어질 때까지
docker compose exec web python -m sentiment.classify --retry-failed
docker compose exec web python -m sentiment.classify --fake        # 가짜 분류기 (키 불필요)
docker compose exec web python -m sentiment.evaluate --export 30   # 평가셋 뼈대 만들기
docker compose exec web python -m sentiment.evaluate               # 채점
```

## 알려진 한계

- 입력이 제목과 짧은 발췌문뿐이라 애매한 기사가 많습니다. 그래서 애매하면 중립으로 판단하게 했습니다.
- LLM이 매기는 확신도 점수는 잘 맞지 않아서 저장하지 않습니다. 이유 한 줄만 남깁니다.
- Chroma 메타데이터의 `sentiment`는 색인할 때의 값입니다. 내용이 같으면 다시 색인하지 않으므로 옛값일 수 있습니다. 감성 통계는 DB에서 계산합니다.
- 한 묶음 전체가 실패하면 그 묶음의 정상 기사도 실패 횟수가 오릅니다. 3번까지는 다시 시도하므로 보통 문제가 없습니다.
- 나중에 번역·요약 단계가 생기면 한 번 호출로 번역·요약·감성을 함께 받도록 합칠 수 있습니다 (`prompt.LABEL_RULES` 재사용).
