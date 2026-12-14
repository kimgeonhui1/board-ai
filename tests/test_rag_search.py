# rag.cosine_top_k, rag.has_enough_evidence 테스트 (DB, API 안 씀)
# 실행: .venv\Scripts\python -m pytest tests/test_rag_search.py -v

import numpy as np
import pytest

from rag import cosine_top_k, has_enough_evidence


def test_top_k_order():
    m = np.array([[1, 0], [0, 1], [1, 1]], dtype=float)
    res = cosine_top_k([1, 0], m, k=2)
    assert [i for i, _ in res] == [0, 2]                  # 같은 방향(0번) > 45도(2번) > 수직(1번)
    assert res[0][1] == pytest.approx(1.0) and res[1][1] == pytest.approx(0.7071, abs=1e-3)


def test_top_k_more_than_rows():
    assert len(cosine_top_k([1, 0], np.array([[1, 0]], dtype=float), k=5)) == 1


def test_top_k_empty_matrix():
    assert cosine_top_k([1, 0], np.empty((0, 2)), k=3) == []


def test_zero_vector_scores_zero():
    assert cosine_top_k([1, 0], np.array([[0, 0]], dtype=float), k=1) == [(0, 0.0)]


def test_scores_are_python_float():
    res = cosine_top_k([1, 0], np.array([[1, 0]], dtype=float), k=1)
    assert type(res[0][0]) is int and type(res[0][1]) is float


def test_evidence_threshold():
    assert has_enough_evidence([{"score": 0.31}], 0.3) is True
    assert has_enough_evidence([{"score": 0.29}], 0.3) is False
    assert has_enough_evidence([], 0.3) is False
    assert has_enough_evidence([{"score": 0.1}, {"score": 0.5}], 0.3) is True   # 순서 상관없이 최고 점수
