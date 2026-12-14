# 02. MCP

- **MCP**: AI 앱과 외부 도구를 연결하는 표준 통신 규약
- **Function Calling과의 관계**: 같은 tool 호출 개념을 앱 간에 공유할 수 있게 표준화한 것
- **Host / Client / Server 구조**: AI 앱(Host) 안의 Client가 도구를 가진 Server에 접속
- **Tools**: Server가 노출하는 실행 가능한 기능 (과제 범위, resources·prompts는 이름만 파악)
  - 입력값 검증: 필수 인자 누락, 타입 오류, 존재하지 않는 post_id (과제 필수)
  - 오류 응답: 실패 사유를 담은 일관된 형식으로 반환 (과제 필수)
  - 호출 로그: 시각, tool 이름, 인자, 결과 기록 (과제 필수)
  - 반환값은 LLM이 읽기 쉬운 짧은 형태로
- **tools/list, tools/call**: tool 목록 조회와 tool 실행 요청 (JSON-RPC 메시지)
- **Python SDK 서버 구현**: 데코레이터로 함수를 tool로 등록하는 방식
  - stdio 방식에서 stdout에 print 금지 → 로그는 stderr나 파일로
  - 실제 클라이언트 연결 없이 로컬 스크립트로 테스트 가능

---

## MCP의 정의
- **MCP(Model Context Protocol)** : AI 앱이 외부 기능(도구)을 찾고 실행할 때 쓰는 "공통 대화 규칙"
  - 도구가 무엇을 하는지는 정하지 않음. 어떤 도구가 있는지 "묻는 방법"과 도구를 실행해달라고 "요청을 하고 결과를 받는 방법"만 정한 것
  - 필요성 : MCP가 없으면 AI 앱마다 도구를 붙이는 방식이 재각각이 됨. 서로 다른 앱이 서로 다른 도구 사용 방식을 따르기 위해 연결 코드를 여러 개 만들어야 함.
    ``` mermaid
    flowchart LR
      subgraph before[MCP 없음: 3 × 4 = 12개 연결]
          direction LR
          A1[앱 A] --- T1[검색]
          A1 --- T2[글 조회]
          A1 --- T3[태그 추천]
          A1 --- T4[요약]
          B1[앱 B] --- T1
          B1 --- T2
          B1 --- T3
          B1 --- T4
          C1[앱 C] --- T1
          C1 --- T2
          C1 --- T3
          C1 --- T4
      end
      subgraph after[MCP 있음: 3 + 4 = 7개 구현]
          direction LR
          A2[앱 A] --- M{{MCP 규칙}}
          B2[앱 B] --- M
          C2[앱 C] --- M
          M --- U1[검색]
          M --- U2[글 조회]
          M --- U3[태그 추천]
          M --- U4[요약]
      end
    ```
- 용어 정리
  - **프로토콜**(protocol, 통신 규약) : 두 프로그램이 서로 대화할 때 지키는 약속. MCP는 AI 앱과 도구 사이의 대화에 맞춘 규약
  - **표준**(standard) : 서로 다른 프로그램이 함께 따르기로 한 약속. MCP는 Anthropic이 공개한 공개 표준이고, 여러 AI앱이 이를 따름.
  - **tool**(도구) : AI가 직접 할 수 없는 일을 대신 해 주는 실행 가능한 기능. Function Calling의 tool과 같은 개념.
- MCP의 역할 경계
  - 어떤 도구가 있는지 묻고 답하는 **형식**은 MCP가 정의하지만, *어떤* 도구를 고를지는 AI(에이전트)가 결정
  - 도구 실행 요청과 결과 받는 **형식**은 MCP가 정의하지만, 도구 안에서 *실제로 하는 일*은 도구의 코드가 결정
  - 도구 이름, 설명, 입력의 **형식**을 알리는 방법은 MCP가 정의하지만, 도구의 사용 *결과가 맞는지 확인하는 것*은 threshold, 검색 품질, 출처 확인 등을 통해 제어
  - 실패를 알리는 **형식**은 MCP가 정의하지만, 입력값이 올바른지와 실패의 *검사*는 서버의 코드가 담당

