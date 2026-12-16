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

## ReAct 패턴
- **ReAct** : Agent가 한 바퀴를 도는 방식
  - 생각 : 지금까지 알게 된 것을 바탕으로 다음에 무엇이 필요한지 판단
  - 행동 : tool을 호출
  - 관찰 : tool 결과를 받아 읽음
    ```mermaid
    flowchart LR
        Q[/"사용자 요청"/] --> R["① 생각<br/>다음에 무엇이 필요한가"]:::now
        R --> A["② 행동<br/>tool 호출"]:::now
        A --> O["③ 관찰<br/>tool 결과 읽기"]:::now
        O --> R
        R -- "충분함" --> F(["최종 답변"])
        classDef now fill:#fde68a,stroke:#b45309,color:#000
    ```
- **도입 배경** 
  - 기존의 방식 
    - 생각만 함 (단계별 추론) → 모르는 사실을 지어낼 수 있음
    - 행동만 함 → tool을 연달아 호출 → 그 tool을 부르는 계획이 없어 엉뚱한 호출을 이어가기 쉬움
  - ReAct는 두 방식을 모두 사용 
    - 생각 → 행동의 방향을 잡음
    - 관찰 → 생각에 실제 근거를 넣어줌
    - 논문 "ReAct: Synergizing Reasoning and Acting in Language Models"
      ``` text
      [프롬프트에 형식을 전달 후, 모델이 그 형식을 따라 쓰게 함]
      Thought: 이 사람에 대해 검색해야 한다
      Action: search[대상 이름]
      Observation: (검색 결과가 여기 붙음)
      Thought: ...
      ```
- Function Calling과의 대응 : Function Calling API는 ReAct의 세 단계가 messages 구조에 그대로 들어감
  - 생각 : assistant 메시지의 글 내용 또는 모델 내부 추론
  - 행동 : assistant 메시지의 `tool_calls` (tool 이름 + 인자)
  - 관찰 : `tool` 역할 메시지 (`tool_call_id`로 짝을 맞춘 실행 결과)
  - **행동 → 관찰 → 관찰을 본 뒤 다시 판단하기** 가 이어지는 구조
    ```mermaid
    sequenceDiagram
        participant L as LLM
        participant C as 앱 코드
        participant T as tool
        Note over L: ① 생각: 비슷한 글이 있는지 먼저 찾아야 함
        L->>C: ② 행동: search_posts(query='문맥 교환 비용')
        C->>T: 실행
        T-->>C: [{id 'a1', 제목 '프로세스 vs 스레드', 점수 0.71}]
        C-->>L: ③ 관찰: 비슷한 글 1개
        Note over L: ① 생각: 그 글이 비용까지 다루는지 본문을 봐야 함
        L->>C: ② 행동: get_post(post_id='a1')
        C->>T: 실행
        T-->>C: 오류 {code 'NOT_FOUND', message '글이 삭제됨'}
        C-->>L: ③ 관찰: 상세 조회 실패, 사유 '글이 삭제됨'
        Note over L: ① 생각: 본문은 못 봤으니 제목 기준으로만 판단하고 그 사실을 알림
        L->>C: 최종 답변
    ```
- tool 실패도 관찰
  - 예외를 던저 처리 루프른 멈춤 → LLM은 실패를 모른 채 실행이 끝남
  - 실패 내용을 `tool`에 메시지로 넣는 방법 → LLM이 실패를 관찰하고 다음 행동을 고름
  - 모든 실패를 관찰로 넘길 수는 없음 : LLM 호출 자체가 실패하면 관찰을 받아 줄 상대가 없음 → 코드가 처리

---
## Agent 루프
#### Agent 루프의 기본
- **Agent 루프** : Function Calling의 왕복을 `while` 반복으로 바꾼 코드
- 루프 한 바퀴의 단계
  - LLM 호출 : 지금까지 쌓인 messages를 바탕으로 호출
  - LLM 응답 확인 : tool 호출 요청이 있는지
  - 결과 추가 : tool 실행 결과를 messages에 붙인 후 다시 LLM 호출로 돌아감
  - 루프 종료 : LLM이 tool 요청 없이 글로만 답하면 최종 답변이 되고 루프가 끝남
- **루프 구조**
  ```mermaid
  flowchart TB
      S[/"요청: messages = system + user"/] --> L
      subgraph LOOP["한 바퀴 (코드)"]
          L["① LLM 호출<br/>messages + tool 정의 전체 전송"] --> J{"② tool_calls 있음?"}
          J -- "있음" --> X["③ tool 실행<br/>(실패도 결과로)"]
          X --> M["④ assistant 메시지 + tool 메시지를<br/>messages에 추가"]
          M --> L
      end
      J -- "없음" --> F(["최종 답변"])
  ```
- 코드 예시
  ``` python
  messages = [system_msg, user_msg]
  while True:                                    # 위험: 끝이 없을 수 있음 → 03-3b
      reply = llm(messages, tools)               # ① LLM 호출
      messages.append(reply)                     # assistant 메시지 기록
      if not reply.tool_calls:                   # ② 종료 판정
          return reply.content                   #    최종 답변
      for call in reply.tool_calls:              # ③ 요청마다 실행
          result = run_tool(call.name, call.arguments)   # 실패도 결과(오류 응답)로 받음
          messages.append({"role": "tool",       # ④ 관찰을 기록
                          "tool_call_id": call.id,
                          "content": result})
  ```
- 역할 경계
  - ReAct : 루프 한 바퀴 안의 내용 (생각 → 행동 → 관찰)
  - Agent 루프 : 루프를 돌리는 코드 (호출 → 판정 → 실행 → 기록)
  - 루프가 하지 않는 일 : 어떤 tool을 어떤 인자로 부를지 고르기 (LLM의 몫)
#### 최대 반복과 중복 호출 차단
- 루프가 끝나지 않을 때를 대비해서 코드가 거는 제한 장치
  - **최대 반복 횟수** : 바퀴 수가 한도에 닿으면 tool 실행을 멈추고, 지금까지 얻은 결과로 답하게 함
  - **중복 호출 차단** : 이미 실행한 것과 같은 tool, 같은 인자의 같은 호출이 오면 다시 실행하지 않고 "이미 한 호출"이라고 알려줌
  - 둘은 보통 함께 사용됨 (배타적인 관계가 아님)
- 최대 반복 횟수 동작
  - 더이상 tool을 실행하지 않음
  - 마지막으로 LLM 한 번 더 호출 → tool을 쓸 수 없게 하고, "지금까지의 결과로 답하고 반복 한도에 닿았다는 사실을 밝히라"는 지시를 붙임
  - LLM의 마지막 답을 최종 답변으로 돌려줌
  - 장점 : 루프를 그냥 끊고 "실패"를 돌려주는 것과 달리, 이전에 모은 검색 결과가 버려지지 않음
  - 한도 설정 : 정답 값은 없지만, 처리할 요청 유형에 보통 필요한 단계 수에 여유를 좀 더 정함
- 중복 호출 차단 동작
  - 인자는 키 순서만 다른 경우 같은 호출로 봐야 하기 때문에, 키를 정렬한 문자열로 바꿔 비교함
  - 각 `tool_call_id`의 tool 메시지에 "같은 인자로 이미 호출했습니다. 이전 결과를 사용하세요"라는 문구 추가
  - 이것도 실패를 관찰로 넘기는 전략의 일종. LLM은 이 관찰을 통해 다른 인자나 다른 tool을 고르거나, 바로 답할 수 있음
#### 사용한 tool 목록 표시 · 실행 로그