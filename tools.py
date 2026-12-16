# =====================================================================
# tools.py : LLM(agent)과 MCP가 부르는 "tool"들의 공통 틀
#
# Task 9  (지금) : 입력 검증 함수 4개 + run_tool 공통 래퍼   <- [직접] 사용자가 작성
# Task 10 (다음) : TOOLS에 게시판 tool 6개 등록
#
# 왜 이런 틀이 필요한가
#   tool의 입력(args)은 LLM이 만든 JSON이다. 사람이 아니라 모델이 쓴 값이라
#   타입이 틀리거나, 빈 문자열이거나, 엉뚱한 id가 올 수 있다 -> 여기가 "신뢰 경계".
#   그래서 tool 본문에 들어가기 전에 검증 함수로 걸러내고,
#   어떤 실패든 예외로 터뜨리지 않고 {"ok": False, "error": {...}} 결과로 돌려준다.
#   (LLM이 그 결과를 읽고 "id를 다시 찾아볼까?"처럼 다음 행동을 고를 수 있게)
#
# 실행: .venv\Scripts\python -m pytest tests/test_tools_core.py -v
# =====================================================================

import inspect
import json
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from bson import ObjectId

from db import get_db, now_iso
from llm import LLMError


# ---------------------------------------------------------------------
# 예외
#   tool 본문이나 검증 함수가 실패를 알릴 때 raise 한다.
#   run_tool이 이걸 잡아서 실패 결과(dict)로 바꾼다.
# ---------------------------------------------------------------------
class ToolInputError(Exception):
    """입력이 잘못됨 -> INVALID_INPUT. 메시지는 LLM이 읽고 고칠 수 있게 사람 말로."""


class NotFoundError(Exception):
    """형식은 맞는데 그런 글이 없음 -> NOT_FOUND"""


# ---------------------------------------------------------------------
# tool 하나 = 실행할 함수 + OpenAI function 정의(schema)
#   fn     : args(dict)를 받아 결과(data)를 돌려주는 함수. 일반 함수도, async 함수도 될 수 있다.
#   schema : {"type": "function", "function": {"name", "description", "parameters"}}
#            LLM에게 "이런 tool이 있고 인자는 이렇게 줘"라고 알려 주는 설명서 (Task 10에서 채움)
# ---------------------------------------------------------------------
@dataclass
class Tool:
    fn: Callable[[dict], Any]
    schema: dict


# 이름 -> Tool. Task 10에서 게시판 tool 6개를 여기에 등록한다.
# 테스트는 여기에 "echo", "boom" 같은 가짜 tool을 잠깐 넣어서 run_tool을 시험한다.
TOOLS: dict[str, Tool] = {}


# =====================================================================
# 여기부터 [직접] 작성: 검증 함수 4개 + run_tool
# 공통 규칙: 실패하면 raise ToolInputError("사람이 읽을 메시지")
#   메시지에 인자 이름을 넣어 주면 LLM이 뭘 고쳐야 할지 안다. 예: "title은 200자 이하여야 합니다"
# =====================================================================


# ---------------------------------------------------------------------
# req_str: args[name]이 문자열인지 검사하고, 앞뒤 공백을 뗀 값을 돌려준다.
#
# req_str({"t": "  hi "}, "t", 10)              -> "hi"
# req_str({"t": "   "}, "t", 10)                -> ToolInputError (빈 값)
# req_str({"t": "x" * 11}, "t", 10)             -> ToolInputError (max_len 초과)
# req_str({"t": 3}, "t", 10)                    -> ToolInputError (문자열 아님)
# req_str({}, "t", 10)                          -> ToolInputError (없음, required=True)
# req_str({}, "t", 10, required=False)          -> None
# req_str({"t": "  "}, "t", 10, required=False) -> None (빈 값은 "안 준 것"으로 봄)
#
# 힌트
#   - 키가 없거나 값이 None이면 "안 준 것"
#   - isinstance(값, str)
#   - 길이는 strip한 뒤에 잰다
# ---------------------------------------------------------------------
def req_str(args: dict, name: str, max_len: int, required: bool = True) -> str | None:
    val = args.get(name)

    if val is None:
        if required:
            raise ToolInputError(f"{name}은(는) 필수입니다")
        return None

    if not isinstance(val, str): raise ToolInputError(f"{name}은(는) 문자열이어야 합니다 (지금 {type(val).__name__})")

    val = val.strip()

    if val == "":
        if required:
            raise ToolInputError(f"{name}은(는) 비어 있으면 안 됩니다")
        return None

    if len(val) > max_len: raise ToolInputError(f"{name}은(는) {max_len}자 이하여야 합니다 (지금 {len(val)}자)")

    return val
    
    # raise NotImplementedError


