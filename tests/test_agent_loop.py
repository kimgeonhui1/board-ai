# agent.run_loop 테스트 (Task 12)
# 실제 API는 부르지 않는다
#   - FakeLLM: 미리 정한 응답을 순서대로 돌려주고, 받은 messages·tools를 기록
#   - run_tool: 가짜로 바꿔 끼워 몇 번, 무엇으로 불렸는지 기록 (bad JSON 테스트만 진짜 사용)
# 실행: .venv\Scripts\python -m pytest tests/test_agent_loop.py -v

import json

import pytest

import agent
import llm


def text(content):
    return {"content": content, "tool_calls": []}


def call(name, arguments, call_id=None):
    return {"content": None, "tool_calls": [{"id": call_id or f"call_{name}", "name": name, "arguments": arguments}]}


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, messages, tools=None, json_mode=False):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools})
        return self.responses.pop(0)


@pytest.fixture
def fake_tools(monkeypatch):
    ran = []
    results = {}

    async def fake_run_tool(name, args, source="agent"):
        ran.append((name, args))
        return results.get(name, {"ok": True, "data": {"tool": name}})

    monkeypatch.setattr(agent, "run_tool", fake_run_tool)
    return ran, results


def run(client, messages, **kw):
    return client.portal.call(lambda: agent.run_loop(messages, **kw))


START = [{"role": "system", "content": "sys"}, {"role": "user", "content": "질문"}]


