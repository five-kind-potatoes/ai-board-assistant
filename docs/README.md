# docs

> **한눈에**: 처음이면 setup-guide로 실행 → overview·architecture로 전체 그림 → 기술별 폴더(rag, mcp, agent)로 설계 이유 → tests로 측정 결과.

## 문서 목록

| 문서 | 내용 | 언제 읽나 |
| --- | --- | --- |
| [setup-guide.md](setup-guide.md) | Windows + Docker Desktop 개발 환경 세팅, 문제 해결, git 습관 | 처음 실행할 때 |
| [overview.md](overview.md) | 서비스 의도: 무엇을, 왜 만드나, 범위와 원칙 | 프로젝트를 처음 볼 때 |
| [architecture.md](architecture.md) | 서비스 구성, 데이터 흐름, RAG·MCP·Agent 역할, 과제 요구사항 대응표 | 구조를 알고 싶을 때 |
| [assignment.md](assignment.md) | 과제 원문 (수정 금지) | 요구사항 기준 확인 |
| [rag/](rag/README.md) | RAG 5단계 설계: 개념, 선택, 약점 | RAG 코드를 볼 때 |
| [mcp/](mcp/README.md) | MCP tool 설계: 결정 사항, 검증, 오류 형식, 로그 | MCP 코드를 볼 때 |
| [agent/](agent/README.md) | Agent 루프 설계: 결정 사항, 요청 유형, 응답 형식 | Agent 코드를 볼 때 |
| [tests/](tests/README.md) | 기술별 자동 테스트 수와 실제 API 측정 결과 | 결과·수치 확인 |
| [roadmap.md](roadmap.md) | Day 1~5 진행 결과와 과제 이후 계획 | 진행 상황 |
| [backlog.md](backlog.md) | 미뤄 둔 개선 목록 | 다음에 할 일 |

## 코드 폴더 README

- 파일별 역할과 실행 명령은 각 코드 폴더의 README.md: `app/`, `collector/`, `sentiment/`, `db/`, `rag/`, `mcp_server/`, `agent/`, `tests/`, `data/`, `logs/`
