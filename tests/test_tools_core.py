# tools.py Task 9 테스트: 검증 함수 4개 + run_tool 공통 래퍼
# run_tool은 테스트 안에서만 가짜 tool(echo, boom ...)을 TOOLS에 잠깐 등록해서 시험한다 (monkeypatch.setitem)
# tool_logs 확인은 테스트 DB(board_ai_test)를 동기 클라이언트로 직접 읽는다
# 실행: .venv\Scripts\python -m pytest tests/test_tools_core.py -v

import os

import pytest
from pymongo import MongoClient

import tools
from llm import LLMError
from tools import (NotFoundError, Tool, ToolInputError, int_in_range,
                   opt_iso_date, req_object_id, req_str, run_tool)

FAKE_SCHEMA = {"type": "function", "function": {"name": "fake", "description": "", "parameters": {}}}


def logs():
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        return list(c["board_ai_test"].tool_logs.find({}, {"_id": 0}))


def register(monkeypatch, name, fn):
    monkeypatch.setitem(tools.TOOLS, name, Tool(fn=fn, schema=FAKE_SCHEMA))


# ---------------- 검증 함수 ----------------

def test_req_str_strips_and_limits():
    assert req_str({"t": "  hi "}, "t", 10) == "hi"
    assert req_str({"t": "x" * 10}, "t", 10) == "x" * 10          # 딱 max_len은 통과
    with pytest.raises(ToolInputError): req_str({"t": "   "}, "t", 10)
    with pytest.raises(ToolInputError): req_str({"t": "x" * 11}, "t", 10)
    with pytest.raises(ToolInputError): req_str({"t": 3}, "t", 10)
    with pytest.raises(ToolInputError): req_str({}, "t", 10)
    with pytest.raises(ToolInputError): req_str({"t": None}, "t", 10)


def test_req_str_optional():
    assert req_str({}, "t", 10, required=False) is None
    assert req_str({"t": "  "}, "t", 10, required=False) is None
    with pytest.raises(ToolInputError): req_str({"t": 3}, "t", 10, required=False)   # 줬는데 타입이 틀리면 오류


def test_error_message_names_the_argument():
    # LLM이 무엇을 고쳐야 할지 알 수 있게 메시지에 인자 이름이 들어가야 한다
    with pytest.raises(ToolInputError, match="title"):
        req_str({"title": ""}, "title", 200)


def test_req_object_id():
    good = "6758a1b2c3d4e5f6a7b8c9d0"
    assert req_object_id({"id": good}, "id") == good
    assert req_object_id({"id": f"  {good} "}, "id") == good
    with pytest.raises(ToolInputError): req_object_id({"id": "abc"}, "id")
    with pytest.raises(ToolInputError): req_object_id({}, "id")
    with pytest.raises(ToolInputError): req_object_id({"id": 123}, "id")


def test_opt_iso_date():
    assert opt_iso_date({}, "d") is None
    assert opt_iso_date({"d": "2026-12-01"}, "d") == "2026-12-01"
    assert opt_iso_date({"d": "2026-12-01T09:30:00"}, "d") == "2026-12-01T09:30:00"
    with pytest.raises(ToolInputError): opt_iso_date({"d": "어제"}, "d")
    with pytest.raises(ToolInputError): opt_iso_date({"d": "2026-13-40"}, "d")
    with pytest.raises(ToolInputError): opt_iso_date({"d": 20261201}, "d")


def test_int_in_range():
    assert int_in_range({}, "n", 10, 1, 50) == 10
    assert int_in_range({"n": 1}, "n", 10, 1, 50) == 1               # 경계 포함
    assert int_in_range({"n": 50}, "n", 10, 1, 50) == 50
    with pytest.raises(ToolInputError): int_in_range({"n": 0}, "n", 10, 1, 50)
    with pytest.raises(ToolInputError): int_in_range({"n": 51}, "n", 10, 1, 50)
    with pytest.raises(ToolInputError): int_in_range({"n": True}, "n", 10, 1, 50)
    with pytest.raises(ToolInputError): int_in_range({"n": "5"}, "n", 10, 1, 50)
    with pytest.raises(ToolInputError): int_in_range({"n": 5.0}, "n", 10, 1, 50)


