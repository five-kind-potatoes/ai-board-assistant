"""여러 tool이 같이 쓰는 입력 타입. 이 타입들이 그대로 JSON Schema가 되어 LLM에 전달됩니다."""
from typing import Annotated

from pydantic import Field


def Opt(description: str, **constraints):
    """선택 인자용 문자열 타입: 값이 있으면 제약(max_length, pattern 등)을 검사하고, 없으면 None.

    Annotated[str | None, Field(max_length=..)]처럼 쓰면 pydantic이 None에도 제약을 걸려다 오류가 나서
    "제약 붙은 str" | None 모양으로 감쌉니다.
    """
    return Annotated[Annotated[str, Field(**constraints)] | None, Field(description=description)]


Day = Opt("날짜 YYYY-MM-DD (한국 시간)", pattern=r"^\d{4}-\d{2}-\d{2}$")
Coin = Opt("코인 기호나 이름 하나. 예: BTC, 이더리움", max_length=20)
