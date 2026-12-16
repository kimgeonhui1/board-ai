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

import asyncio
import inspect
import json
import time
import traceback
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
            if inspect.isawaitable(out):          
                out = await out
            result = {"ok": True, "data": out}    
        except ToolInputError as e:
            result = fail("INVALID_INPUT", str(e))
        except NotFoundError as e:
            result = fail("NOT_FOUND", str(e))
        except LLMError as e:
            print(f"{name} LLM 오류:", e)   # 원문엔 키·쿼터 정보가 섞일 수 있어 서버 로그에만
            result = fail("LLM_ERROR", "AI 응답을 받지 못했습니다")
        except Exception:
            traceback.print_exc()   # 원인은 서버 로그에만. 결과에는 내부 정보(경로, DB 주소)가 안 나가게 고정 문구
            result = fail("INTERNAL", "내부 오류")   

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


# =====================================================================
# Task 10: 게시판 tool 6개
#   각 tool = 본문 함수(args -> data) + schema. 검증은 위의 검증 함수로, 실패는 raise.
#   run_tool이 예외를 결과 dict로 바꾸고 tool_logs에 남긴다.
# =====================================================================

import re

import llm
import rag
from db import normalize_tags, serialize_post, to_object_id

# detect_duplicate 판정 기준 (가장 비슷한 글의 점수). Task 13에서 실제 질문으로 조정
DUP_HIGH = 0.6
DUP_MEDIUM = 0.45


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name,
        "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


async def _find_post(args: dict) -> dict:
    # post_id 검증 + 글 조회. 형식이 틀리면 INVALID_INPUT, 없으면 NOT_FOUND
    post_id = req_object_id(args, "post_id")
    post = await get_db().posts.find_one({"_id": to_object_id(post_id)})
    if post is None:
        raise NotFoundError(f"post_id {post_id} 글이 없습니다")
    return post


def _parse_json(content: str | None) -> dict:
    # json_mode 응답을 dict로. 모델이 엉뚱한 걸 주면 LLM 쪽 문제로 본다
    try:
        data = json.loads(content or "")
    except json.JSONDecodeError:
        raise LLMError("AI 응답이 JSON 형식이 아닙니다") from None
    if not isinstance(data, dict):
        raise LLMError("AI 응답이 JSON 객체가 아닙니다")
    return data


# ---------------- search_posts ----------------
async def search_posts(args: dict) -> list[dict]:
    keyword = req_str(args, "keyword", 100, required=False)
    tag = req_str(args, "tag", 50, required=False)
    date_from = opt_iso_date(args, "date_from")
    date_to = opt_iso_date(args, "date_to")
    limit = int_in_range(args, "limit", 10, 1, 50)

    if not (keyword or tag or date_from or date_to):
        raise ToolInputError("keyword, tag, date_from, date_to 중 하나 이상 넣어야 합니다")

    query = {}
    if keyword:
        # 사용자 입력을 정규식 그대로 쓰지 않게 escape
        pattern = {"$regex": re.escape(keyword), "$options": "i"}
        query["$or"] = [{"title": pattern}, {"body": pattern}, {"keyword": pattern}]
    if tag:
        query["tags"] = {"$regex": f"^{re.escape(tag)}$", "$options": "i"}
    if date_from or date_to:
        # created_at은 "2026-12-11T14:30:00" 문자열이라 문자열 비교로 기간을 거른다
        query["created_at"] = {}
        if date_from:
            query["created_at"]["$gte"] = date_from
        if date_to:
            # 날짜만 주면 그날 끝까지 포함
            query["created_at"]["$lte"] = date_to + "T23:59:59" if len(date_to) == 10 else date_to

    docs = await get_db().posts.find(query).sort("created_at", -1).limit(limit).to_list()
    return [{"id": str(d["_id"]), "title": d["title"], "author": d.get("author", ""),
             "tags": d.get("tags", []), "created_at": d.get("created_at", "")} for d in docs]


# ---------------- get_post ----------------
async def get_post(args: dict) -> dict:
    return serialize_post(await _find_post(args))


