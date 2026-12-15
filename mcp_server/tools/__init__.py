"""tool 모음. 모듈마다 register(server, deps)로 서버에 tool을 등록합니다.

tool 하나 = 설명(docstring)과 입력 스키마(타입 힌트)가 붙은 평범한 파이썬 함수입니다.
- docstring → tool description (LLM이 "언제 이 tool을 쓸지" 판단하는 근거)
- Annotated[..., Field(description=..., ge=..., max_length=...)] → 입력 JSON Schema
"""
