def make_post(client, **overrides):
    payload = {"title": "제목", "body": "본문", "author": "s1", "tags": "OS, 스레드", "section": "os"}
    payload.update(overrides)
    return client.post("/api/posts", json=payload)


def test_create_and_get_post(client):
    r = make_post(client)
    assert r.status_code == 201
    pid = r.json()["id"]
    got = client.get(f"/api/posts/{pid}").json()
    assert got["title"] == "제목" and got["tags"] == ["OS", "스레드"] and got["comments"] == []
    assert got["created_at"]


def test_create_strips_and_defaults(client):
    r = make_post(client, title="  제목  ", author="   ", tags=None)
    assert r.status_code == 201
    post = r.json()
    assert post["title"] == "제목" and post["author"] == "anonymous" and post["tags"] == []


def test_list_posts_newest_first_without_body(client):
    make_post(client, title="첫 글")
    make_post(client, title="둘째 글")
    items = client.get("/api/posts").json()
    assert [p["title"] for p in items] == ["둘째 글", "첫 글"]
    assert "body" not in items[0] and "comments" not in items[0]
    assert items[0]["comment_count"] == 0


def test_add_comment(client):
    pid = make_post(client).json()["id"]
    r = client.post(f"/api/posts/{pid}/comments", json={"author": "s2", "body": " 댓글 "})
    assert r.status_code == 201
    comments = client.get(f"/api/posts/{pid}").json()["comments"]
    assert len(comments) == 1 and comments[0]["body"] == "댓글" and comments[0]["created_at"]
    assert client.get("/api/posts").json()[0]["comment_count"] == 1


def test_invalid_object_id_is_404(client):
    assert client.get("/api/posts/abc").status_code == 404
    assert client.post("/api/posts/abc/comments", json={"author": "a", "body": "b"}).status_code == 404


def test_missing_post_is_404(client):
    missing = "6758a1b2c3d4e5f6a7b8c9d0"
    r = client.get(f"/api/posts/{missing}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    assert client.post(f"/api/posts/{missing}/comments", json={"body": "b"}).status_code == 404


def test_blank_title_is_400(client):
    r = make_post(client, title="   ")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_missing_field_is_400_not_422(client):
    r = client.post("/api/posts", json={"body": "x"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_length_limits(client):
    assert make_post(client, title="t" * 201).status_code == 400
    assert make_post(client, body="b" * 5001).status_code == 400
    assert make_post(client, author="a" * 51).status_code == 400
    pid = make_post(client).json()["id"]
    assert client.post(f"/api/posts/{pid}/comments", json={"body": "c" * 2001}).status_code == 400
    assert client.post(f"/api/posts/{pid}/comments", json={"body": "   "}).status_code == 400


SECTION_IDS = ["cs", "algo", "malloc", "network", "os", "pintos", "ai", "db", "common", "request"]


def test_section_saved_and_returned(client):
    pid = make_post(client, section="request").json()["id"]
    assert client.get(f"/api/posts/{pid}").json()["section"] == "request"
    assert client.get("/api/posts").json()[0]["section"] == "request"


def test_section_required(client):
    r = client.post("/api/posts", json={"title": "제목", "body": "본문"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_unknown_section_is_400(client):
    r = make_post(client, section="kubernetes")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_list_filter_by_section(client):
    make_post(client, title="OS 글", section="os")
    make_post(client, title="요청 글", section="request")
    items = client.get("/api/posts?section=request").json()
    assert [p["title"] for p in items] == ["요청 글"]
    assert len(client.get("/api/posts").json()) == 2


def test_list_filter_unknown_section_is_400(client):
    r = client.get("/api/posts?section=nope")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_INPUT"


def test_sections_with_counts(client):
    make_post(client, section="os")
    make_post(client, section="os")
    make_post(client, section="ai")
    sections = client.get("/api/sections").json()
    assert [s["id"] for s in sections] == SECTION_IDS
    assert all(s["name"] for s in sections)
    counts = {s["id"]: s["count"] for s in sections}
    assert counts["os"] == 2 and counts["ai"] == 1 and counts["db"] == 0


def test_sections_constant_matches_seed_checker():
    from db import SECTIONS
    assert list(SECTIONS) == SECTION_IDS


def test_normalize_tags():
    from db import normalize_tags
    assert normalize_tags(" RAG, ,rag ,embedding") == ["RAG", "embedding"]
    assert normalize_tags(["a", "A", " "]) == ["a"]
