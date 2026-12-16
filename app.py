from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv   
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import rag
from llm import LLMError
from tools import run_tool
import agent

# 앱 만들기
app = FastAPI()

# .env 파일 읽기
# .env: DB 주소·API 키처럼 비밀이거나 환경마다 다른 값을 코드 밖에 두는 파일 (git에 안 올라감)
# load_dotenv()가 읽어서 os.getenv()로 꺼낼 수 있게 함. db 함수가 쓰기 전에 실행해야 함
load_dotenv() 

from db import get_db, now_iso, to_object_id, serialize_post, normalize_tags, SECTIONS     # db 함수 및 섹션 가져오기

# 오류 헬퍼 함수
# 오류 응답을 {"error": {"code", "message"}}모양으로 만들어 클라이언트에 돌려줌
# 프론트는 code로 오류 종류를 구분하고 message를 사용자에게 보여줌
def error(code, message, status):
    return JSONResponse(status_code = status, content = {"error" : {"code" : code, "message" : message}})

# 422 -> 400으로 바꾸는 Handler
# FastAPI는 입력 검증 실패 시 기본으로 422 + {"detail": ...}를 돌려줌
# 프로젝트 규칙(입력 오류 = 400, error 형식)에 맞추려고 가로채서 400으로 바꿈
@app.exception_handler(RequestValidationError)  # FastAPI가 검증을 실패하면 아래 함수(on_invalid_input)를 실행
def on_invalid_input(request, exc):
    return error("INVALID_INPUT", "입력 값이 올바르지 않습니다", 400)


# Hook 자리
# Hook: 어떤 일이 일어났을 때 끼워 넣을 수 있게 비워 둔 자리
# 글/댓글 저장 직후 RAG 재인덱싱
async def on_post_changed(post):
    try:
        await rag.index_post(post)
    except LLMError as e:
        print("인덱싱 실패:", e)



# 목록 API
@app.get("/api/posts")
async def get_post_list(section: str | None = None):

    # 해당 섹션이 존재하지 않는다면 error 발생
    if section is not None and section not in SECTIONS: return error("INVALID_INPUT", "해당 섹션이 존재하지 않습니다", 400)

    # 전체 글을 최신순(created_at 내림차순)으로 조회. section이 있으면 해당 섹션에 해당하는 글만 가져옴
    query = {}
    if section is not None:
        query = {"section": section}
    posts = get_db().posts.find(query).sort([("created_at", -1), ("_id", -1)])

    # 각 글을 API 응답 형식으로 변환. 목록용이라 본문·댓글은 빼고 댓글 수만 넣음
    post_list = []
    async for post in posts:
        post_list.append(serialize_post(post, with_body=False))

    return post_list

# 상세 조회 함수
@app.get("/api/posts/{post_id}")
async def get_post_detail(post_id):
    # 1. post_id를 to_object_id로 변환. None이면 404 error 반환
    changed_id = to_object_id(post_id)
    if changed_id == None: return(error("NOT_FOUND", "id 형식이 맞지 않습니다", 404))
    
    # 2. get_db().posts.find_one({"_id": 변환한 id})로 글 하나 조회. None이면 404 error 반환
    check_post = await get_db().posts.find_one({"_id" : changed_id})
    if check_post == None: return(error("NOT_FOUND", "게시글을 찾을 수 없습니다", 404))

    # 3. serialize_post(글)을 return
    return serialize_post(check_post)

# 게시글 작성에 사용할 class
class PostIn(BaseModel):
    title : str
    body : str
    author : str = ""
    tags : list[str] | str | None = None
    section : str

# 게시글 작성 함수
@app.post("/api/posts", status_code = 201)
async def create_post(data:PostIn):
    # 앞뒤 공백 제거한 값으로 검사·저장
    title = data.title.strip()
    body = data.body.strip()
    author = data.author.strip() or "anonymous"   # 비었으면 "익명"
    section = data.section.strip()

    # 입력 검증: 빈 값·길이 초과면 400
    if not title or not body:       
        return error("INVALID_INPUT", "제목과 본문을 작성하세요", 400)
    if section not in SECTIONS:
        return error("INVALID_INPUT", "섹션이 올바르지 않습니다", 400)
    if len(title) > 200:
        return error("INVALID_INPUT", "제목은 200자 이하로 작성하세요", 400)
    if len(body) > 5000:
        return error("INVALID_INPUT", "본문은 5000자 이하로 작성하세요", 400)
    if len(author) > 50:
        return error("INVALID_INPUT", "작성자명은 50자 이하로 작성하세요", 400)

    # 게시 글 생성
    post = {"title": title, "body": body, "author" : author,  
    "tags":normalize_tags(data.tags or []), "comments": [], "created_at" : now_iso(), "section" : section}
     
    # 생성한 게시 글을 db에 넣기
    await get_db().posts.insert_one(post)

    # 저장 후 훅 호출 (Day 2부터 RAG 인덱싱이 여기서 일어남)
    await on_post_changed(post)

    # MongoDB 문서를 API 응답용 dictionary 바꾸고 return
    return serialize_post(post)

# 댓글에서 사용할 class
class CommentIn(BaseModel):
    body : str
    author : str = ""
    
