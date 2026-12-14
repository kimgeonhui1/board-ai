# =====================================================================
# RAG : AI가 답하기 전에 먼저 찾아 보고(웹 검색, 파일 검색 등)(우리로 치면 우리 게시판 검색), 그 내용을 근거로 답하게 하는 방식
# RAG : Retrieval-Augmented Generation : 검색해서 보강된 글을 생성한다 ? -> AI모델이 아는것만으로 답하지 않고, 찾는 자료를 덧붙여 답을 만듦
# Retrieval : 검색, (자료를) 찾아옴
# Augmented : 보강된, 덧붙여진
# Generation : 생성
# 게시글을 검색하기 좋은 조각(chunk)으로 나누고, 질문과 비슷한 조각을 찾아 답변 근거로 쓴다.
# =====================================================================

CHUNK_SIZE = 500       # chunk 하나의 최대 글자 수
CHUNK_OVERLAP = 100    # 이웃 chunk끼리 겹치는 글자 수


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