# ---------------------------------------------------------------------
# req_object_id: args[name]이 MongoDB ObjectId 형식 문자열인지 검사하고, 그 문자열을 돌려준다.
#
# req_object_id({"id": "6758a1b2c3d4e5f6a7b8c9d0"}, "id") -> "6758a1b2c3d4e5f6a7b8c9d0"
# req_object_id({"id": "abc"}, "id")                      -> ToolInputError
# req_object_id({}, "id")                                 -> ToolInputError (필수)
#
# 힌트
#   - 위에서 만든 req_str를 재사용하면 "없음/빈 값/문자열 아님"은 공짜로 걸러진다
#   - ObjectId.is_valid(문자열)  (db.to_object_id가 쓰는 것과 같음)
#   - ObjectId로 바꾸지 말고 문자열 그대로 돌려준다 (tool 본문이 to_object_id로 바꿔 씀)
# ---------------------------------------------------------------------
def req_object_id(args: dict, name: str) -> str:
    # args[name]이 ObjectId 형식 문자열인지 검사 -> 아니면 error, 맞다면 그대로 return
    val = req_str(args, name, 24)

    if val is None: return None

    if not ObjectId.is_valid(val): raise ToolInputError(f"{name}은(는) 글 id 형식(24자리 16진수)이어야 합니다")

    return val

    # raise NotImplementedError


# ---------------------------------------------------------------------
# opt_iso_date: 있으면 ISO 날짜 문자열인지 검사해서 돌려주고, 없으면 None. (search_posts의 date_from/date_to용)
#
# opt_iso_date({}, "d")                          -> None
# opt_iso_date({"d": "2026-12-01"}, "d")         -> "2026-12-01"
# opt_iso_date({"d": "2026-12-01T09:30:00"}, "d") -> "2026-12-01T09:30:00"
# opt_iso_date({"d": "어제"}, "d")                -> ToolInputError
# opt_iso_date({"d": 20261201}, "d")             -> ToolInputError (문자열 아님)
#
# 힌트
#   - req_str(..., required=False) 로 먼저 거르기
#   - datetime.fromisoformat(문자열) 이 ValueError를 내면 형식이 틀린 것
# ---------------------------------------------------------------------
def opt_iso_date(args: dict, name: str) -> str | None:
    val = req_str(args, name, 32, required = False)

    if val is None: return None

    try:
        datetime.fromisoformat(val)
    except ValueError:
        raise ToolInputError(f"{name}은(는) ISO 날짜 형식이어야 합니다 (예: 2026-12-01, 지금 {val!r})")

    return val

    # raise NotImplementedError


# ---------------------------------------------------------------------
# int_in_range: args[name]이 lo~hi 사이 정수인지 검사해서 돌려준다. 없으면 default.
#
# int_in_range({}, "n", 10, 1, 50)          -> 10
# int_in_range({"n": 5}, "n", 10, 1, 50)    -> 5
# int_in_range({"n": 51}, "n", 10, 1, 50)   -> ToolInputError (범위 밖)
# int_in_range({"n": True}, "n", 10, 1, 50) -> ToolInputError (bool 거부)
# int_in_range({"n": "5"}, "n", 10, 1, 50)  -> ToolInputError (문자열 거부)
# int_in_range({"n": 5.0}, "n", 10, 1, 50)  -> ToolInputError (실수 거부)
#
# 힌트
#   - 함정: 파이썬에서 True는 int다. isinstance(True, int) == True
#     그래서 bool을 먼저 걸러야 한다
# ---------------------------------------------------------------------
def int_in_range(args: dict, name: str, default: int, lo: int, hi: int) -> int:
    val = args.get(name)
    
    if val is None: return default

    if isinstance(val, bool): raise ToolInputError(f"{name}은(는) 정수여야 합니다 (true/false는 안 됩니다)")

    if not isinstance(val, int): raise ToolInputError(f"{name}은(는) 정수여야 합니다 (지금 {val!r})")

    if not (lo <= val <= hi): raise ToolInputError(f"{name}은(는) {lo}~{hi} 사이 정수여야 합니다 (지금 {val})")

    return val
    # raise NotImplementedError


