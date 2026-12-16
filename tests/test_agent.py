# agent.classify / run_agent / POST /api/agent/run 테스트 (Task 13)
# 실제 API는 부르지 않는다: llm.chat, agent.run_loop를 가짜로 바꿔 끼운다
# 실행: .venv\Scripts\python -m pytest tests/test_agent.py -v

import json

import agent
import llm


def reply(content):
    return {"content": content, "tool_calls": []}


def fake_chat(*contents):
    calls = []
    queue = list(contents)

    def chat(messages, tools=None, json_mode=False):
        calls.append({"messages": messages, "json_mode": json_mode})
        return reply(queue.pop(0))
    return chat, calls


def fake_loop(monkeypatch, out):
    seen = []

    async def run_loop(messages, max_steps=agent.MAX_STEPS):
        seen.append(messages)
        return {"final_message": "답변", "steps": [], "tools_used": [], "failures": [], **out}
    monkeypatch.setattr(agent, "run_loop", run_loop)
    return seen


def step(tool, data, ok=True):
    return {"tool": tool, "args": "{}", "ok": ok, "error": None, "data": data}


def logs(client):
    return client.portal.call(lambda: agent.get_db().agent_logs.find({}).to_list())


def test_classify_valid_type(client, monkeypatch):
    chat, calls = fake_chat('{"type": "study_path"}')
    monkeypatch.setattr(llm, "chat", chat)
    assert client.portal.call(agent.classify, "뭐부터 공부해?") == "study_path"
    assert calls[0]["json_mode"] is True


def test_classify_invalid_falls_back_unknown(client, monkeypatch):
    for content in ['{"type": "weather"}', "qa입니다", "[1, 2]"]:
        chat, _ = fake_chat(content)
        monkeypatch.setattr(llm, "chat", chat)
        assert client.portal.call(agent.classify, "날씨 어때") == "unknown"


def test_draft_forces_duplicate_check(client, monkeypatch):
    # 분류 호출 없이 바로 run_loop -> 제안 정리 json 호출 1번만
    chat, calls = fake_chat(json.dumps({"duplicate_level": "low", "action": "new_post",
                                        "title": "문맥 교환 비용이 큰 이유", "tags": ["OS", "문맥교환"]}))
    monkeypatch.setattr(llm, "chat", chat)
    seen = fake_loop(monkeypatch, {
        "steps": [step("detect_duplicate", {"level": "high", "candidates": [{"id": "a" * 24, "title": "Context Switching", "score": 0.7}]})],
        "tools_used": ["detect_duplicate"]})

    res = client.post("/api/agent/run", json={"draft": {"title": "문맥 교환", "body": "왜 비싸요?"}})

    assert res.status_code == 200
    data = res.json()
    assert data["request_type"] == "duplicate_check"
    assert len(calls) == 1                                       # classify 안 함
    assert "문맥 교환" in seen[0][-1]["content"]                 # 초안이 user 메시지에 들어감
    assert data["suggestion"]["duplicate_level"] == "high"       # tool 값이 LLM 말보다 우선
    assert data["suggestion"]["action"] == "new_post"
    assert data["references"] == [{"id": "a" * 24, "title": "Context Switching"}]
    log = logs(client)[0]
    assert log["forced"] is True and log["request_type"] == "duplicate_check"
    assert log["run_id"] == data["run_id"]


def test_failures_appear_in_answer(client, monkeypatch):
    chat, _ = fake_chat('{"type": "qa"}')
    monkeypatch.setattr(llm, "chat", chat)
    fake_loop(monkeypatch, {"failures": [{"tool": "get_post", "reason": "NOT_FOUND: 글이 없습니다"}]})

    data = client.post("/api/agent/run", json={"message": "페이지 폴트가 뭐야?"}).json()

    assert "get_post" in data["answer"] and "NOT_FOUND" in data["answer"]
    assert data["failures"] == [{"tool": "get_post", "reason": "NOT_FOUND: 글이 없습니다"}]


def test_agent_api_requires_input(client):
    assert client.post("/api/agent/run", json={}).status_code == 400
    assert client.post("/api/agent/run", json={"message": "  ", "draft": {"title": " ", "body": ""}}).status_code == 400
    assert client.post("/api/agent/run", json={"message": "가" * 501}).status_code == 400


def test_study_path_in_response(client, monkeypatch):
    chat, _ = fake_chat('{"type": "study_path"}')
    monkeypatch.setattr(llm, "chat", chat)
    path = [{"id": "1" * 24, "title": "프로세스", "keyword": "Process", "section": "os"},
            {"id": "2" * 24, "title": "문맥 교환", "keyword": "Context Switching", "section": "os"}]
    seen = fake_loop(monkeypatch, {"steps": [step("rag_search", [{"id": "2" * 24, "title": "문맥 교환", "score": 0.8},
                                                                  {"id": "3" * 24, "title": "관계없는 글", "score": 0.2}]),
                                             step("study_path", path)],
                                   "tools_used": ["rag_search", "study_path"]})

    data = client.post("/api/agent/run", json={"message": "문맥 교환이 왜 비싼지 모르겠어"}).json()

    assert data["study_path"] == path                            # 순서 그대로
    assert data["references"] == [{"id": "2" * 24, "title": "문맥 교환"}]   # study_path·낮은 점수는 참고 글에서 뺌
    assert "키워드 목록" in seen[0][0]["content"]
    assert data["suggestion"] is None


def test_unknown_skips_loop(client, monkeypatch):
    chat, _ = fake_chat('{"type": "unknown"}')
    monkeypatch.setattr(llm, "chat", chat)
    seen = fake_loop(monkeypatch, {})

    data = client.post("/api/agent/run", json={"message": "오늘 점심 뭐 먹지"}).json()

    assert seen == [] and data["tools_used"] == []
    assert "도와드릴 수 있어요" in data["answer"]
    assert logs(client)[0]["request_type"] == "unknown"


def test_llm_error_hides_original(client, monkeypatch):
    def broken(*a, **kw): raise llm.LLMError("Incorrect API key provided: sk-secret")
    monkeypatch.setattr(llm, "chat", broken)

    res = client.post("/api/agent/run", json={"message": "질문"})

    assert res.status_code == 502
    assert "sk-secret" not in res.text


def test_search_posts_not_in_references(client, monkeypatch):
    chat, _ = fake_chat('{"type": "thread_summary"}')
    monkeypatch.setattr(llm, "chat", chat)
    fake_loop(monkeypatch, {"steps": [step("search_posts", [{"id": "1" * 24, "title": "후보1"}, {"id": "2" * 24, "title": "후보2"}]),
                                      step("summarize_thread", {"post_id": "2" * 24, "title": "후보2", "summary": "요약"})]})

    data = client.post("/api/agent/run", json={"message": "후보2 글 댓글 정리해줘"}).json()

    assert data["references"] == [{"id": "2" * 24, "title": "후보2"}]


def test_agent_api_rejects_long_draft_tags(client):
    res = client.post("/api/agent/run", json={"draft": {"title": "t", "body": "b", "tags": "가" * 501}})
    assert res.status_code == 400