---

## Function Calling과의 관계
- Function Calling과 MCP는 tool 호출 과정에서 서로 다른 구간을 맡는 짝임
  - **Function Calling** : *앱 ↔ LLM 구간*. tool을 고르고 요청하는 방법
  - **MCP**: *앱 ↔ tool 서버 구간*. 앱이 tool 목록을 받아 오고, 실제로 실행시키는 방법
  - 예시
    ``` mermaid
    sequenceDiagram
      participant U as 사용자
      participant A as 앱 (우리 Flask + Agent)
      participant L as LLM API (Gemini)
      participant S as MCP 서버 (게시판 tool)

      rect rgb(220, 235, 255)
      Note over A,S: MCP 구간 ① tool 목록 받기
      A->>S: ① 어떤 tool 있어?
      S-->>A: get_post (이름 · 설명 · 입력 형식)
      end

      U->>A: '12번 글 댓글 요약해 줘'

      rect rgb(255, 240, 200)
      Note over A,L: Function Calling 구간 ② tool 고르기
      A->>L: ② 질문 + tool 정의 (①에서 받은 것)
      L-->>A: tool 호출 요청: get_post, post_id 12
      end

      rect rgb(220, 235, 255)
      Note over A,S: MCP 구간 ③ tool 실행
      A->>S: ③ get_post 실행해 줘 (post_id 12)
      S-->>A: 12번 글 본문 · 댓글
      end

      rect rgb(255, 240, 200)
      Note over A,L: Function Calling 구간 ④ 결과 전달 → 최종 답
      A->>L: ④ tool 결과 메시지
      L-->>A: 요약 답변
      end
      A->>U: 답변
    ```
- **tool 정의의 대응** : MCP의 tool 정의 방식이 Function Calling과 거의 똑같음
  ``` json
  MCP 서버가 알려 주는 모양                    
  {                                      
    "name": "get_post",         
    "description": "게시글 ID로 본문과 댓글을 조회",      
    "inputSchema": {                              ← "parameters"에서 "inputSchema"로 바뀜
      "type": "object",                    
      "properties": {  
        "post_id": {"type": "integer"}    
      },  
      "required": ["post_id"]           
    }  
  } 
  ```
- Function Calling과 MCP가 항상 함께 쓰이는 것은 아님
  - Function Calling만 쓰는 경우 : AI가 호출할 tool을 골라주지만, tool이 앱 안에만 있어서 다른 앱과는 공유할 수 없음
  - MCP만 쓰는 경우 : AI의 선택 없이 코드를 바탕으로 tool을 호출. 

---

## Host / Client / Server 구조
- **연결 구조**
  - Host : 사용자가 쓰는 AI 앱
  - Client : 앱 안에서 서버 하나와 대화를 맡는 연결 담당
  - Server : tool을 가지고 있는 프로그램
  ``` mermaid
  flowchart LR
    B[/① 브라우저<br>'AI로 점검' 클릭/] -->|HTTP| H

    subgraph host[② Host 프로세스: 우리 Flask 앱]
        H[Agent<br>요청 판단 · 답변 조립]
        C1[③ Client A<br>게시판 서버 담당]
        C2[Client B<br>다른 서버 담당]
        H --- C1
        H --- C2
    end

    H <-->|Function Calling| L[Gemini API<br>tool 고르기]

    subgraph srv[④ Server 프로세스: 게시판 MCP 서버]
        S[search_posts<br>get_post ...]
    end

    subgraph srv2[다른 MCP 서버 예시]
        S2[다른 tool들]
    end

    C1 <-->|MCP 1:1 연결| S
    C2 <-->|MCP 1:1 연결| S2
    S --> D[(⑤ MongoDB · Chroma)]

    classDef focus fill:#ffe9a8,stroke:#c98a00,color:#000
    class H,C1,C2,S focus
  ```
