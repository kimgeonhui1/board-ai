# rag.py의 post_to_document, split_chunks 테스트 (DB, API 안 씀)
# 실행: .venv\Scripts\python -m pytest tests/test_rag_chunk.py -v

import pytest

from rag import post_to_document, split_chunks


def test_document_has_all_fields():
    doc = post_to_document({"title": "T", "body": "B", "tags": ["a", "b"],
                            "comments": [{"author": "u", "body": "C"}]})
    assert doc == "제목: T\n태그: a, b\n본문: B\n댓글:\n- u: C"


def test_document_without_comments():
    assert "댓글" not in post_to_document({"title": "T", "body": "B", "tags": [], "comments": []})


def test_short_text_is_one_chunk():
    assert split_chunks("abc", size=10, overlap=2) == ["abc"]


def test_empty_text():
    assert split_chunks("", size=10, overlap=2) == []


def test_chunks_overlap_and_cover_end():
    text = "".join(str(i % 10) for i in range(25))     # "0123456789012345678901234"
    chunks = split_chunks(text, size=10, overlap=3)
    assert all(len(c) <= 10 for c in chunks)            # 조각은 10글자 이하
    assert chunks[0][-3:] == chunks[1][:3]              # 이웃 조각이 3글자 겹침
    assert chunks[-1].endswith(text[-1]) and text.endswith(chunks[-1])   # 마지막 조각이 끝까지


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        split_chunks("abcdef", size=3, overlap=3)
