# 감성 분류 + 번역 테스트

> **한눈에**
> - 자동 테스트 26개 통과 (가짜 LLM, API 호출 0)
> - 실제 Gemini 정확도 **90%** (30건), 정반대 오답(호재↔악재) 0
> - 기존 72건 백필 실패 0, 30분 자동 수집에서도 동작

`pytest -q tests/test_sentiment.py` → 26개 통과 (오프라인, `FakeLLM`이 정해 둔 응답을 돌려줌. API 호출 0).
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
| 번역: 한국어로 교체 + 원문 보관 + 상세에 "원문:" 표시, LLM엔 항상 원문 전송, 영어 그대로 온 번역은 저장 안 함, `--translate-recent` | `test_translation_*`, `test_llm_always_receives_original_text`, `test_untranslated_answer_*` |
| 예전 DB에 컬럼 추가 (수집 글 pending + 원문 복사, 사용자 글 user), 두 번 실행해도 안전 | `test_add_missing_columns_upgrades_old_db_once` |
| 평가 채점(기준선, 정반대 오답), 내보내기 덮어쓰기 방지, 발췌문은 DB에서, 503 때 기다렸다 재시도 | `test_score_*`, `test_export_then_evaluate_uses_db_excerpt`, `test_evaluate_waits_out_*` |

## 실제 Gemini 측정 (2026-12-15, gemini-3.5-flash-lite)

**백필**: 기존 수집 글 72건 → 72건 분류, 호출 8회, 실패 0 (호재 11, 악재 19, 중립 42).

**30분 자동 수집 첫 회차** (`collector` 컨테이너): 새 글 38건 → 37건 분류 (호출 4회), 1건은 응답에서 빠져 pending으로 남아 다음 회차에 재시도.

**정확도** (`data/sentiment_eval.json` 30건, 정답은 제목 기준 사람 라벨):

| 항목 | 값 |
| --- | --- |
| 정확도 | **90%** (27/30) |
| "전부 중립" 기준선 | 67% |
| 정반대 오답 (호재↔악재) | **0** |
| 응답 누락 | 0 |
| 호재 정밀도 / 재현율 | 33% / 100% (정답 호재가 1건뿐이라 숫자가 크게 흔들림) |
| 악재 정밀도 / 재현율 | 90% / 100% |
| 중립 정밀도 / 재현율 | 100% / 85% |

틀린 3건은 모두 라벨을 붙일 때 "애매"로 표시해 둔 기사입니다: BTC 매도 후 재매수 계획(정답 중립 → 악재), Zcash 양자내성 업그레이드 테스트넷 2건(정답 중립 → 호재).
LLM의 이유도 납득할 만해서, 프롬프트는 바꾸지 않았습니다. 틀리는 방향이 "중립을 호재·악재로"(과감한 쪽)라는 점은 기억해 둡니다.

측정 중 Gemini가 503(과부하)을 여러 번 냈지만 재시도로 끝까지 완료했습니다.