- **Host** : 사용자가 직접 쓰는 AI 앱. 
  - 예시 : Claude Desktop, AI 기능이 있는 코드 편집기, 우리 Flask 앱 등
  - 하는 일 : LLM을 부르고(Function Calling), 필요한 Client를 만들어 관리, 여러 서버에서 받은 tool을 모아 LLM에게 보여줌.
  - 하지 않는 일 : MCP 메시지를 주고 받는 세부 작업은 Client에게 맡김
- **Client** : Host 안에 들어 있는 **연결 담당 부품**. 별도의 앱이 아님
  - 하는 일 : 서버 **하나**와 연결을 열고, MCP 형식으로 메시지를 주고 받음.
  - Client와 Server는 1:1 대응임 → 서버마다 연결 상태가 섞이지 않고, 한 서버가 멈춰도 다른 연결에 영향이 없음
- **Server** : tool을 가지고 그것을 MCP 형식으로 노출하는 프로그램.
  - 하는 일 : 어떤 tool이 있는지 알려주고, 실행 요청이 오면 실제 함수를 실행해 결과를 돌려줌
  - 하지 않는 일 : LLM을 부르지 않고, 어떤 tool을 쓸지도 판단하지 않음. 요청이 오면 실행만 함.
  - 서버가 노출하는 것은 tool 말고도 resources(읽기용 데이터)와 prompt(미리 만든 프롬프트)가 있음
- 연결 방식 : 동일 프로세스 vs 별도 프로세스
  ``` mermaid
  flowchart LR
    subgraph optA[방식 A: 별도 프로세스]
        direction LR
        subgraph pA1[Flask 프로세스 = Host]
            A1[Agent] --- C1[MCP Client]
        end
        subgraph pA2[게시판 MCP 서버 프로세스]
            S1[search_posts<br>get_post]
        end
        C1 <-->|stdio 등<br>MCP 메시지| S1
        S1 --> D1[(MongoDB)]
    end

    subgraph optB[방식 B: 같은 프로세스]
        direction LR
        subgraph pB[Flask 프로세스 = Host + Server]
            A2[Agent] --- C2[MCP Client]
            C2 <-->|프로세스 내부 연결<br>MCP 메시지| S2[search_posts<br>get_post]
        end
        S2 --> D2[(MongoDB)]
    end
  ```
  - **방식 A(별도 프로세스)** : MCP 서버를 앱 서버와 별도의 프로세스로 띄우는 방식
    - 외부의 호스트(예: Claude Desktop)도 앱 서버가 사용하는 방식과 동일한 방식으로 MCP 연결을 할 수 있게 됨
  - **방식 B(같은 프로세스)** : MCP 서버가 앱 내부에 포함되는 방식
    - 앱 하나가 Host이자 Server가 됨
    - MCP 연결하는 통로가 달라짐
      ``` mermaid
      flowchart LR
        subgraph pB[Flask 프로세스 = Host + Server]
            A[Agent] --- C1[내부 MCP Client]
            C1 <-->|① 프로세스 내부 통로| S[게시판 MCP 서버<br>search_posts · get_post<br>한 번만 등록]
            E[② HTTP 엔드포인트<br>예: /mcp] <--> S
        end
        X[외부 Host<br>Claude Desktop 등<br>안의 MCP Client] <-->|② Streamable HTTP| E
        S --> D[(MongoDB)]

        classDef focus fill:#ffe9a8,stroke:#c98a00,color:#000
        class C1,E focus
      ```

---

## Tools
#### Tool 정의
- **Tool의 구성** : tool 하나는 성격이 다른 두 부분으로 구성됨
  ``` mermaid
  flowchart LR
    subgraph tool[tool 하나: get_post]
      D[공개 정의<br>name · description · inputSchema]
      F[실행 함수<br>def get_post]
    end
    D -->|"목록 요청(tools/list)에 대한 응답으로 공개"| H[Host가 받아서<br>LLM에게 전달]
    H -->|"LLM이 고른 name 'get_post'<br>+ 인자"| F
  ```
  - **공개 정의** : `name`, `description`, `inputSchema` → 서버 밖으로 나감. Host를 거쳐 lLM이 이것만 보고 tool을 고름
  - **실행 함수** : 실제 일을 하는 함수 코드 → 서버 안에만 있음. LLM은 이 코드를 볼 수 없음
  - 연결 : `name`을 바탕으로 두 부분이 이어짐. 
    - 실행 요청에 공개 정의에 있는 `name`을 포함
    - LLM은 함수 코드를 볼 수 없으니, tool을 고르는 근거는 **설명 문구**와 **인자 형식** 뿐
