# 감성 분류 테스트

`pytest -q tests/test_sentiment.py` → 23개 통과 (오프라인, `FakeLLM`이 정해 둔 응답을 돌려줌. API 호출 0).
수집기 통합은 `tests/test_collector.py`에서 확인합니다 (가짜 분류기로 3/3 분류, 429 때 글은 pending 유지).

| 확인한 것 | 테스트 |
| --- | --- |
| 응답 검증: 잘못된 라벨, 지어낸 id, 중복, bool id, 빈 이유 버림 / 긴 이유 자름 / JSON 아님 거부 | `test_parse_response_*` |
| 인젝션: 기사가 `</articles>`로 블록을 닫지 못함, 기사 속 지시로 다른 글(999번)을 못 바꿈 | `test_article_text_cannot_close_data_block`, `test_injected_article_cannot_touch_other_posts` |
| 10건씩 묶음, 호출 사이 4초, 이유·모델·시각 저장, 한 회차 최대 호출 수 | `test_classifies_pending_in_batches_and_saves_reason`, `test_one_run_is_capped_by_max_calls` |
| 사용자 글은 LLM에 보내지 않음 | `test_user_posts_are_never_sent_to_llm` |
| 누락 3번이면 failed, `--retry-failed`로 되돌림 | `test_missing_items_stay_pending_then_fail_after_max_attempts` |
| 429·401이면 회차 중단(실패 횟수 그대로), JSON 불량이면 다음 묶음 계속, 키 없으면 건너뜀 | `test_rate_limit_*`, `test_auth_error_*`, `test_bad_json_*`, `test_missing_api_key_*` |
| 홈 지표가 pending 제외 + "분류 n/m", 상세에 "분류 전" / "AI 판단: 이유" | `test_home_indicator_ignores_pending_posts`, `test_detail_shows_pending_badge_and_reason` |
| 예전 DB에 컬럼 추가 (수집 글 pending, 사용자 글 user), 두 번 실행해도 안전 | `test_add_missing_columns_upgrades_old_db_once` |
| 평가 채점(기준선, 정반대 오답), 내보내기 덮어쓰기 방지, 발췌문은 DB에서, 503 때 기다렸다 재시도 | `test_score_*`, `test_export_then_evaluate_uses_db_excerpt`, `test_evaluate_waits_out_*` |

## 아직 안 한 것 (실제 Gemini 필요)

- 실제 뉴스로 백필 (`python -m sentiment.classify --backfill`)
- 평가셋 30건 라벨링 후 정확도 실측 (`python -m sentiment.evaluate`)