# 댓글 작성 함수
@app.post("/api/posts/{post_id}/comments", status_code=201)
async def create_comment(post_id, data: CommentIn):
    changed_id = to_object_id(post_id)
    if changed_id == None: return(error("NOT_FOUND", "id 형식이 맞지 않습니다", 404))
    
    body = data.body.strip()
    author = data.author.strip() or "anonymous"   # 비었으면 "익명"

    if not body:       
        return error("INVALID_INPUT", "댓글을 작성하세요", 400)
    if len(body) > 2000:
        return error("INVALID_INPUT", "댓글이 너무 깁니다. 2000자 이하로 작성하세요", 400)
    if len(author) > 50:
        return error("INVALID_INPUT", "작성자명이 너무 깁니다. 50자 이하로 작성하세요", 400)
    
    comment = {"body": body, "author" : author, "created_at" : now_iso()}

    # db에 댓글 추가
    result = await get_db().posts.update_one({"_id": changed_id}, {"$push": {"comments": comment}})

    # 글이 없으면 404 error
    if result.matched_count == 0: return error("NOT_FOUND","게시글을 찾을 수 없습니다", 404)

    # 댓글을 쓴 게시글 가져오기
    post = await get_db().posts.find_one({"_id": changed_id})

    # 저장 후 훅 호출 (Day 2부터 RAG 인덱싱이 여기서 일어남)
    await on_post_changed(post)

    # MongoDB 문서를 API 응답용 dictionary 바꾸고 return
    return serialize_post(post)

# 섹션 목록과 섹션별 글 수를 돌려주는 함수
@app.get("/api/sections")
async def get_sections():
    section_info = []

    for id, name in SECTIONS.items():
        count = await get_db().posts.count_documents({"section":id})
        post_info = {"id":id, "name":name, "count":count}
        section_info.append(post_info)

    return section_info

# ---------------------------------------------------------------------
# Task 8: RAG 질문 API  POST /api/rag/ask
#
# 요청: {"question": "페이지 폴트가 뭐야"}
# 응답: rag.answer(question)이 돌려준 dict 그대로 (200)
#
# 규칙
#   - 앞뒤 공백 제거 후 빈 질문이면 400 INVALID_INPUT
#   - 500자 넘으면 400 INVALID_INPUT
#   - LLMError가 나면 502 LLM_ERROR (502 = 바깥 서비스(Gemini) 쪽 문제라는 뜻)
#
# 힌트
#   - 요청 body 받기: PostIn, CommentIn처럼 BaseModel class 하나 만들기
#   - 검증·에러 응답: create_post와 같은 모양 (error 헬퍼)
#   - LLMError 잡기: on_post_changed의 try/except 참고
#   - 에러 원문(e)에는 키·쿼터 정보가 섞일 수 있다 -> 사용자 메시지엔 넣지 말고 print로 서버 로그에만
# ---------------------------------------------------------------------

class AskIn(BaseModel):
    question : str

@app.post("/api/rag/ask")
async def rag_question(data : AskIn):
    # 앞뒤 공백 제거한 값으로 검사·저장
    question = data.question.strip()

    # 입력 검증: 질문이 있어야 하고, 500자 이하여야함
    if not question:       
        return error("INVALID_INPUT", "질문을 작성하세요", 400)
    if len(question) > 500:
        return error("INVALID_INPUT", "질문은 500자 이하로 작성하세요", 400)


    try:
        return await rag.answer(question)       # 방금 만든 함수
    except LLMError as e:
        print(e)                               # 서버 로그에만 원문
        return error("LLM_ERROR", "AI 응답을 받지 못했습니다", 502)   # 상태 코드

# 글 + 댓글 AI 요약 (상세 화면 "AI 요약" 버튼)
# MCP·agent와 같은 summarize_thread tool을 run_tool로 부른다 -> 검증·로그(tool_logs, source="api")가 한 곳에서 처리됨
@app.post("/api/posts/{post_id}/summarize")
async def summarize_post(post_id):
    result = await run_tool("summarize_thread", {"post_id": post_id}, source="api")
    if result["ok"]:
        return result["data"]

    code = result["error"]["code"]
    # id 형식이 틀린 것도 상세 조회 API처럼 "글 없음"으로 본다
    if code in ("NOT_FOUND", "INVALID_INPUT"):
        return error("NOT_FOUND", "게시글을 찾을 수 없습니다", 404)
    # LLM 오류 원문에는 키·쿼터 정보가 섞일 수 있어 화면엔 고정 문구만
    print("요약 실패:", result["error"])
    return error("LLM_ERROR", "AI 요약을 받지 못했습니다", 502)

# Agent 실행 (AI 도우미 질문, 글쓰기 화면 "AI로 점검")
# message만 오면 분류부터, draft가 오면 중복 점검으로 고정
class DraftIn(BaseModel):
    title: str = ""
    body: str = ""
    tags: str = ""

class AgentIn(BaseModel):
    message: str = ""
    draft: DraftIn | None = None

@app.post("/api/agent/run")
async def agent_run(data: AgentIn):
    message = data.message.strip()
    draft = None
    if data.draft is not None:
        draft = {"title": data.draft.title.strip(), "body": data.draft.body.strip(), "tags": data.draft.tags.strip()}
        if not (draft["title"] or draft["body"]):
            draft = None   # 빈 초안은 없는 것으로

    if not message and draft is None:
        return error("INVALID_INPUT", "요청이나 초안을 입력하세요", 400)
    if len(message) > 500:
        return error("INVALID_INPUT", "요청은 500자 이하로 작성하세요", 400)
    if draft and (len(draft["title"]) > 200 or len(draft["body"]) > 5000 or len(draft["tags"]) > 500):
        return error("INVALID_INPUT", "제목은 200자, 본문은 5000자, 태그는 500자 이하로 작성하세요", 400)
    if not message:
        message = "이 글을 올려도 될까요?"

    try:
        return await agent.run_agent(message, draft)
    except LLMError as e:
        print("agent 실패:", e)                # 원문은 서버 로그에만
        return error("LLM_ERROR", "AI 응답을 받지 못했습니다", 502)

# 정적 파일 연결
app.mount("/", StaticFiles(directory = "static", html = True), name = "static")
