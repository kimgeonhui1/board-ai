# =====================================================================
# RAG : AI가 답하기 전에 먼저 찾아 보고(웹 검색, 파일 검색 등)(우리로 치면 우리 게시판 검색), 그 내용을 근거로 답하게 하는 방식
# RAG : Retrieval-Augmented Generation : 검색해서 보강된 글을 생성한다 ? -> AI모델이 아는것만으로 답하지 않고, 찾는 자료를 덧붙여 답을 만듦
# Retrieval : 검색, (자료를) 찾아옴
# Augmented : 보강된, 덧붙여진
# Generation : 생성
# 게시글을 검색하기 좋은 조각(chunk)으로 나누고, 질문과 비슷한 조각을 찾아 답변 근거로 쓴다.
# =====================================================================

import asyncio          # llm 호출(동기)을 스레드로 넘겨 서버가 멈추지 않게
import numpy as np      # 벡터/행렬 계산 (cosine 유사도)
import llm               # llm.embed()로 부른다 (테스트가 llm.embed를 가짜로 바꿔 끼울 수 있게 모듈째 import)
from db import get_db, to_object_id, SECTIONS

CHUNK_SIZE = 500       # chunk 하나의 최대 글자 수
CHUNK_OVERLAP = 100    # 이웃 chunk끼리 겹치는 글자 수
TOP_K = 5              # 검색할 때 가져올 조각 수
MIN_SCORE = 0.65        # 최고 점수가 이보다 낮으면 "근거 없음"


# ---------------------------------------------------------------------
# post_to_document: 게시글 dict 하나를 검색용 문서(문자열) 하나로 만든다.
#
# post 예: {"title": "T", "body": "B", "tags": ["a", "b"],
#           "comments": [{"author": "u", "body": "C"}]}
#
# 결과 형식 (줄바꿈은 "\n"):
#   제목: T
#   태그: a, b
#   본문: B
#   댓글:
#   - u: C
#
# 댓글이 하나도 없으면 "댓글:" 줄과 그 아래는 통째로 뺀다.
# ---------------------------------------------------------------------
def post_to_document(post: dict) -> str:
    document_list = []

    document_list.append(f"제목: {post['title']}")
    tags = ", ".join(post["tags"])        # ["a", "b"]  ->  "a, b"
    document_list.append(f"태그: {tags}")  # "태그: a, b"
    document_list.append(f"본문: {post['body']}")   
    if post["comments"]:
        document_list.append("댓글:")
        for c in post["comments"]:
            document_list.append(f"- {c['author']}: {c['body']}") 
    
    return "\n".join(document_list)