- inputSchema의 범위
  - `inputSchema`는 인자가 어떤 모양이어야 하는지를 **알려 주는** 역할
  - 입력이 형식대로 들어왔는지, 그리고 실제 사용할 수 있는 값인지는 **서버 코드가 확인** 해야 함
  - 형식과 유효성을 검사하는 것 → **입력 검증** 단계
- **Tools · Resources · Prompts** : MCP 서버가 바깥에 공개하는 세 종류
  - Tools : 실행할 수 있는 기능. LLM이 대화 중에 스스로 고름
  - Resources : 주소(URI)로 가리키는 읽기용 데이터. Host 앱이 정해서 LLM에게 넣어줌
  - Prompts : 미리 만들어 둔 프롬프트 틀. 사용자가 직접 고름
    ``` mermaid
    flowchart LR
      subgraph t[Tools: LLM이 결정]
        direction LR
        T1[LLM: 이 정보가 필요하다고 판단] --> T2[서버가 기능 실행] --> T3([결과가 대화에 들어감])
      end
      subgraph r[Resources: 사용자·앱이 결정]
        direction LR
        R1[/사용자가 첨부 메뉴에서<br>'PintOS 후기' 선택/] --> R2[서버가 그 항목의 내용을 줌] --> R3([LLM이 보기 전에<br>대화에 미리 들어감])
      end
      subgraph p[Prompts: 사용자가 결정]
        direction LR
        P1[/"사용자가 '/글 검토' 명령 선택<br>+ 빈칸에 글 지정"/] --> P2[서버가 완성된 요청문을 줌] --> P3([사용자의 요청으로<br>대화가 시작됨])
      end
    ```
#### 입력 검증
```mermaid
flowchart LR
  A[/LLM이 보낸 인자<br>post_id/] --> B{① 필수 인자가<br>있나?}
  B -->|없음| X1([실패: 필수 인자 누락])
  B -->|있음| C{② 타입·형식이<br>맞나?<br>24글자 16진수 문자열}
  C -->|아님| X2([실패: 타입 오류])
  C -->|맞음| D[③ DB에서 글 찾기]
  D --> DB[(MongoDB)]
  D --> E{글이 있나?}
  E -->|없음| X3([실패: 존재하지 않는 post_id])
  E -->|있음| F([통과 → 실행 함수의 본 작업])

  classDef focus fill:#ffe9a8,stroke:#c98a00,color:#000
  class B,C,E focus
```
- **입력 검증** : tool의 실행 함수가 인자를 실제로 쓰기 전에, 서버 코드가 그 인자를 쓸 수 있는 값인지 확인하는 단계
  - 위치 : MCP 서버 안, 실행 함수의 맨 앞
  - 필요성 : inputSchema가 보장하지 않음. LLM의 인자는 생성된 글이므로 불완전. 
  - 검증 순서 : 가장 싼 검사부터 차례로 인자를 거름
- **검증 종류** : 종류에 따라 실패 사유를 나누고, 사유를 바탕으로 LLM이 서로 다르게 고침
  - 필수 인자 누락 : 필수 인자가 왔는지 (DB 필요x)
  - 타입, 형식 오류 : 인자에 적합한 타입인지 (DB 필요x)
  - 존재하지 않는 데이터 : 형식은 맞지만 실제로 유효한 값인지 (DB에 있는지 확인 필요)
#### 오류 응답
- **오류 응답** : tool이 작업에 실패했을 때, 실패했단느 사실과 이유를 호출자에게 돌려주는 결과
  - 호출자는 MCP Host, Host가 그 결과를 대화에 넣어주면 LLM도 읽을 수 있음
  - 그냥 `None`만 돌려주면 LLM은 잘못된 타입, 없는 글, 일시적인 저장소 문제를 구별하기 어려움
  - `TypeError` 내용만 그대로 내보내면 서버 내부 표현에 의존하게 됨
  - 같은 종류의 실패는 같은 식으로 표현 → 무엇을 고쳐야 하는지 짧게 알려줌
