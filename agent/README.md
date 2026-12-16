# agent/ : 요청 판단과 tool 선택 (Day 5)

사용자 요청을 보고 Gemini가 tool을 고르고, 우리 코드가 실행·감시·기록합니다. **과제 9. Agent 구현**과 **10. 통합 시나리오**에 해당합니다.
설계 이유와 흐름 그림은 [docs/agent/README.md](../docs/agent/README.md)를 보세요.

```text
질문 → [Gemini] tool 고르기 → [runner] 검사 → tool 실행 → 결과를 Gemini에 → … → 최종 답변 → [verify] 검증 → 응답 + 로그
```

| 파일 | 하는 일 |
| --- | --- |
| `tools.py` | tool 목록(MCP 6개 + 로컬 `ask_board`, `reply_out_of_scope`), 화면별 허용 목록, 결과 줄이기, 실행 창구 `Toolbox` |
| `llm.py` | Gemini 수동 function calling 한 걸음 (`GeminiAgentLLM`), 테스트용 `FakeAgentLLM` |
| `prompts.py` | 시스템 지시문(규칙, 요청 유형, 최종 JSON 형식), 사용자 메시지(기록·초안을 데이터 태그로 감쌈) |
| `runner.py` | 루프와 안전장치: 최대 6라운드, 같은 호출 차단, 오류 처리, 사용 tool 목록 |
| `verify.py` | 최종 답변 검사: JSON 꺼내기, 근거 없는 숫자, 빠진 필수 tool |
| `run_log.py` | 실행 로그 `logs/agent_runs.jsonl` |
| `history.py` | 세션별 최근 5턴 대화 기록 (메모리, 30분) |
| `service.py` | 웹용 포장: 입력 검사, 분당 제한, MCP 연결, `ask_board` 구현 |
| `try_agent.py` | 실제 Gemini로 테스트 질문 8개 실행 → `docs/tests/agent/real_run.json` |

## 실행

```powershell
# Docker 안에서 (web과 mcp 서비스가 떠 있어야 함)
docker compose up -d
# 챗봇: 사이트 오른쪽 아래 "AI 도우미" / AI로 점검: 글쓰기 화면 버튼
# API 직접 호출 (PowerShell, 한글 깨짐 방지를 위해 Invoke-WebRequest + UTF8)
$r = Invoke-WebRequest -Uri http://localhost:5000/api/agent/run -Method Post -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes('{"question": "BTC 지금 얼마야?"}'))
[Text.Encoding]::UTF8.GetString($r.RawContentStream.ToArray())
# 실행 로그
Get-Content logs\agent_runs.jsonl -Encoding UTF8 -Tail 3
```

## 실제 Gemini로 확인

```powershell
docker compose exec web python -m agent.try_agent          # 8문항, 질문 사이 20초 (약 4분)
docker compose exec web python -m agent.try_agent --only 6 # "AI로 점검"만
```

## 테스트

`docker compose exec web pytest -q tests/test_agent.py` (Gemini·업비트 호출 0번)