# ---------------------------------------------------------------------
# run_tool: tool 이름과 인자로 tool을 실행하고, 성공이든 실패든 결과 dict 하나를 돌려준다. 절대 예외를 밖으로 던지지 않는다.
#
# 반환 모양
#   성공: {"ok": True,  "data": tool이 돌려준 값}
#   실패: {"ok": False, "error": {"code": "INVALID_INPUT", "message": "사람이 읽을 이유"}}
#
# 순서
#   1. args가 str이면 json.loads로 dict로 바꾼다 (LLM은 인자를 JSON 문자열로 준다)
#        파싱 실패, 또는 결과가 dict가 아니면 -> INVALID_INPUT
#   2. TOOLS에 name이 없으면 -> UNKNOWN_TOOL
#   3. TOOLS[name].fn(args) 실행. fn이 async 함수면 돌아온 값을 await 해야 한다
#   4. 예외 -> 코드 매핑
#        ToolInputError -> INVALID_INPUT  (메시지는 예외 메시지 그대로)
#        NotFoundError  -> NOT_FOUND      (메시지는 예외 메시지 그대로)
#        LLMError       -> LLM_ERROR      (메시지는 예외 메시지 그대로)
#        그 밖의 예외   -> INTERNAL       (메시지는 "내부 오류"만. 예외 내용은 밖에 보이지 않게)
#   5. 성공이든 실패든 tool_logs 컬렉션에 한 건 저장:
#        {"tool": name, "args": args, "ok": True/False, "error": 실패면 error dict / 성공이면 None,
#         "duration_ms": 걸린 시간(정수 ms), "created_at": now_iso(), "source": source}
#
# source: 누가 불렀는지. "agent"(기본), "mcp", "api"
# DB가 async라서 run_tool도 async. 부르는 쪽은 await run_tool(...)
#
# 힌트
#   - 실패 결과를 만드는 작은 함수 하나를 두면 반복이 준다
#   - 걸린 시간: time.perf_counter() 를 처음과 끝에 재서 빼고 * 1000
#   - async 여부: inspect.isawaitable(돌아온 값) 이 True면 await
#   - INTERNAL의 메시지에 예외 내용을 넣으면 안 되는 이유: DB 주소, 파일 경로 같은 내부 정보가 LLM과 화면에 샌다
#   - 로그 저장은 결과를 만든 뒤 return 직전에 한 번만 (실패 경로마다 따로 쓰면 빠뜨리기 쉽다)
# ---------------------------------------------------------------------
def fail(code, message):
    return {"ok": False, "error": {"code": code, "message": message}}


async def run_tool(name: str, args: dict | str, source: str = "agent") -> dict:
    start = time.perf_counter()
    result = None

    # 1) 문자열이면 JSON -> dict
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            result = fail("INVALID_INPUT", "인자가 올바른 JSON이 아닙니다")

    # 2) 파싱은 됐는데 dict가 아님 ([1, 2], "text" 같은 것)
    if result is None and not isinstance(args, dict):
        result = fail("INVALID_INPUT", "인자는 JSON 객체({...})여야 합니다")

    # 3) 없는 tool
    if result is None and name not in TOOLS:
        result = fail("UNKNOWN_TOOL", f"{name}이라는 tool은 없습니다")

    # 4) 실행: 앞에서 실패 안 했을 때만. 실행 자체를 try 안에
    if result is None:
        try:
            out = TOOLS[name].fn(args)
            if inspect.isawaitable(out):          # async tool이면 기다림
                out = await out
            result = {"ok": True, "data": out}    # if 밖: 일반/async 둘 다 성공
        except ToolInputError as e:
            result = fail("INVALID_INPUT", str(e))
        except NotFoundError as e:
            result = fail("NOT_FOUND", str(e))
        except LLMError as e:
            result = fail("LLM_ERROR", str(e))
        except Exception:
            result = fail("INTERNAL", "내부 오류")   # 예외 내용은 숨김

    # 5) 성공이든 실패든 로그 한 건
    await get_db().tool_logs.insert_one({
        "tool": name,
        "args": args,
        "ok": result["ok"],
        "error": result.get("error"),
        "duration_ms": int((time.perf_counter() - start) * 1000),
        "created_at": now_iso(),
        "source": source,
    })
    return result
    
    # raise NotImplementedError
