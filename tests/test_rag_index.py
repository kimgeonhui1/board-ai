# rag.index_post / app 훅 테스트
# 실제 임베딩 API는 부르지 않는다: llm.embed를 가짜 함수로 바꿔 끼운다 (monkeypatch)
# 실행: .venv\Scripts\python -m pytest tests/test_rag_index.py -v

import os

import pytest
from bson import ObjectId
from pymongo import MongoClient

import db
import llm
import rag


def make_post(client, **overrides):
    payload = {"title": "제목", "body": "본문", "author": "s1", "tags": "OS, 스레드", "section": "os"}
    payload.update(overrides)
    return client.post("/api/posts", json=payload)


def chunk_docs(post_id):
    # 테스트 DB의 chunks 컬렉션에서 이 글의 조각들을 꺼낸다
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        return list(c["board_ai_test"].chunks.find({"post_id": post_id}))


@pytest.fixture(autouse=True)
def fake_embed(monkeypatch):
    # 글자 수를 벡터처럼 돌려주는 가짜 embed. 문장 수만큼 벡터를 같은 순서로 돌려준다.
    monkeypatch.setattr(llm, "embed", lambda texts: [[float(len(t)), 1.0] for t in texts])


def test_index_post_replaces_old_chunks(client):
    pid = make_post(client, body="가" * 1200).json()["id"]        # 1200자 -> 여러 조각
    post = client.portal.call(db.get_db().posts.find_one, {"_id": ObjectId(pid)})

    first = client.portal.call(rag.index_post, post)
    second = client.portal.call(rag.index_post, post)              # 같은 글을 한 번 더

    docs = chunk_docs(pid)
    assert first == second == len(docs) >= 3                       # 두 번 해도 중복 없이 같은 수
    assert sorted(d["chunk_index"] for d in docs) == list(range(len(docs)))
    assert all(d["post_title"] == "제목" and len(d["embedding"]) == 2 for d in docs)


def test_new_post_is_indexed(client):
    pid = make_post(client).json()["id"]
    assert len(chunk_docs(pid)) == 1                                # 글 저장 훅이 인덱싱함


def test_comment_reindexes_post(client):
    pid = make_post(client).json()["id"]
    client.post(f"/api/posts/{pid}/comments", json={"body": "고유한댓글내용", "author": "u"})
    assert any("고유한댓글내용" in d["text"] for d in chunk_docs(pid))


def test_index_failure_keeps_post(client, monkeypatch):
    def broken_embed(texts):
        raise llm.LLMError("임베딩 실패")
    monkeypatch.setattr(llm, "embed", broken_embed)

    r = make_post(client)
    assert r.status_code == 201                                     # 인덱싱이 실패해도 글은 저장됨
    assert client.get(f"/api/posts/{r.json()['id']}").status_code == 200
