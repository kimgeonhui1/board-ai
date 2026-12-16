import heapq
# =====================================================================
# study.py : 공부 경로 만들기 (위상 정렬)   <- Task 10b [직접] 사용자가 작성
#
# 게시글마다 keyword(이 글의 개념)와 prereqs(먼저 알아야 할 개념 목록)가 있다.
#   예) "페이지 폴트" 글의 prereqs = ["가상 메모리"]
#       "가상 메모리" 글의 prereqs = ["메모리 구조"]
# "페이지 폴트를 공부하고 싶어" -> 메모리 구조 -> 가상 메모리 -> 페이지 폴트 순서로 읽으면 된다.
# 이렇게 "선행이 항상 먼저 오는 순서"를 만드는 것이 위상 정렬이다.
#
# 실행: .venv\Scripts\python -m pytest tests/test_study.py -v
# =====================================================================


# ---------------------------------------------------------------------
# build_path: targets와 그 선행 개념 전부(선행의 선행까지)를, 선행이 먼저 오는 순서로 돌려준다.
#
# prereqs: {키워드: [그 키워드의 선행 키워드들]}  (게시판의 모든 키워드가 들어 있음)
#
# build_path(["C"], {"C": ["B"], "B": ["A"], "A": []})            -> ["A", "B", "C"]
# build_path(["C", "D"], {"C": ["A"], "D": ["A"], "A": []})       -> ["A", "C", "D"]  (A는 한 번만)
# build_path(["B"], {"B": ["A"], "A": [], "Z": []})               -> ["A", "B"]       (Z는 상관없어서 빠짐)
# build_path(["A"], {"A": ["B"], "B": ["A"]})                     -> ValueError (사이클: 끝없이 서로 선행)
# build_path(["없음"], {"A": []})                                 -> KeyError (없는 키워드)
#
# 순서 규칙: 같은 단계(동시에 읽을 수 있게 된 것들) 안에서는 키워드 이름 순
#   예) {"C": ["A", "B"], "A": [], "B": []}, targets ["C"] -> ["A", "B", "C"]
#
# 두 단계로 나눠서 짠다
#   1. 필요한 키워드만 모으기
#      targets에서 출발해 prereqs를 따라가며 만나는 키워드를 전부 set에 모은다 (스택이나 큐로 DFS/BFS)
#      prereqs에 없는 키워드를 만나면 KeyError
#      왜 먼저 모으나: 게시판 전체(75개)를 정렬하면 상관없는 개념까지 경로에 섞인다
#   2. 모은 것만 칸 알고리즘(Kahn)으로 정렬
#      진입 차수(indegree) = 그 키워드가 기다리는 선행 개수
#      - 진입 차수 0인 것(더 기다릴 게 없음)부터 꺼내 결과에 붙인다
#      - 꺼낸 키워드를 선행으로 갖는 키워드들의 진입 차수를 1씩 줄인다 -> 0이 되면 꺼낼 후보
#      - 다 끝났는데 결과 개수 < 모은 개수 면, 진입 차수가 0이 안 되는 게 남은 것 = 사이클 -> ValueError
#
# 힌트
#   - "꺼낸 키워드를 선행으로 갖는 키워드들"을 빨리 찾으려면 거꾸로 된 dict(선행 -> [다음 개념들])를 미리 만든다
#   - 이름 순으로 꺼내기: 후보를 heapq에 넣으면 heappop이 늘 가장 작은(사전순) 것을 준다
#     (그냥 리스트에 넣고 매번 sort해도 75개라 충분)
# ---------------------------------------------------------------------
def build_path(targets: list[str], prereqs: dict[str, list[str]]) -> list[str]:
    keywords = set()
    todo = targets.copy()

    while todo:
        k = todo.pop()

        if k in keywords: continue
        if k not in prereqs: raise KeyError(k)

        keywords.add(k)

        todo.extend(prereqs[k])

    indegree = {}
    next_of = {}

    for k in keywords:
        indegree[k] = len(prereqs[k])

        for p in prereqs[k]:
            next_of.setdefault(p, []).append(k)
    
    ready = [k for k in keywords if indegree[k] == 0]
    heapq.heapify(ready)
    result = []

    while ready:
        k = heapq.heappop(ready)
        result.append(k)

        for n in next_of.get(k, []):
            indegree[n] -= 1
            if indegree[n] == 0: heapq.heappush(ready, n)

    if len(result) < len(keywords): raise ValueError("선행 개념에 사이클이 있습니다")

    return result

    # raise NotImplementedError