- **일관된 형식**
  - tool에 대한 메시지 형식을 정하면, 실패 여부·사유 종류·설명을 매번 같은 자리에 담을 수 있음
    ``` json
    {
      "result": {
        "content": [
          {
            "type": "text",
            "text": "INVALID_POST_ID: post_id는 24글자 16진수 문자열이어야 합니다."
          }
        ],
        "isError": true
      }
    }
    ```
  - 위 예시에서 content 내부는 각 서버가 선택한 형식, 바깥 부분은 MCP에 정의됨
  - 일관성은 모든 실패를 같은 말로 뭉개는 것이 아니라, 같은 구조 안에서 원인을 구별하는 것
- JSON-RPC vs Tool 결과
  - Tool 결과 : tool이 실행됐지만, 유효하지 않은 호출 → LLM이 입력을 고치거나 사용자에게 상황을 알릴 수 있도록 tool 결과의 `isError: true`로 전달하는 종류
  - JSON-RPC :  MCP 요청과 응답을 감싸는 통신 형식으로, 프로토콜 오류를 나타냄. 호출한 tool 이름 자체가 없거나 MCP 요청 구조가 잘못됨.
#### 호출 로그
- **호출 로그** : tool이 호출될 때마다 언제, 어떤 tool에 어떤 인자가 들어왔고, 어떻게 끝났는지 서버 쪽에 남기는 기록
- 응답과 로그의 경계
  - 오류 응답 : Host를 거쳐 LLM이 읽고 지금 무엇을 할지 결정하는 데 쓰임
  - 호출 로그 : 서버 운영자나 개발자가 나중에 무엇이 일어났는지 확인하는 데 쓰임
  - 로그를 잘 남겨도 *오류 응답이 부족하면 LLM이 실패 원인을 파악하는 데 어려움을 겪음*
  - 오류 응답을 잘 보내도 *로그가 없으면 나중에 호출 경로를 추적하기 어려움*
#### 짧은 반환값
- **반환값** : tool이 성공했을 때 돌려주는 결과
  - 오류 응답과 똑같은 길을 거쳐 LLM에게 감
  - Host가 이 결과를 대화(messages)에 넣으면, 결과는 **컨텍스트 윈도우를 차지함**
  - **짧게 유지** → 독자인 LLM에게 쓸모없는 내용을 모두 뺌
- 호출 로그와 다름. 호출 로그는 나중에 추적하기 위한 기록이기 때문에, 반환값과 필드가 달라도 됨
- 어떤 필드를 남길지는 tool의 목적이 정함

---

## tools/list, tools/call
- MCP를 통해 주고받는 메시지의 구조
  ```mermaid
  sequenceDiagram
    participant C as Host 안의 MCP Client
    participant S as 게시판 MCP 서버

    rect rgb(220, 235, 255)
    Note over C,S: ① tools/list : 어떤 tool이 있는지 묻기
    C->>S: 요청 id 1, method 'tools/list'
    S-->>C: 응답 id 1, result.tools = 공개 정의 목록
    end

    Note over C: (Function Calling 구간: LLM이 get_post 선택)

    rect rgb(255, 240, 200)
    Note over C,S: ③ tools/call : 고른 tool 실행 요청
    C->>S: 요청 id 2, method 'tools/call', name + arguments
    S-->>C: 응답 id 2, result.content + isError
    end
  ```
- **JSON-RPC** : 상대 프로그램에 있는 기능을 이름으로 불러달라고 요청하고 답을 받을 때 쓰는 **JSON 메시지 형식**. RPC(Remote Procedure Call)는 멀리 있는 함수 호출이라는 뜻
  - MCP는 tool을 묻고 실행하는 방법을 정해야 함
  - 하지만 메시지의 기본 틀까지 새로 만들 필요는 없어서, 이미 있는 JSON-RPC 2.0을 가져다 씀
  - MCP가 직접 정하는 것은 그 틀 안에 들어가는 **method 이름**(`tools/list`, `tools/call`)과 **내용물의 모양**
