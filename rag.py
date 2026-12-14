# =====================================================================
# RAG : AI가 답하기 전에 먼저 찾아 보고(웹 검색, 파일 검색 등)(우리로 치면 우리 게시판 검색), 그 내용을 근거로 답하게 하는 방식
# RAG : Retrieval-Augmented Generation : 검색해서 보강된 글을 생성한다 ? -> AI모델이 아는것만으로 답하지 않고, 찾는 자료를 덧붙여 답을 만듦
# Retrieval : 검색, (자료를) 찾아옴
# Augmented : 보강된, 덧붙여진
# Generation : 생성
# 게시글을 검색하기 좋은 조각(chunk)으로 나누고, 질문과 비슷한 조각을 찾아 답변 근거로 쓴다.
# =====================================================================

import numpy as np      # 벡터/행렬 계산 (cosine 유사도)
import llm               # llm.embed()로 부른다 (테스트가 llm.embed를 가짜로 바꿔 끼울 수 있게 모듈째 import)
from db import get_db

CHUNK_SIZE = 500       # chunk 하나의 최대 글자 수
CHUNK_OVERLAP = 100    # 이웃 chunk끼리 겹치는 글자 수
TOP_K = 5              # 검색할 때 가져올 조각 수
MIN_SCORE = 0.3        # 최고 점수가 이보다 낮으면 "근거 없음"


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
    # raise NotImplementedError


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
    # raise NotImplementedError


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
    vectors = llm.embed(chunks)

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
    # raise NotImplementedError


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
    vectors = llm.embed(texts)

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

    # raise NotImplementedError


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

    # raise NotImplementedError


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

    # raise NotImplementedError
