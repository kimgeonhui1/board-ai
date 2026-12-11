import os
import sys

# app/db를 import하기 전에 테스트 DB로 바꿔 실제 board_ai 데이터를 건드리지 않게 함
# (load_dotenv는 이미 있는 환경 변수를 덮어쓰지 않음)
os.environ["MONGO_DB"] = "board_ai_test"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

import db
from app import app

COLLECTIONS = ["posts", "chunks", "tool_logs", "agent_logs"]


@pytest.fixture
def client():
    # 컬렉션 정리는 동기 클라이언트로 한다 (테스트 준비 단계라 이벤트 루프가 없음)
    with MongoClient(os.getenv("MONGO_URI", "mongodb://localhost:27017")) as sync_client:
        test_db = sync_client[os.environ["MONGO_DB"]]
        assert test_db.name == "board_ai_test"  # 실수로 실제 DB를 지우지 않게 확인
        for name in COLLECTIONS:
            test_db.drop_collection(name)

    # AsyncMongoClient는 처음 만든 이벤트 루프에 묶인다.
    # with TestClient(...)는 테스트 하나 동안 루프 하나를 유지하므로, 테스트마다 캐시를 비워
    # 그 루프 안에서 새 클라이언트가 만들어지게 하고, 끝나면 같은 루프에서 닫는다.
    db._cache = None
    with TestClient(app) as c:
        yield c
        if db._cache is not None:
            c.portal.call(db._cache.close)
    db._cache = None