# ---------------------------------------------------------------------
# split_chunks: 긴 문자열을 size 글자 이하 조각들로 자른다. 이웃 조각은 overlap 글자만큼 겹친다.
#
# 규칙
#   - 빈 문자열이면 []
#   - len(text) <= size 면 [text]  (자를 필요 없음)
#   - overlap >= size 면 ValueError  (앞으로 못 나아가서 무한 반복이 됨)
#   - 모든 조각 길이 <= size
#   - 조각 i의 끝 overlap 글자 == 조각 i+1의 앞 overlap 글자
#   - 마지막 조각은 text의 끝까지 포함
# ---------------------------------------------------------------------
def split_chunks(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if overlap >= size: raise ValueError("overlap은 size보다 작아야 합니다")
    
    if not text: return []
    
    if len(text) <= size : return [text]
    
    chunks = []

    start = 0

    while True:
        chunks.append(text[start : start + size])
        if start + size >= len(text):
            break
        start += size - overlap
    
    return chunks


# ---------------------------------------------------------------------
# index_post: 게시글 하나를 chunk로 잘라 임베딩하고 chunks 컬렉션에 저장한다. 저장한 chunk 수를 돌려준다.
#
# 순서
#   1. 이 글의 예전 chunk를 지운다 (댓글이 달려 다시 인덱싱할 때 중복이 안 생기게)
#   2. post_to_document -> split_chunks 로 조각 리스트를 만든다
#   3. llm.embed(조각 리스트) 로 벡터 리스트를 받는다 (한 번에 묶어서 호출)
#   4. 조각마다 문서 하나씩 만들어 저장한다:
#        {"post_id": 글 id 문자열, "post_title": 제목, "chunk_index": 0부터 번호,
#         "text": 조각 글자, "embedding": 벡터}
#
# post는 DB에서 꺼낸 글 그대로라 id가 post["_id"] (ObjectId)에 있다. 저장할 때는 str()로 바꾼다.
# DB가 async라서 이 함수도 async. 부르는 쪽은 await index_post(post)
# ---------------------------------------------------------------------
async def index_post(post: dict) -> int:
    # 1. 이 글의 예전 조각을 지운다. 댓글이 달려 다시 인덱싱할 때 옛 조각과 새 조각이 섞이지 않게.
    #    chunks에는 post_id를 문자열로 저장하므로, ObjectId인 post["_id"]를 str()로 바꿔 찾는다.
    await get_db().chunks.delete_many({"post_id" : str(post["_id"])})

    # 2. 글 -> 문서 문자열 -> 500자 조각 리스트
    chunks = split_chunks(post_to_document(post))

    # 3. 조각 리스트를 한 번에 임베딩. 조각과 같은 순서로 벡터가 돌아온다.
    vectors = await asyncio.to_thread(llm.embed, chunks)

    # 4. 저장할 문서를 조각마다 하나씩 만든다.
    #    zip(chunks, vectors) : (조각1, 벡터1), (조각2, 벡터2) ... 짝지어 줌
    #    enumerate(...)       : 거기에 0, 1, 2 ... 번호를 붙여 줌 -> chunk_index
    doc_list  = []

    for i, (text, vec) in enumerate(zip(chunks, vectors)):
        doc_list.append({"post_id": str(post["_id"]), "post_title": post["title"], "chunk_index": i, "text": text, "embedding": vec}) 

    # 5. 저장. 빈 리스트를 insert_many에 넣으면 에러가 나서 있을 때만.
    if doc_list:
        await get_db().chunks.insert_many(doc_list)
    
    return len(doc_list)


# ---------------------------------------------------------------------
# index_all: 모든 글을 처음부터 다시 인덱싱한다. 총 chunk 수를 돌려준다. (seed.py 마지막에서 부름)
#
# 글마다 embed를 부르면 API 호출이 글 수만큼 생긴다.
# 그래서 전체 글의 조각을 먼저 다 모은 뒤 llm.embed를 한 번에 부른다.
# ---------------------------------------------------------------------
async def index_all() -> int:
    # 모든 글 꺼내기
    posts = await get_db().posts.find({}).to_list()

    # texts : embed에 보낼 조각 글자만 모은 리스트       ["제목: ...", "제목: ...", ...]
    # docs  : DB에 저장할 문서 리스트. 조각마다 하나.  [{"post_id", "post_title", "chunk_index", "text"}, ...]
    # 두 리스트는 같은 순서로 쌓인다: texts[k]는 docs[k]의 "text"와 같은 조각.
    texts = []
    docs = []

    # 글 하나씩 돌면서 조각으로 나누고, 조각마다 texts와 docs에 한 칸씩 추가
    for post in posts:
        chunks = split_chunks(post_to_document(post))
        for i, text in enumerate(chunks):
            texts.append(text)
            docs.append({"post_id": str(post["_id"]), "post_title": post["title"], "chunk_index": i, "text": text})

    # 모든 조각을 한 번에 임베딩
    vectors = await asyncio.to_thread(llm.embed, texts)

    # 벡터를 문서에 붙임. texts와 docs가 같은 순서이기에, k번째 벡터는 k번째 문서의 것을 의미함
    # zip(docs, vectors) : (문서0, 벡터0), (문서1, 벡터1) ... 
    for doc, vec in zip(docs, vectors):
        doc["embedding"] = vec

    # 예전 인덱스가 남아 중복되지 않게 chunks 컬렉션의 조각을 전부 삭제
    await get_db().chunks.delete_many({})

    if docs:
        # 새로 만든 조각 문서(글자 + 벡터)를 한꺼번에 저장
        await get_db().chunks.insert_many(docs)

    return len(docs)



# ---------------------------------------------------------------------
# cosine_top_k: query 벡터와 matrix의 각 행(조각 벡터)이 얼마나 비슷한지 cosine 유사도로 재고,
#               점수가 높은 순서로 상위 k개를 (행 번호, 점수) 리스트로 돌려준다.
#
# cosine 유사도란 ? 두 화살표(벡터)(여기선 query) 사이의 각도의 cos 값으로, 값이 작을수록 관련이 작고, 값이 클수록 관련이 높음
#
# query  : [0.1, -0.3, ...]          질문 벡터 하나
# matrix : np.array 2차원, shape (조각 수, 차원 수)   행 하나 = 조각 벡터 하나
# k      : 몇 개 가져올지
#
# 규칙
#   - 행이 k개보다 적으면 있는 만큼 전부
#   - matrix가 비었으면 []
#   - 길이가 0인 벡터(전부 0)와의 점수는 0.0   (0으로 나누기 방지)
#   - 점수는 float로 (np.float64 말고 파이썬 float)
# ---------------------------------------------------------------------
def cosine_top_k(query: list[float], matrix: np.ndarray, k: int) -> list[tuple[int, float]]:
    if len(matrix) == 0: return []

    q = np.array(query, dtype = float)
    m = np.array(matrix, dtype = float)

    dots = m @ q    # 내적
    norms = np.linalg.norm(m, axis = 1) * np.linalg.norm(q)
    # 길이가 0인 벡터면 0으로 나눔 -> nan 방지 + 점수 0
    scores = np.where(norms == 0, 0.0, dots/np.where(norms == 0, 1, norms))
    
    # 큰 순서대로 정렬
    order = np.argsort(-scores)[:k]

    return [(int(i), float(scores[i])) for i in order]



# ---------------------------------------------------------------------
# has_enough_evidence: 검색 결과가 답변 근거로 쓸 만한지 판정한다.
#
# results : [{"score": 0.82, ...}, {"score": 0.41, ...}]   (점수 높은 순이라는 보장은 없음)
# 비었거나, 가장 높은 점수가 threshold보다 낮으면 False  -> "게시판에 관련 글이 없어요"
# ---------------------------------------------------------------------
def has_enough_evidence(results: list[dict], threshold: float = MIN_SCORE) -> bool:
    if not results: return False

    tmp = 0

    for r in results:
        if tmp < r["score"] : tmp = r["score"]

    if tmp >= threshold:
        return True
    
    return False



# =====================================================================
# Task 8: 질문 -> 검색(retrieve) -> 근거로 답변(answer)
# 다 짜면: .venv\Scripts\python -m pytest tests/test_rag_answer.py -v
# =====================================================================

# 근거가 부족할 때 LLM을 부르지 않고 그대로 돌려줄 문장 (테스트가 이 이름을 씀)
NO_EVIDENCE_ANSWER = "관련 게시글이 부족해서 게시판 근거로 답하기 어렵습니다."

# LLM에게 주는 규칙 (system 메시지). 직접 써 보기. 들어가야 할 내용:
#   - 너는 이 게시판의 AI 도우미다
#   - 주어진 게시판 글에만 근거해서 한국어로 답해라
#   - 근거로 쓴 문장 끝에 [글 번호]를 붙여라
#   - 마크다운 기호 없이 평문으로 (화면이 글자를 그대로 보여 줌)
#   - 글로 답할 수 없는 부분은 지어내지 말고 없다고 말해라
SYSTEM_PROMPT = (
    "너는 '정글 공부 키워드 게시판'의 AI 도우미다.\n"
    "반드시 아래에 주어진 게시판 글에만 근거해서 한국어로 답해라.\n"
    "근거로 쓴 문장 끝에는 그 글의 번호를 [1], [2] 형식으로 붙여라.\n"
    "주어진 글로 답할 수 없는 부분은 지어내지 말고 '게시판에 없는 내용'이라고 말해라.\n"
    "마크다운 기호(**, #, -, 표)는 쓰지 말고 평문 문단으로 답해라."
)


# ---------------------------------------------------------------------
# retrieve: 질문과 가장 비슷한 "게시글"을 점수 높은 순으로 최대 k개 찾는다.
#
# 반환: [{"post_id": "p1", "title": "페이지 폴트", "score": 0.82, "text": "그 글에서 가장 비슷한 조각 내용"}, ...]
#
# 규칙
#   - chunks 컬렉션이 비었으면 []  (이때 llm.embed를 부르면 안 됨: API 낭비)
#   - 같은 글의 조각이 여러 개 뽑혀도 결과에는 그 글 1번만 (그 글의 최고 점수 조각으로)
#   - 점수 내림차순, 최대 k개
#
# 힌트
#   - 조각 전부 가져오기: index_all에서 posts 가져온 방식과 같다 (find + to_list)
#   - chunk 문서 모양: {"post_id", "post_title", "chunk_index", "text", "embedding"}
#   - 질문 벡터: llm.embed는 "문장 리스트 -> 벡터 리스트". 하나만 넣어도 리스트로 감싸고 꺼내야 함
#   - 조각 벡터들 -> np.array로 2차원 배열 (행 i = 조각 i)
#   - cosine_top_k(질문벡터, 배열, k)로 순위. 근데 k를 그대로 넘기면 문제가 생길 수 있다. 왜일까?
#   - 이미 넣은 글인지 기억하기: set()
# ---------------------------------------------------------------------
async def retrieve(question: str, k: int = TOP_K) -> list[dict]:
    # 조각 전부 가져오기
    docs = await get_db().chunks.find({}).to_list()

    # 다뤄주세요(request) 글은 "이 개념 글을 써 달라"는 요청이라 답의 근거가 될 수 없다.
    # chunk에는 섹션이 없어서, request 글 id를 posts에서 모아 그 글의 조각을 뺀다.
    requests = await get_db().posts.find({"section": "request"}, {"_id": 1}).to_list()
    request_ids = {str(p["_id"]) for p in requests}
    docs = [d for d in docs if d["post_id"] not in request_ids]

    if not docs: return []

    # 질문 -> 벡터
    query = (await asyncio.to_thread(llm.embed, [question]))[0]

    # 벡터 -> 2차원 배열
    matrix = np.array([d["embedding"] for d in docs])

    # 순위 + 점수 계산
    ranked = cosine_top_k(query, matrix, len(docs))

    results = []
    seen = set()

    for i, score in ranked:
        d = docs[i]
        if d["post_id"] in seen:
            continue                 # 이미 넣은 글 -> 다음 조각으로
        seen.add(d["post_id"])
        results.append({"post_id": d["post_id"], "title": d["post_title"], "score": score, "text": d["text"]})
        if len(results) == k:
            break      
        

    return results


# ---------------------------------------------------------------------
# answer: 질문에 게시판 근거로 답한다.
#
# 반환: {"answer": "답변 문장", "sources": [{"id", "title", "score"}], "enough_evidence": True/False}
#
# 규칙
#   - MIN_SCORE 미만인 글은 근거로도, 참고 글로도 쓰지 않는다 (관련 없는 글 내밀지 않기)
#   - 근거 부족이면 LLM을 부르지 않고 answer = NO_EVIDENCE_ANSWER, sources = [], enough_evidence = False
#   - 근거가 있으면 llm.chat 호출. messages = [system 메시지, user 메시지]
#       user 메시지 안에: 근거 글들 + 질문
#       글 하나는 이런 블록으로 (블록 사이 빈 줄):
#           [1] 페이지 폴트
#           조각 내용...
#       번호는 1부터, sources 순서와 같게 (DB id는 사람이 못 읽어서 AI에게 안 보여줌)
#   - sources의 id는 post_id 값 (이름만 id로), text는 빼고
#   - sources의 section은 그 글의 섹션 이름 (예: "OS"). 글을 못 찾으면 ""
#
# 힌트
#   - retrieve는 async -> await
#   - 판정은 Task 7에서 만든 has_enough_evidence
#   - llm.chat은 {"content": "...", "tool_calls": [...]}를 돌려준다. content는 None일 수도 있음
#   - messages 모양: [{"role": "system", "content": ...}, {"role": "user", "content": ...}]
# ---------------------------------------------------------------------
async def answer(question: str) -> dict:
    # 게시글 리스트 별로 관련도 점수를 가져옴
    results = await retrieve(question)
    
    # 최소점수를 넘는 게시글의 점수 리스트
    post_list = []

    # 전체 게시글에서 최소 점수를 넘지 않는 게시글은 제외한 게시글 리스트 만들기
    for r in results:
        if r["score"] >= MIN_SCORE:
            post_list.append(r)

    # has_enough_evidence() -> 검색 결과가 답변 근거로 쓸 만한지 검사하는 함수
    if has_enough_evidence(post_list) == False: return{"answer": NO_EVIDENCE_ANSWER, "sources": [], "enough_evidence": False}

    # 근거 글 하나를 "[번호] 제목\n내용" 블록 문자열로 만들어 리스트에 모음
    # [번호]가 있어야 AI가 답변 문장 끝에 출처를 [1], [2]로 달 수 있음
    # 번호는 sources 순서(= post_list 순서)와 같아서 화면의 참고 글 1번, 2번과 짝이 맞음
    # enumerate(리스트, 1): (1, 첫 번째 값), (2, 두 번째 값) ... 처럼 1부터 번호를 붙여 줌
    blocks = []
    for i, r in enumerate(post_list, 1):
        blocks.append(f"[{i}] {r['title']}\n{r['text']}")

    # 블록들을 빈 줄("\n\n")로 이어 붙여 AI에게 보여줄 근거 글 묶음(context) 하나로 만들기
    context = "\n\n".join(blocks)  

    # AI에게 보낼 대화 목록
    # system: AI가 지켜야 할 규칙 (사용자에겐 안 보임)
    # user: 근거 글 + 사용자 질문
    messages = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": f"게시판 글:\n{context}\n\n질문: {question}"},
    ]

    # AI 호출 -> {"content": 답변 문장, "tool_calls": [...]} 를 돌려받음
    reply = await asyncio.to_thread(llm.chat, messages)

    # 참고 글의 섹션 이름 찾기 (chunk에는 섹션이 없어서 posts에서 한 번에 조회)
    # $in: _id가 이 목록 안에 있는 글 전부. 형식이 틀린 id(None)는 빼고 묻는다
    ids = [to_object_id(r["post_id"]) for r in post_list]
    posts = await get_db().posts.find({"_id": {"$in": [i for i in ids if i]}}, {"section": 1}).to_list()
    section_of = {str(p["_id"]): SECTIONS.get(p.get("section"), "") for p in posts}

    # 화면에 보여줄 참고 게시글 목록 (본문 text는 길어서 빼고, post_id는 id로 이름만 바꿈)
    sources = []

    for r in post_list:
        sources.append({"id": r['post_id'], "title": r['title'], "score": r['score'],
                        "section": section_of.get(r['post_id'], "")})

    # content가 None으로 올 수 있어서 or ""로 빈 문자열 처리
    return {"answer": reply["content"] or "", "sources": sources, "enough_evidence": True}