# ---------------- run_tool ----------------

def test_run_tool_ok_and_logged(client, monkeypatch):
    register(monkeypatch, "echo", lambda args: {"you_said": req_str(args, "text", 20)})

    result = client.portal.call(run_tool, "echo", {"text": " hi "})

    assert result == {"ok": True, "data": {"you_said": "hi"}}
    [log] = logs()
    assert log["tool"] == "echo"
    assert log["args"] == {"text": " hi "}
    assert log["ok"] is True
    assert log["error"] is None
    assert log["source"] == "agent"                                  # 기본값
    assert isinstance(log["duration_ms"], int) and log["duration_ms"] >= 0
    assert log["created_at"]


def test_run_tool_json_string_args(client, monkeypatch):
    # LLM은 인자를 JSON 문자열로 준다
    register(monkeypatch, "echo", lambda args: args["text"])
    assert client.portal.call(run_tool, "echo", '{"text": "안녕"}') == {"ok": True, "data": "안녕"}


def test_run_tool_async_fn(client, monkeypatch):
    async def echo(args):
        return args["text"]
    register(monkeypatch, "echo", echo)
    assert client.portal.call(run_tool, "echo", {"text": "a"}) == {"ok": True, "data": "a"}


@pytest.mark.parametrize("bad", ["{not json", "[1, 2]", '"text"'])
def test_run_tool_bad_json_args(client, monkeypatch, bad):
    called = []
    register(monkeypatch, "echo", lambda args: called.append(args))

    result = client.portal.call(run_tool, "echo", bad)

    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_INPUT"
    assert called == []                                              # tool은 실행 안 됨
    assert logs()[0]["ok"] is False                                  # 실패도 기록


def test_run_tool_unknown(client):
    result = client.portal.call(run_tool, "no_such_tool", {})
    assert result["ok"] is False
    assert result["error"]["code"] == "UNKNOWN_TOOL"
    assert logs()[0]["tool"] == "no_such_tool"


def test_run_tool_maps_known_errors(client, monkeypatch):
    def bad_input(args): raise ToolInputError("post_id 형식이 아닙니다")
    def missing(args): raise NotFoundError("글을 찾을 수 없습니다")
    def llm_down(args): raise LLMError("LLM 호출 실패")
    register(monkeypatch, "bad_input", bad_input)
    register(monkeypatch, "missing", missing)
    register(monkeypatch, "llm_down", llm_down)

    assert client.portal.call(run_tool, "bad_input", {})["error"] == {"code": "INVALID_INPUT", "message": "post_id 형식이 아닙니다"}
    assert client.portal.call(run_tool, "missing", {})["error"] == {"code": "NOT_FOUND", "message": "글을 찾을 수 없습니다"}
    assert client.portal.call(run_tool, "llm_down", {})["error"]["code"] == "LLM_ERROR"
    assert [l["error"]["code"] for l in logs()] == ["INVALID_INPUT", "NOT_FOUND", "LLM_ERROR"]


def test_run_tool_internal_error_hidden(client, monkeypatch):
    def boom(args): raise RuntimeError("secret mongodb://admin:pw@host")
    register(monkeypatch, "boom", boom)

    result = client.portal.call(run_tool, "boom", {})

    assert result["ok"] is False
    assert result["error"]["code"] == "INTERNAL"
    assert "secret" not in result["error"]["message"]                # 내부 정보가 밖으로 새지 않음
    [log] = logs()
    assert log["ok"] is False
    assert "secret" not in str(log["error"])


def test_run_tool_records_source(client, monkeypatch):
    register(monkeypatch, "echo", lambda args: 1)
    client.portal.call(run_tool, "echo", {}, "mcp")
    assert logs()[0]["source"] == "mcp"
