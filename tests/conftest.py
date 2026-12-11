import os
import sys

# app/db를 import하기 전에 테스트 DB로 바꿔 실제 board_ai 데이터를 건드리지 않게 함
# (load_dotenv는 이미 있는 환경 변수를 덮어쓰지 않음)
os.environ["MONGO_DB"] = "board_ai_test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient

from app import app
from db import get_db

COLLECTIONS = ["posts", "chunks", "tool_logs", "agent_logs"]


@pytest.fixture
def client():
    db = get_db()
    assert db.name == "board_ai_test"  # 실수로 실제 DB를 지우지 않게 확인
    for name in COLLECTIONS:
        db.drop_collection(name)
    return TestClient(app)