def test_stops_when_no_tool_calls(client, monkeypatch, fake_tools):
    fake = FakeLLM([text("답변")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert out == {"final_message": "답변", "steps": [], "tools_used": [], "failures": []}
    assert fake.calls[0]["tools"] == agent.OPENAI_TOOL_SCHEMAS


def test_runs_tool_then_answers(client, monkeypatch, fake_tools):
    ran, _ = fake_tools
    fake = FakeLLM([call("get_post", '{"post_id": "x"}', "c1"), text("최종")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert out["final_message"] == "최종"
    assert out["tools_used"] == ["get_post"]
    assert out["steps"] == [{"tool": "get_post", "args": '{"post_id": "x"}', "ok": True, "error": None, "data": {"tool": "get_post"}}]
    assert ran == [("get_post", '{"post_id": "x"}')]

    # 두 번째 chat에는 assistant(tool_calls) 메시지와 짝이 맞는 tool 결과 메시지가 들어가 있어야 한다
    second = fake.calls[1]["messages"]
    assert second[-2]["role"] == "assistant"
    assert second[-2]["tool_calls"][0]["id"] == "c1"
    assert second[-1]["role"] == "tool" and second[-1]["tool_call_id"] == "c1"
    assert json.loads(second[-1]["content"]) == {"ok": True, "data": {"tool": "get_post"}}


def test_does_not_change_callers_messages(client, monkeypatch, fake_tools):
    monkeypatch.setattr(llm, "chat", FakeLLM([call("get_post", "{}"), text("끝")]))
    messages = list(START)
    run(client, messages)
    assert messages == START


def test_repeated_call_not_executed(client, monkeypatch, fake_tools):
    ran, _ = fake_tools
    fake = FakeLLM([call("get_post", '{"post_id": "x"}', "c1"),
                    call("get_post", '{"post_id": "x"}', "c2"),
                    text("끝")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert len(ran) == 1
    assert out["failures"][0]["tool"] == "get_post"
    assert out["failures"][0]["reason"].startswith("REPEATED_CALL")
    assert [s["ok"] for s in out["steps"]] == [True, False]
    # 막힌 호출도 tool 메시지로 답해야 다음 chat이 거절당하지 않는다
    last = fake.calls[2]["messages"][-1]
    assert last["role"] == "tool" and last["tool_call_id"] == "c2"
    assert json.loads(last["content"])["error"]["code"] == "REPEATED_CALL"


def test_tool_limit(client, monkeypatch, fake_tools):
    ran, _ = fake_tools
    fake = FakeLLM([call("rag_search", f'{{"question": "q{i}"}}', f"c{i}") for i in range(4)] + [text("끝")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert len(ran) == 3
    assert out["failures"] == [{"tool": "rag_search", "reason": out["failures"][0]["reason"]}]
    assert out["failures"][0]["reason"].startswith("TOOL_LIMIT")
    assert out["tools_used"] == ["rag_search"]


def test_several_tool_calls_in_one_reply(client, monkeypatch, fake_tools):
    ran, _ = fake_tools
    both = {"content": None, "tool_calls": [
        {"id": "a", "name": "search_posts", "arguments": '{"tag": "OS"}'},
        {"id": "b", "name": "get_post", "arguments": '{"post_id": "x"}'}]}
    fake = FakeLLM([both, text("끝")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert out["tools_used"] == ["search_posts", "get_post"]
    tool_msgs = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["a", "b"]


def test_max_steps_forces_final(client, monkeypatch, fake_tools):
    fake = FakeLLM([call("rag_search", f'{{"question": "q{i}"}}', f"c{i}") for i in range(3)] + [text("마지막")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START, max_steps=3)

    assert out["final_message"] == "마지막"
    assert len(fake.calls) == 4                     # max_steps + 1
    assert fake.calls[-1]["tools"] is None          # 마지막은 tool 없이
    assert fake.calls[-1]["messages"][-1] == {"role": "user", "content": agent.FINAL_PROMPT}


def test_failure_reason_recorded(client, monkeypatch, fake_tools):
    _, results = fake_tools
    results["get_post"] = {"ok": False, "error": {"code": "NOT_FOUND", "message": "글이 없습니다"}}
    monkeypatch.setattr(llm, "chat", FakeLLM([call("get_post", '{"post_id": "x"}'), text("끝")]))

    out = run(client, START)

    assert out["failures"] == [{"tool": "get_post", "reason": "NOT_FOUND: 글이 없습니다"}]
    assert out["steps"][0]["error"] == {"code": "NOT_FOUND", "message": "글이 없습니다"}
    assert out["tools_used"] == ["get_post"]        # 실행은 했으니 사용한 tool에 들어감


def test_bad_json_args_recorded(client, monkeypatch):
    # 진짜 run_tool 사용: LLM이 깨진 JSON을 줘도 예외 없이 INVALID_INPUT 실패로 남아야 한다
    monkeypatch.setattr(llm, "chat", FakeLLM([call("get_post", "{oops"), text("끝")]))

    out = run(client, START)

    assert out["final_message"] == "끝"
    assert out["failures"][0]["reason"].startswith("INVALID_INPUT")


def test_none_content_becomes_empty_string(client, monkeypatch, fake_tools):
    monkeypatch.setattr(llm, "chat", FakeLLM([{"content": None, "tool_calls": []}]))
    assert run(client, START)["final_message"] == ""


def test_assistant_message_keeps_gemini_signature():
    # Gemini는 tool_call의 thought_signature를 다음 요청에 돌려받아야 한다 (없으면 400)
    sig = {"google": {"thought_signature": "abc"}}
    reply = {"content": None, "tool_calls": [{"id": "c1", "name": "get_post", "arguments": "{}", "extra_content": sig}]}
    assert agent.assistant_message(reply)["tool_calls"][0]["extra_content"] == sig
    assert "extra_content" not in agent.assistant_message(call("get_post", "{}"))["tool_calls"][0]


def test_repeated_call_ignores_spacing_and_key_order(client, monkeypatch, fake_tools):
    ran, _ = fake_tools
    fake = FakeLLM([call("search_posts", '{"tag": "OS", "limit": 3}'),
                    call("search_posts", '{ "limit":3, "tag":"OS" }'), text("끝")])
    monkeypatch.setattr(llm, "chat", fake)

    out = run(client, START)

    assert len(ran) == 1
    assert out["failures"][0]["reason"].startswith("REPEATED_CALL")
