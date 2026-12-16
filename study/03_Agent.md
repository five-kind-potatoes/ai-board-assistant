# 03. Agent

- **Agent vs Workflow**: 실행 흐름을 코드가 정하면 Workflow, LLM이 정하면 Agent
- **ReAct 패턴**: 생각(Reason) → 행동(Act) → 관찰(Observe) 반복 구조
  - tool 실패도 관찰 결과로 전달 → 최종 답변에 실패 사유 반영
- **Agent 루프**: LLM이 tool 호출 요청 → 실행 → 결과 전달을 최종 답변까지 반복
  - 최대 반복 횟수 설정, 도달 시 지금까지의 결과로 답변
  - 같은 tool + 같은 인자 반복 호출 차단
  - 호출한 tool 목록 수집 → 최종 답변에 표시
  - 단계별 실행 로그 저장
- **요청 유형 분류**: 첫 단계에서 요청 종류 판단 (질문 답변, 중복 확인, 글쓰기 보조, 댓글 요약 등)

---

## Agent vs Workflow
- 기준 : 다음 작업을 결정하는 주체가 누구인가?
  - **Workflow** : 개발자가 작성한 코드를 기준으로 다음 작업을 진행
    - LLM이 들어가더라도, 글을 쓰는 일만 함
    - 어떤 작업을 몇 번 할지, 언제 멈출지는 코드에 고정되어 있음
    - **판단하는 쪽이 코드**에 있으면 Workflow임
  - **Agent** : LLM이 앞 단계의 결과를 보고 그때그때 다음 행동을 고름
    - 코드는 LLM에게 질문 → 요청한 tool 실행 → 결과 반환 틀만 제공
    - **LLM이 몇 번 실행할지, 어떤 tool을 어떤 인자로 부를지 결정**
    - 단, 모든 걸을 LLM에게 맡기지는 않음 (반복 틀 자체와 tool의 실제 실행, 최대 반복 횟수 및 로그 등은 코드가)
  ```mermaid
  flowchart TB
      subgraph W["Workflow: RagAnswerer.ask"]
          W0[/"질문"/] --> W1["① 검색 index.search"]
          W1 --> W2["② 기준 점수 미달 조각 버림"]
          W2 --> W3{"③ 남은 근거 있음?<br/>(코드가 판단)"}:::code
          W3 -- 없음 --> W4(["근거 부족 답변"])
          W3 -- 있음 --> W5["④ LLM이 답변 생성"]
          W5 --> W6(["답변 + 출처"])
      end
      subgraph A["Agent"]
          A0[/"요청"/] --> A1{"① 다음에 할 일?<br/>(LLM이 판단)"}:::llm
          A1 -- "tool 호출 요청" --> A2["② 코드가 tool 실행"]
          A2 --> A3["③ 결과를 messages에 추가"]
          A3 --> A1
          A1 -- "충분함, 끝" --> A4(["최종 답변"])
      end
      classDef code fill:#bfdbfe,stroke:#1d4ed8,color:#000
      classDef llm fill:#fde68a,stroke:#b45309,color:#000
  ```

---

