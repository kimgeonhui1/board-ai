# rag.retrieve / rag.answer / POST /api/rag/ask 테스트
# 실제 API는 부르지 않는다: llm.embed, llm.chat을 가짜 함수로 바꿔 끼운다 (monkeypatch)
# chunks는 index_post를 거치지 않고 테스트 DB에 직접 넣는다 -> 벡터를 마음대로 정할 수 있음
# 실행: .venv\Scripts\python -m pytest tests/test_rag_answer.py -v

import os

import pytest
from pymongo import MongoClient

import llm
import rag
from llm import LLMError


def add_chunk(post_id, title, index, text, embedding):
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        c["board_ai_test"].chunks.insert_one(
            {"post_id": post_id, "post_title": title, "chunk_index": index,
             "text": text, "embedding": embedding})


@pytest.fixture
def calls(monkeypatch):
    # 가짜 embed: 질문은 항상 [1, 0] 방향
    # 가짜 chat: 받은 messages를 기록하고 정해진 답을 돌려준다
    record = {"embed": 0, "chat": []}

    def fake_embed(texts):
        record["embed"] += 1
        return [[1.0, 0.0] for _ in texts]

    def fake_chat(messages, tools=None, json_mode=False):
        record["chat"].append(messages)
        return {"content": "페이지 폴트는 ... 입니다 [1]", "tool_calls": []}

    monkeypatch.setattr(llm, "embed", fake_embed)
    monkeypatch.setattr(llm, "chat", fake_chat)
    return record


# ---------------- retrieve ----------------

def test_retrieve_empty_index_skips_embed(client, calls):
    # 인덱스가 비었으면 embed를 부를 필요도 없다 (API 호출 낭비 X)
    assert client.portal.call(rag.retrieve, "아무 질문") == []
    assert calls["embed"] == 0


def test_retrieve_groups_by_post(client, calls):
    add_chunk("p1", "페이지 폴트", 0, "p1 조각0", [1.0, 0.0])    # 점수 1.0
    add_chunk("p1", "페이지 폴트", 1, "p1 조각1", [0.9, 0.1])    # 점수 0.99 (같은 글)
    add_chunk("p2", "TCP", 0, "p2 조각0", [0.0, 1.0])           # 점수 0.0

    results = client.portal.call(rag.retrieve, "페이지 폴트가 뭐야")

    assert [r["post_id"] for r in results] == ["p1", "p2"]       # p1은 한 번만
    assert results[0]["title"] == "페이지 폴트"
    assert results[0]["text"] == "p1 조각0"                       # 최고 점수 조각의 text
    assert results[0]["score"] == pytest.approx(1.0)
    assert results[0]["score"] >= results[1]["score"]           # 점수 내림차순


def test_retrieve_limits_k(client, calls):
    for i in range(4):
        add_chunk(f"p{i}", f"글{i}", 0, "내용", [1.0, float(i)])
    results = client.portal.call(rag.retrieve, "질문", 2)
    assert [r["post_id"] for r in results] == ["p0", "p1"]       # 각도 작은 순 2개


# ---------------- answer ----------------

def test_answer_without_index_is_not_enough(client, calls):
    result = client.portal.call(rag.answer, "페이지 폴트가 뭐야")
    assert result["enough_evidence"] is False
    assert result["sources"] == []
    assert result["answer"] == rag.NO_EVIDENCE_ANSWER
    assert calls["chat"] == []                                   # LLM 안 부름


def test_answer_low_score_is_not_enough(client, calls):
    add_chunk("p2", "TCP", 0, "TCP 내용", [0.0, 1.0])           # 질문과 수직 -> 점수 0
    result = client.portal.call(rag.answer, "페이지 폴트가 뭐야")
    assert result["enough_evidence"] is False
    assert calls["chat"] == []                                   # 억지로 답하지 않음


