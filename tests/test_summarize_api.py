# POST /api/posts/<id>/summarize 테스트 (상세 화면 "AI 요약" 버튼)
# 실제 API는 부르지 않는다: llm.chat을 가짜로 바꿔 끼운다
# 실행: .venv\Scripts\python -m pytest tests/test_summarize_api.py -v

import os

from pymongo import MongoClient

import llm
from llm import LLMError


def mongo():
    return MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017"))


def add_post():
    with mongo() as c:
        doc = {"title": "페이지 폴트", "body": "없는 페이지 접근", "author": "t", "section": "os",
               "tags": [], "comments": [], "created_at": "2026-12-01T09:00:00"}
        return str(c["board_ai_test"].posts.insert_one(doc).inserted_id)


def test_summarize_ok_and_logged(client, monkeypatch):
    post_id = add_post()
    monkeypatch.setattr(llm, "chat", lambda messages, **kw: {"content": "요약입니다", "tool_calls": []})

    res = client.post(f"/api/posts/{post_id}/summarize")

    assert res.status_code == 200
    assert res.json() == {"post_id": post_id, "title": "페이지 폴트", "summary": "요약입니다"}
    with mongo() as c:
        [log] = list(c["board_ai_test"].tool_logs.find())
    assert log["tool"] == "summarize_thread" and log["source"] == "api"


def test_summarize_not_found(client):
    assert client.post("/api/posts/6758a1b2c3d4e5f6a7b8c9d0/summarize").status_code == 404
    assert client.post("/api/posts/abc/summarize").json()["error"]["code"] == "NOT_FOUND"


def test_summarize_llm_error_hidden(client, monkeypatch):
    post_id = add_post()

    def broken(messages, **kw):
        raise LLMError("Incorrect API key provided: sk-secret")
    monkeypatch.setattr(llm, "chat", broken)

    res = client.post(f"/api/posts/{post_id}/summarize")

    assert res.status_code == 502
    assert res.json()["error"]["code"] == "LLM_ERROR"
    assert "sk-secret" not in res.text