- **요청** 메시지 형식
  - `jsonrpc` : 형식 버전. 항상 "2.0"
  - `id` : 요청 번호. 응답과 짝을 맞추는 데 씀
  - `method` : 무엇을 해달라는지 (부를 기능 이름) → `"tools/list"` 또는 `"tools/call"`
  - `params` : method에 넘길 값
- **응답** 메시지 형식
  - 응답과 같은 `id` : client는 여러 요청을 연달아 보낼 수 있고, 응답이 보낸 순서로 온다는 보장이 없음
  - `result` 또는 `error` 둘 중 하나만 들어 있음
- **tools/list** : 서버에 어떤 tool이 있는지 묻는 요청. 반환값은 **공개 정의 목록**
  ``` json
  // 요청
  {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

  // 응답
  {"jsonrpc": "2.0", "id": 1, "result": {
    "tools": [
      {"name": "get_post",
      "description": "게시글 ID로 본문과 댓글을 조회",
      "inputSchema": {"type": "object",
                      "properties": {"post_id": {"type": "string"}},
                      "required": ["post_id"]}}
    ]}}
  ```
- **tools/call** : LLM이 고른 tool을 실제로 실행해 달라는 요청
  ``` json
  // 요청
  {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
  "params": {"name": "get_post",
              "arguments": {"post_id": "65f1a2b3c4d5e6f708192a3b"}}}

  // 응답
  {"jsonrpc": "2.0", "id": 2, "result": {
    "content": [{"type": "text", "text": "제목: PintOS 후기 / 댓글 2개"}],
    "isError": false}}
  ```
  - `param`에는 `name`과 `arguments`가 들어감. 반환값은 결과 내용 목록과 실패했는지

---

## Python SDK 서버 구현
- **SDK** : 어떤 규약이나 서비스를 쓰는 프로그램을 쉽게 만들도록 제공되는 라이브러리 묶음
  - **데코레이터** : 함수 정의 바로 위에 `@이름`으로 붙여서 그 함수를 다른 코드에 넘겨 처리하는 Python 문법
    - `@mcp.tool()`을 붙이면 함수가 만들어지는 순간 SDK가 그 함수를 tool 목록에 등록
  - **서버 객체** : tool 목록을 들고 있다가 `tools/list`·`tools/call` 요청에 답하는 객체
    - v1에서는 `FastMCP`, v2에서는 `MCPServer`
  - 코드
    ``` python
    from mcp.server.mcpserver import MCPServer

    mcp = MCPServer("board")              # ① 서버 객체. "board"는 서버 이름

    @mcp.tool()                           # ② 아래 함수를 tool로 등록
    def get_post(post_id: str) -> str:
        """게시글 ID로 본문과 댓글을 조회한다. post_id는 24글자 16진수 문자열."""
        return f"글 {post_id}: 제목 PintOS 후기 / 댓글 2개"

    if __name__ == "__main__":
        mcp.run()                         # ③ 서버 시작. 전송 방식을 안 정하면 stdio
    ```
- **함수 → 공개 정의** (SDK의 동작)
  - 함수 이름 → `name`
  - docstring(함수 설명 첫 줄의 `"""설명"""`) → `description`
  - 매개변수 이름과 타입 힌트(`post_id: str`) → `inputSchema.properties`
  - 기본값이 없는 매개변수 → `inputSchema.required`
- **SDK가 하는 일 vs 직접 하는 일**
  - SDK
    - 공개 정의 만들기, tools/list에 답하기
    - tools/call의 name으로 함수 찾아서 부르기
    - 필수 인자가 빠졌는지, 타입이 맞는지 검사
  - 코드로 직접
    - 형식 검사(글자 수, n진수), 존재 검사(DB에 있는지)
    - 실패 사유를 일관된 형식으로 돌려주기
    - 호출 로그 남기기