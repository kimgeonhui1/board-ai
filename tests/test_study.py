# Task 10b 테스트: study.build_path(위상 정렬) + study_path tool
# 실행: .venv\Scripts\python -m pytest tests/test_study.py -v

import os

import pytest
from pymongo import MongoClient

from study import build_path
from tools import run_tool


# ---------------- build_path ----------------

def test_prereq_comes_first():
    assert build_path(["C"], {"C": ["B"], "B": ["A"], "A": []}) == ["A", "B", "C"]


def test_shared_prereq_once():
    assert build_path(["C", "D"], {"C": ["A"], "D": ["A"], "A": []}) == ["A", "C", "D"]


def test_unrelated_keywords_left_out():
    assert build_path(["B"], {"B": ["A"], "A": [], "Z": []}) == ["A", "B"]


def test_same_level_sorted_by_name():
    assert build_path(["C"], {"C": ["B", "A"], "A": [], "B": []}) == ["A", "B", "C"]


def test_diamond():
    # D는 B, C 둘 다 필요. B, C는 A가 필요 -> A가 맨 앞, D가 맨 뒤
    prereqs = {"D": ["B", "C"], "B": ["A"], "C": ["A"], "A": []}
    assert build_path(["D"], prereqs) == ["A", "B", "C", "D"]


def test_target_that_is_prereq_of_other_target():
    # B를 targets에 같이 줘도 순서는 선행 규칙대로
    assert build_path(["B", "A"], {"B": ["A"], "A": []}) == ["A", "B"]


def test_cycle_raises():
    with pytest.raises(ValueError):
        build_path(["A"], {"A": ["B"], "B": ["A"]})


def test_unknown_keyword_raises():
    with pytest.raises(KeyError):
        build_path(["없음"], {"A": []})


def test_unknown_prereq_raises():
    with pytest.raises(KeyError):
        build_path(["A"], {"A": ["유령"]})


# ---------------- study_path tool ----------------

def add_post(keyword, prereqs, section="os"):
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        doc = {"title": f"{keyword} 글", "body": "b", "author": "t", "section": section, "keyword": keyword,
               "prereqs": prereqs, "tags": [], "comments": [], "created_at": "2026-12-01T09:00:00"}
        return str(c["board_ai_test"].posts.insert_one(doc).inserted_id)


def add_request_post():
    # 다뤄주세요 글: keyword, prereqs가 없다
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as c:
        c["board_ai_test"].posts.insert_one({"title": "요청", "body": "b", "author": "t", "section": "request",
                                             "tags": [], "comments": [], "created_at": "2026-12-01T09:00:00"})


def call(client, args):
    return client.portal.call(run_tool, "study_path", args)


def test_study_path_tool(client):
    ids = {k: add_post(k, p) for k, p in [("메모리 구조", []), ("가상 메모리", ["메모리 구조"]),
                                          ("페이지 폴트", ["가상 메모리"])]}
    add_request_post()

    result = call(client, {"keywords": [" 페이지 폴트 "]})

    assert result["ok"] is True
    assert result["data"] == [
        {"id": ids["메모리 구조"], "title": "메모리 구조 글", "keyword": "메모리 구조", "section": "os"},
        {"id": ids["가상 메모리"], "title": "가상 메모리 글", "keyword": "가상 메모리", "section": "os"},
        {"id": ids["페이지 폴트"], "title": "페이지 폴트 글", "keyword": "페이지 폴트", "section": "os"},
    ]


def test_study_path_tool_not_found(client):
    add_post("메모리 구조", [])
    result = call(client, {"keywords": ["없는 개념"]})
    assert result["error"]["code"] == "NOT_FOUND"
    assert "없는 개념" in result["error"]["message"]


@pytest.mark.parametrize("bad", [
    {},                                  # 없음
    {"keywords": "페이지 폴트"},          # 리스트 아님
    {"keywords": []},                    # 빈 리스트
    {"keywords": ["a", "b", "c", "d", "e", "f"]},   # 5개 초과
    {"keywords": ["a", 3]},              # 문자열 아닌 원소
    {"keywords": ["a", "  "]},           # 빈 문자열 원소
])
def test_study_path_tool_bad_input(client, bad):
    assert call(client, bad)["error"]["code"] == "INVALID_INPUT"