# ---------------- summarize_thread ----------------
async def summarize_thread(args: dict) -> dict:
    post = await _find_post(args)
    comments = "\n".join(f"- {c.get('author') or '익명'}: {c.get('body', '')}" for c in post.get("comments", []))
    messages = [
        {"role": "system", "content": "게시글과 댓글을 한국어 3~5문장으로 요약한다. 글에 없는 내용은 쓰지 않는다."},
        {"role": "user", "content": f"제목: {post['title']}\n\n본문:\n{post['body']}\n\n댓글:\n{comments or '(없음)'}"},
    ]
    summary = ((await asyncio.to_thread(llm.chat, messages))["content"] or "").strip()
    if not summary:
        raise LLMError("AI가 빈 요약을 돌려줬습니다")
    return {"post_id": str(post["_id"]), "title": post["title"], "summary": summary}


# ---------------- suggest_tags ----------------
async def suggest_tags(args: dict) -> dict:
    title = req_str(args, "title", 200)
    body = req_str(args, "body", 5000)

    # 이미 쓰는 태그를 보여 줘서 같은 뜻의 새 태그가 생기지 않게
    existing = sorted({t for d in await get_db().posts.find({}, {"tags": 1}).to_list() for t in d.get("tags", [])})
    messages = [
        {"role": "system", "content": (
            "게시글에 맞는 태그를 3~5개 고른다. 기존 태그 중 맞는 것이 있으면 그대로 쓰고, 없을 때만 새로 만든다. "
            '반드시 {"tags": ["태그1", "태그2", "태그3"]} 형식의 JSON으로만 답한다.')},
        {"role": "user", "content": f"기존 태그: {', '.join(existing) or '(없음)'}\n\n제목: {title}\n\n본문:\n{body}"},
    ]
    data = _parse_json((await asyncio.to_thread(llm.chat, messages, json_mode=True))["content"])
    tags = data.get("tags")
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        raise LLMError("AI 응답에 tags 목록이 없습니다")
    return {"tags": normalize_tags(tags)[:5]}


# ---------------- detect_duplicate ----------------
async def detect_duplicate(args: dict) -> dict:
    title = req_str(args, "title", 200)
    body = req_str(args, "body", 5000)

    results = await rag.retrieve(f"{title}\n{body}", k=3)
    top = results[0]["score"] if results else 0.0
    level = "high" if top >= DUP_HIGH else "medium" if top >= DUP_MEDIUM else "low"
    return {"level": level,
            "candidates": [{"id": r["post_id"], "title": r["title"], "score": round(r["score"], 3)} for r in results]}


# ---------------- rag_search ----------------
async def rag_search(args: dict) -> list[dict]:
    question = req_str(args, "question", 500)
    k = int_in_range(args, "k", 5, 1, 10)

    results = await rag.retrieve(question, k=k)
    return [{"id": r["post_id"], "title": r["title"], "score": round(r["score"], 3), "text": r["text"][:400]}
            for r in results]


# ---------------- 등록 ----------------
_POST_ID = {"type": "string", "description": "게시글 id (24자리 16진수). search_posts나 rag_search 결과의 id"}
_TITLE = {"type": "string", "description": "글 제목 (200자 이하)"}
_BODY = {"type": "string", "description": "글 본문 (5000자 이하)"}

TOOLS.update({
    "search_posts": Tool(search_posts, _schema(
        "search_posts",
        "게시글을 조건으로 찾는다. 글자 그대로 일치하는 검색이라 정확한 단어를 알 때 쓴다. 최신순.",
        {"keyword": {"type": "string", "description": "제목·본문·키워드에 들어간 단어"},
         "tag": {"type": "string", "description": "태그 (정확히 일치)"},
         "date_from": {"type": "string", "description": "이 날짜 이후 (ISO, 예: 2026-12-01)"},
         "date_to": {"type": "string", "description": "이 날짜까지 (ISO, 예: 2026-12-31)"},
         "limit": {"type": "integer", "description": "최대 개수 (1~50, 기본 10)"}},
        [])),
    "get_post": Tool(get_post, _schema(
        "get_post", "게시글 하나의 본문과 댓글까지 전부 가져온다.",
        {"post_id": _POST_ID}, ["post_id"])),
    "summarize_thread": Tool(summarize_thread, _schema(
        "summarize_thread", "게시글과 댓글을 3~5문장으로 요약한다.",
        {"post_id": _POST_ID}, ["post_id"])),
    "suggest_tags": Tool(suggest_tags, _schema(
        "suggest_tags", "새 글의 제목과 본문을 보고 태그 3~5개를 추천한다. 기존 태그를 우선 쓴다.",
        {"title": _TITLE, "body": _BODY}, ["title", "body"])),
    "detect_duplicate": Tool(detect_duplicate, _schema(
        "detect_duplicate", "새 글과 비슷한 기존 글을 찾아 중복 가능성(high/medium/low)과 후보 최대 3개를 돌려준다.",
        {"title": _TITLE, "body": _BODY}, ["title", "body"])),
    "rag_search": Tool(rag_search, _schema(
        "rag_search", "질문과 뜻이 비슷한 게시글 조각을 의미 검색으로 찾는다. 단어가 정확히 안 맞아도 찾는다.",
        {"question": {"type": "string", "description": "찾을 내용 (500자 이하)"},
         "k": {"type": "integer", "description": "최대 개수 (1~10, 기본 5)"}},
        ["question"])),
})

