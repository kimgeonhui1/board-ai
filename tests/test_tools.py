# tools.py Task 10 테스트: 게시판 tool 6개
# 실제 API는 부르지 않는다: llm.chat, rag.retrieve를 가짜로 바꿔 끼운다 (monkeypatch)
# 글은 테스트 DB(board_ai_test)에 직접 넣는다 -> 임베딩(on_post_changed)이 안 돈다
# 실행: .venv\Scripts\python -m pytest tests/test_tools.py -v

import json
import os

import pytest
from pymongo import MongoClient

import llm
import rag
import tools
from llm import LLMError
from tools import OPENAI_TOOL_SCHEMAS, TOOLS, run_tool


def add_post(title, created_at, tags=(), body="본문", keyword="", comments=()):
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        doc = {"title": title, "body": body, "author": "tester", "section": "os", "keyword": keyword,
               "prereqs": [], "tags": list(tags), "comments": list(comments), "created_at": created_at}
        return str(c["board_ai_test"].posts.insert_one(doc).inserted_id)


def call(client, name, args):
    return client.portal.call(run_tool, name, args)


def fake_chat(content):
    calls = []

    def chat(messages, tools=None, json_mode=False):
        calls.append({"messages": messages, "json_mode": json_mode})
        return {"content": content, "tool_calls": []}
    return chat, calls


# ---------------- search_posts ----------------

def test_search_posts_requires_condition(client):
    result = call(client, "search_posts", {"limit": 5})
    assert result["error"]["code"] == "INVALID_INPUT"


def test_search_posts_by_tag_and_date(client):
    add_post("오래된 페이지 폴트", "2026-11-01T09:00:00", tags=["메모리"])
    add_post("새 페이지 폴트", "2026-12-05T09:00:00", tags=["메모리"])
    add_post("TCP", "2026-12-06T09:00:00", tags=["네트워크"])

    result = call(client, "search_posts", {"tag": "메모리", "date_from": "2026-12-01"})

    assert result["ok"] is True
    assert [p["title"] for p in result["data"]] == ["새 페이지 폴트"]


def test_search_posts_keyword_latest_first_and_limit(client):
    add_post("스택 1", "2026-12-01T09:00:00")
    add_post("스택 2", "2026-12-03T09:00:00")
    add_post("큐", "2026-12-04T09:00:00", body="스택과 비교")      # 본문에만 있어도 찾음
    add_post("힙", "2026-12-05T09:00:00")

    result = call(client, "search_posts", {"keyword": "스택", "limit": 2})

    assert [p["title"] for p in result["data"]] == ["큐", "스택 2"]
    assert set(result["data"][0]) == {"id", "title", "author", "tags", "created_at"}


def test_search_posts_date_to_includes_whole_day(client):
    add_post("그날 밤", "2026-12-05T23:30:00")
    result = call(client, "search_posts", {"date_to": "2026-12-05"})
    assert [p["title"] for p in result["data"]] == ["그날 밤"]


def test_search_posts_keyword_is_not_regex(client):
    add_post("a.b", "2026-12-01T09:00:00")
    add_post("axb", "2026-12-02T09:00:00")
    result = call(client, "search_posts", {"keyword": "a.b"})
    assert [p["title"] for p in result["data"]] == ["a.b"]


# ---------------- get_post ----------------

def test_get_post_ok(client):
    post_id = add_post("페이지 폴트", "2026-12-01T09:00:00", comments=[{"author": "a", "body": "좋아요"}])
    result = call(client, "get_post", {"post_id": post_id})
    assert result["data"]["id"] == post_id
    assert result["data"]["comments"][0]["body"] == "좋아요"


def test_get_post_not_found(client):
    result = call(client, "get_post", {"post_id": "6758a1b2c3d4e5f6a7b8c9d0"})
    assert result["error"]["code"] == "NOT_FOUND"


def test_get_post_bad_id(client):
    result = call(client, "get_post", {"post_id": "abc"})
    assert result["error"]["code"] == "INVALID_INPUT"


# ---------------- summarize_thread ----------------

