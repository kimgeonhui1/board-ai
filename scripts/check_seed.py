"""seed/posts.json 검증 스크립트 (DB를 건드리지 않는다).

확인하는 것:
- 필수 필드, 섹션 id, 길이 상한, 날짜 범위, 댓글 시각이 글보다 뒤인지
- 키워드 글의 prereqs가 모두 실제 keyword를 가리키는지, keyword가 겹치지 않는지
- 선행 관계에 사이클이 없는지
- 테스트 질문용 데이터 조건 (스펙 5.8, 7장)

실행: python scripts/check_seed.py
"""
import json
import sys

SECTIONS = ["cs", "algo", "malloc", "network", "os", "pintos", "ai", "db", "common", "request"]
REQUIRED = {"title", "body", "author", "section", "tags", "comments", "created_at"}


def main(path="seed/posts.json"):
    posts = json.load(open(path, encoding="utf-8"))
    errors = []

    for p in posts:
        name = p.get("title", "?")
        missing = REQUIRED - set(p)
        if missing:
            errors.append(f"{name}: 필드 없음 {missing}")
            continue
        if p["section"] not in SECTIONS:
            errors.append(f"{name}: 잘못된 섹션 {p['section']}")
        if len(p["title"]) > 200 or len(p["body"]) > 5000 or len(p["author"]) > 50:
            errors.append(f"{name}: 길이 상한 초과")
        if not ("2026-11-20" <= p["created_at"] < "2026-12-10"):
            errors.append(f"{name}: 날짜 범위 밖 {p['created_at']}")
        for c in p["comments"]:
            if c["created_at"] <= p["created_at"]:
                errors.append(f"{name}: 댓글 시각이 글보다 앞섬")

    keyword_posts = [p for p in posts if "keyword" in p]
    prereqs = {p["keyword"]: p["prereqs"] for p in keyword_posts}
    if len(prereqs) != len(keyword_posts):
        errors.append("keyword 이름이 겹침")
    for k, pre in prereqs.items():
        if len(pre) > 2:
            errors.append(f"{k}: 선행이 2개 초과")
        for q in pre:
            if q not in prereqs:
                errors.append(f"{k}: 없는 선행 키워드 {q}")

    # 사이클 검사: 진입 차수 0부터 지워 나가서 남는 게 있으면 사이클
    indegree = {k: len([q for q in pre if q in prereqs]) for k, pre in prereqs.items()}
    queue = [k for k, d in indegree.items() if d == 0]
    removed = 0
    while queue:
        k = queue.pop()
        removed += 1
        for other, pre in prereqs.items():
            if k in pre:
                indegree[other] -= 1
                if indegree[other] == 0:
                    queue.append(other)
    if removed != len(prereqs):
        errors.append("선행 관계에 사이클이 있음")

    text = json.dumps(posts, ensure_ascii=False)
    if any(w in text for w in ["쿠버네티스", "오토스케일", "Kubernetes", "kubernetes", "k8s"]):
        errors.append("쿠버네티스/오토스케일링 글이 있음 (테스트 질문 5용으로 0개여야 함)")
    if "Context Switching" not in prereqs or "프로세스와 스레드" not in prereqs:
        errors.append("통합 시나리오용 키워드 글(프로세스와 스레드, Context Switching)이 없음")
    if sum(len(p["comments"]) >= 4 for p in posts) < 4:
        errors.append("댓글 4개 이상인 글이 4개 미만")

    counts = {s: sum(p["section"] == s for p in posts) for s in SECTIONS}
    print(f"글 {len(posts)}개 (키워드 글 {len(keyword_posts)}개)")
    print("섹션별:", counts)
    if errors:
        print("\n".join("ERROR " + e for e in errors))
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main(*sys.argv[1:])