def test_answer_includes_sources(client, calls):
    add_chunk("p1", "페이지 폴트", 0, "없는 페이지에 접근하면 발생", [1.0, 0.0])
    add_chunk("p2", "TCP", 0, "TCP 내용", [0.0, 1.0])            # 무관한 글

    result = client.portal.call(rag.answer, "페이지 폴트가 뭐야")

    assert result["enough_evidence"] is True
    assert result["answer"] == "페이지 폴트는 ... 입니다 [1]"
    # 기준 점수 미만인 글(p2)은 참고 글에 넣지 않는다
    # p1은 posts에 없는 가짜 id라서 섹션은 ""
    assert result["sources"] == [{"id": "p1", "title": "페이지 폴트", "score": pytest.approx(1.0), "section": ""}]

    # LLM에 보낸 메시지: system 지시 + 근거 글이 들어간 user 메시지
    messages = calls["chat"][0]
    assert messages[0]["role"] == "system"
    user_text = messages[-1]["content"]
    assert "[1] 페이지 폴트" in user_text                     # 글 id 대신 순번
    assert "p1" not in user_text                                 # DB id는 AI에게 안 보임
    assert "없는 페이지에 접근하면 발생" in user_text
    assert "TCP 내용" not in user_text
    assert "페이지 폴트가 뭐야" in user_text


def test_answer_numbers_match_sources(client, calls):
    # 답변의 [1], [2]가 참고 글 목록 1번, 2번과 같은 글을 가리켜야 한다
    add_chunk("p1", "페이지 폴트", 0, "폴트 내용", [1.0, 0.0])     # 점수 1.0 -> 1번
    add_chunk("p3", "페이징", 0, "페이징 내용", [1.0, 0.2])        # 점수 0.98 -> 2번

    result = client.portal.call(rag.answer, "페이지 폴트가 뭐야")

    assert [s["id"] for s in result["sources"]] == ["p1", "p3"]
    user_text = calls["chat"][0][-1]["content"]
    assert "[1] 페이지 폴트" in user_text
    assert "[2] 페이징" in user_text


def test_answer_sources_have_section_name(client, calls):
    # 실제 글을 쓰면 훅이 (가짜 embed로) 인덱싱한다 -> 참고 글에 섹션 이름이 붙어야 한다
    res = client.post("/api/posts", json={"title": "페이지 폴트", "body": "없는 페이지 접근",
                                          "author": "s1", "tags": "OS", "section": "os"})
    pid = res.json()["id"]

    result = client.portal.call(rag.answer, "페이지 폴트가 뭐야")

    assert result["sources"][0]["id"] == pid
    assert result["sources"][0]["section"] == "OS"


def test_answer_ignores_request_posts(client, calls):
    # 다뤄주세요 요청 글("위상 정렬도 다뤄주세요!")은 질문과 아무리 비슷해도 근거가 아니다
    client.post("/api/posts", json={"title": "위상 정렬도 다뤄주세요!", "body": "위상 정렬 글이 없어요",
                                    "author": "s1", "tags": "", "section": "request"})

    result = client.portal.call(rag.answer, "위상 정렬이 뭐야?")

    assert result["enough_evidence"] is False
    assert result["sources"] == []
    assert calls["chat"] == []                                   # LLM 안 부름


# ---------------- API ----------------

def test_ask_api_ok(client, calls):
    add_chunk("p1", "페이지 폴트", 0, "내용", [1.0, 0.0])
    res = client.post("/api/rag/ask", json={"question": "페이지 폴트가 뭐야"})
    assert res.status_code == 200
    body = res.json()
    assert body["enough_evidence"] is True
    assert body["sources"][0]["id"] == "p1"


@pytest.mark.parametrize("question", ["", "   ", "가" * 501])
def test_ask_api_rejects_bad_question(client, calls, question):
    res = client.post("/api/rag/ask", json={"question": question})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_INPUT"


def test_ask_api_llm_error(client, calls, monkeypatch):
    add_chunk("p1", "페이지 폴트", 0, "내용", [1.0, 0.0])

    def broken_chat(messages, tools=None, json_mode=False):
        raise LLMError("quota exceeded")

    monkeypatch.setattr(llm, "chat", broken_chat)
    res = client.post("/api/rag/ask", json={"question": "페이지 폴트가 뭐야"})
    assert res.status_code == 502
    assert res.json()["error"]["code"] == "LLM_ERROR"