# agent가 LLM에게 넘길 tool 설명서 목록
OPENAI_TOOL_SCHEMAS = [t.schema for t in TOOLS.values()]


# =====================================================================
# Task 10b: study_path tool   <- [직접] 본문은 사용자가 작성 (등록·schema는 Claude가 해 둠)
# ---------------------------------------------------------------------
# study_path: 공부하고 싶은 키워드들 -> 선행 개념부터 읽을 글 순서
#
# 입력: {"keywords": ["페이지 폴트", "TLB"]}   (문자열 1~5개)
# 출력: [{"id", "title", "keyword", "section"}, ...]  study.build_path가 준 순서 그대로
#
# 규칙
#   - keywords가 list가 아니거나, 비었거나, 5개 넘거나, 문자열이 아닌 게 섞이면 -> ToolInputError
#     (각 원소는 strip해서 쓰고, strip 후 빈 문자열도 오류)
#   - posts에서 keyword가 있는 글만 모아 prereqs dict를 만든다: {글의 keyword: 글의 prereqs}
#     (다뤄주세요 글은 keyword가 없다)
#   - build_path가 KeyError -> NotFoundError (메시지에 그 키워드를 넣기)
#   - 사이클(ValueError)은 게시판 데이터 문제라 따로 잡지 않는다 -> run_tool이 INTERNAL로 바꿈
#
# 힌트
#   - 검증 함수는 문자열·숫자용이라 리스트는 직접 검사한다 (isinstance(값, list))
#   - posts를 한 번만 읽어서, prereqs dict와 {keyword: 글} dict를 같이 만들어 두면
#     build_path 결과를 글 정보로 바꿀 때 다시 DB를 안 읽어도 된다
#   - find({"keyword": {"$exists": True, "$ne": ""}})  : keyword가 있는 글만
#   - KeyError의 키워드 꺼내기: except KeyError as e: -> e.args[0]
# ---------------------------------------------------------------------
import study


async def study_path(args: dict) -> list[dict]:
    raw = args.get("keywords")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 5:
        raise ToolInputError("keywords는 키워드 1~5개의 리스트여야 합니다")

    keywords = []
    for k in raw:
        if not isinstance(k, str) or k.strip() == "":
            raise ToolInputError("keywords의 각 항목은 비어 있지 않은 문자열이어야 합니다")
        keywords.append(k.strip())

    posts = await get_db().posts.find({"keyword": {"$exists": True, "$ne": ""}}).to_list()

    prereqs = {}   # {"페이지 폴트": ["가상 메모리"], ...}   build_path에 넘길 것
    by_kw = {}     # {"페이지 폴트": 글 문서, ...}            4단계에서 id·title을 꺼낼 것

    for p in posts:
        prereqs[p["keyword"]] = p.get("prereqs", [])
        by_kw[p["keyword"]] = p

    try:
        path = study.build_path(keywords, prereqs)
    except KeyError as e:
        raise NotFoundError(f"'{e.args[0]}' 키워드 글이 없습니다 " ) from None
    
    return [{"id": str(by_kw[k]["_id"]), "title": by_kw[k]["title"],
         "keyword": by_kw[k]["keyword"], "section": by_kw[k]["section"]} for k in path]

    # raise NotImplementedError


TOOLS["study_path"] = Tool(study_path, _schema(
    "study_path",
    "공부하고 싶은 개념(키워드)들을 받아, 먼저 알아야 할 선행 개념부터 읽을 글 순서를 돌려준다.",
    {"keywords": {"type": "array", "items": {"type": "string"},
                  "description": "공부하고 싶은 키워드 1~5개 (게시판 글의 keyword, 예: 페이지 폴트)"}},
    ["keywords"]))
OPENAI_TOOL_SCHEMAS = [t.schema for t in TOOLS.values()]
