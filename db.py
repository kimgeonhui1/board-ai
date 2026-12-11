# DB 연결

from pymongo import AsyncMongoClient
import os
from datetime import datetime
from bson import ObjectId

# 캐시
_cache = None

# .env값으로 AsyncMongoClient 만들고 DB return
def get_db():
    global _cache

    # 환경변수 읽기
    # os.getenv("MONGO_URI")  # .env에 있으면 그 값을, 없으면 None
    url = os.getenv("MONGO_URI", "mongodb://localhost:27017")     # 두번째 인자는 없을 때 쓸 기본 값

    # 연결 -> 새 연결만 연결. 이미 연결되어있는건 새로 연결 X
    # 캐시가 없으면 get_db()를 부를때마다 AsyncMongoClient(url)가 새 연결을 만들어서 연결이 하나씩 늘어남
    # 그렇기에 연결은 처음 한번만 만들고 재사용해야함 -> 캐시 필요
    if _cache is None:
        _cache = AsyncMongoClient(url)

    # DB 꺼내기
    # DB 이름을 env에서 읽음(이름을 하드코딩하지 않음) -> 테스트는 MONGO_DB=board_ai_test로 바꿔 실제 데이터를 안 건드리게 하기 위함
    db = _cache[os.getenv("MONGO_DB", "board_ai")]

    return db


# 현재 시각을 "2026-12-11T14:30:00" 형식 문자열로 return
# 게시글·댓글의 created_at에 사용 
def now_iso():
    return datetime.now().isoformat(timespec="seconds") # timespec="seconds"를 빼면 14:30:00.123456처럼 마이크로초까지 붙음


# URL로 받은 문자열 id를 MongoDB의 ObjectId로 바꿈
# 형식이 맞지 않는다면, None을 반환하여 라우트가 404를 응답하게 함
def to_object_id(id):

    # 올바른 문자열이면 ObjectId 타입을 return
    # MongoDB에 저장된 _id는 문자열이 아닌, ObjectId타입이기에 return할때는 ObjectId(id)로 return
    if ObjectId.is_valid(id):
        return ObjectId(id) 
    
    # 올바르지 않은 문자열이면 None을 return
    return None


# MongoDB 문서를 API 응답용 dictionary로 바꿈(ObjectId는 JSON으로 바로 보낼 수 없기에 문자열 id로 변환해야 함)
# with_body = False면 목록용으로 본문과 댓글을 빼고 댓글 수만 넣음
# with_body = True면 상세용으로 _id가 사라지고 "id": "6758..."(문자열)가 생김. 나머진 그대로
def serialize_post(doc, with_body = True):
    # 복사본 만들기 (원본 doc를 고치면 호출한 쪽의 데이터도 바뀌기 때문)
    copy_doc = dict(doc)

    # 문자열 id로 변환
    post_id = copy_doc.pop("_id")        # 기존 _id필드에 있는걸 제거 및 id에 저장 
    copy_doc["id"] = str(post_id)        # 문자열으로 변환 하여 "id"에 넣기

    # with_body = False 일 때는 body와 comments 를 빼고 개수를 넣는 if를 사용
    if with_body == False:
        # body 빼기
        post_body = copy_doc.pop("body", None)

        # comments 빼기
        # 두번째 인자는 키가 없을 때 사용할 기본 값(default 값) -> 댓글이 없는 글도 안죽게
        post_comments = copy_doc.pop("comments", [])

        # 댓글 개수 넣기
        copy_doc["comment_count"] = len(post_comments)     

    return copy_doc



# 사용자가 입력한 태그를 리스트로 정리
# "Rag,  , rag, embedding" -> ["RAG", "embedding"] (공백, 빈값, 대소문자만 다른 중복 제거)
# raw(인자)가 None이 들어오면 len(None)에서 죽음(89번째 줄) -> app.py에서 data.get("tags", [])처럼 기본 값을 줘서 넘김으로 해결할 예정
def normalize_tags(raw):
    already_seen = set()    # 이미 있는거를 넣어둘 거
    result_list = []        # 결과를 담을 리스트    

    # 인자로 받은 raw가 문자열이면 split(",")로 쪼개 리스트로 사용, 리스트면 그대로 사용
    if isinstance(raw, str):
        raw = raw.split(",")

    for x in range(len(raw)):
        # 공백 제거
        delete_gap_raw = raw[x].strip()
        
        # 빈 값 제거 ("   "같은건 strip하면 "" 이 됨)
        if delete_gap_raw == "": continue

        # 다 소문자로 변경 -> 대/소문자 구분 없애기 위함
        small_letter = delete_gap_raw.lower()

        if small_letter not in already_seen:
            already_seen.add(small_letter)
            result_list.append(delete_gap_raw)
        else:
            continue
    
    return result_list

SECTIONS = {
    "cs": "CS 기초",
    "algo": "알고리즘/자료구조",
    "malloc": "Malloc Lab",
    "network": "네트워크",
    "os": "OS",
    "pintos": "PintOS",
    "ai": "AI",
    "db": "DB",
    "common": "프로젝트 공통",
    "request": "다뤄주세요" 
}