def test_summarize_thread(client, monkeypatch):
    post_id = add_post("페이지 폴트", "2026-12-01T09:00:00", body="없는 페이지 접근",
                       comments=[{"author": "kim", "body": "스왑 얘기도"}])
    chat, calls = fake_chat("  요약 문장  ")
    monkeypatch.setattr(llm, "chat", chat)

    result = call(client, "summarize_thread", {"post_id": post_id})

    assert result["data"] == {"post_id": post_id, "title": "페이지 폴트", "summary": "요약 문장"}
    user_msg = calls[0]["messages"][-1]["content"]
    assert "없는 페이지 접근" in user_msg and "스왑 얘기도" in user_msg


# ---------------- suggest_tags ----------------

def test_suggest_tags(client, monkeypatch):
    add_post("기존", "2026-12-01T09:00:00", tags=["메모리", "OS"])
    chat, calls = fake_chat(json.dumps({"tags": ["메모리", " 페이징 ", "메모리", "TLB"]}))
    monkeypatch.setattr(llm, "chat", chat)

    result = call(client, "suggest_tags", {"title": "페이지 테이블", "body": "주소 변환"})

    assert result["data"] == {"tags": ["메모리", "페이징", "TLB"]}
    assert calls[0]["json_mode"] is True
    assert "메모리" in calls[0]["messages"][-1]["content"]                 # 기존 태그를 보여 줌


def test_suggest_tags_bad_llm_json(client, monkeypatch):
    chat, _ = fake_chat("태그는 메모리입니다")
    monkeypatch.setattr(llm, "chat", chat)
    result = call(client, "suggest_tags", {"title": "t", "body": "b"})
    assert result["error"]["code"] == "LLM_ERROR"


def test_suggest_tags_llm_error(client, monkeypatch):
    def broken(*a, **kw): raise LLMError("API 키 오류")
    monkeypatch.setattr(llm, "chat", broken)
    result = call(client, "suggest_tags", {"title": "t", "body": "b"})
    assert result["error"]["code"] == "LLM_ERROR"


# ---------------- detect_duplicate / rag_search ----------------

def fake_retrieve(score):
    async def retrieve(question, k=5):
        return [{"post_id": "p1", "title": "비슷한 글", "score": score, "text": "x" * 1000},
                {"post_id": "p2", "title": "덜 비슷한 글", "score": score - 0.1, "text": "y"}][:k]
    return retrieve


@pytest.mark.parametrize("score, level", [(0.7, "high"), (0.6, "high"), (0.5, "medium"), (0.2, "low")])
def test_detect_duplicate_levels(client, monkeypatch, score, level):
    monkeypatch.setattr(rag, "retrieve", fake_retrieve(score))
    result = call(client, "detect_duplicate", {"title": "t", "body": "b"})
    assert result["data"]["level"] == level
    assert result["data"]["candidates"][0] == {"id": "p1", "title": "비슷한 글", "score": score}


def test_detect_duplicate_no_posts(client, monkeypatch):
    async def empty(question, k=5): return []
    monkeypatch.setattr(rag, "retrieve", empty)
    result = call(client, "detect_duplicate", {"title": "t", "body": "b"})
    assert result["data"] == {"level": "low", "candidates": []}


def test_rag_search_cuts_text(client, monkeypatch):
    monkeypatch.setattr(rag, "retrieve", fake_retrieve(0.8))
    result = call(client, "rag_search", {"question": "페이지 폴트", "k": 1})
    [hit] = result["data"]
    assert hit["id"] == "p1" and len(hit["text"]) == 400


def test_rag_search_k_out_of_range(client):
    result = call(client, "rag_search", {"question": "q", "k": 11})
    assert result["error"]["code"] == "INVALID_INPUT"


# ---------------- schema ----------------

def test_schemas_match_registry():
    names = {s["function"]["name"] for s in OPENAI_TOOL_SCHEMAS}
    assert names == set(TOOLS) == {"search_posts", "get_post", "summarize_thread",
                                   "suggest_tags", "detect_duplicate", "rag_search",
                                   "study_path"}
    for s in OPENAI_TOOL_SCHEMAS:
        params = s["function"]["parameters"]
        assert set(params["required"]) <= set(params["properties"])
