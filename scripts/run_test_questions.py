# =====================================================================
# 테스트 질문 6개를 Agent로 실행하고 결과를 docs/test-results.md에 저장한다
#
# 실행 (프로젝트 폴더에서): .venv\Scripts\python scripts/run_test_questions.py
#
# 주의: .env의 실제 DB(board_ai)와 실제 Gemini를 쓴다.
#       질문마다 LLM을 3~6번 부르고, agent_logs·tool_logs에 기록이 남는다.
# =====================================================================

import asyncio
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

import agent                      # noqa: E402  (load_dotenv 뒤에 import해야 DB·키 설정을 읽음)
from db import get_db             # noqa: E402
from llm import LLMError          # noqa: E402

EXAMPLE = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?"

# (번호, 기대, 메시지, draft)  4번 메시지의 {title}은 댓글이 가장 많은 글 제목으로 채운다
QUESTIONS = [
    (1, "qa, 근거 있음", "프로세스와 스레드 차이를 설명한 글을 찾아줘", None),
    (2, "duplicate_check, 중복 높음 (글쓰기 화면 'AI로 점검')", "이 글을 올려도 될까요?", {"title": "", "body": EXAMPLE, "tags": ""}),
    (3, "writing_help", "TCP 3-way handshake 질문 글을 쓰려는데 제목과 태그를 추천해줘", None),
    (4, "thread_summary", "'{title}' 게시글 댓글 흐름을 정리해줘", None),
    (5, "qa, 관련 글 없음 -> 없다고 답함", "쿠버네티스 오토스케일링 설정 방법 알려줘", None),
    (6, "study_path, 선행 글이 Context Switching보다 먼저", "문맥 교환이 왜 비싼지 이해가 안 돼", None),
]

PAUSE = 20   # 질문 사이 쉬는 초


async def most_commented_title() -> str:
    cursor = await get_db().posts.aggregate([
        {"$project": {"title": 1, "n": {"$size": {"$ifNull": ["$comments", []]}}}},
        {"$sort": {"n": -1}}, {"$limit": 1},
    ])
    posts = await cursor.to_list()
    return posts[0]["title"]


def block(text: str) -> str:
    # 답변을 인용 블록으로 (줄마다 "> ")
    return "\n".join("> " + line if line else ">" for line in text.splitlines())


async def main():
    top_title = await most_commented_title()
    out = ["# 테스트 질문 결과", "",
           "`scripts/run_test_questions.py`가 실제 Gemini와 seed 데이터로 `agent.run_agent`를 실행해 만든 파일이다.", ""]

    for num, expect, message, draft in QUESTIONS:
        if num > 1:
            await asyncio.sleep(PAUSE)    # 분당 호출 한도(429)에 안 걸리게
        message = message.format(title=top_title)
        start = time.perf_counter()
        try:
            r = await agent.run_agent(message, draft)
        except LLMError as e:
            print(f"{num}번 LLM 오류:", e)
            out += [f"## {num}. {message}", "", f"- 기대: {expect}", "- 결과: LLM 오류로 실행 실패", ""]
            continue
        sec = time.perf_counter() - start
        print(f"{num}번 {r['request_type']} {sec:.1f}s tools={r['tools_used']}")

        out += [f"## {num}. {message}", ""]
        if draft:
            out += [f"초안 본문: {draft['body']}", ""]
        out += [
            f"- 기대: {expect}",
            f"- 분류: `{r['request_type']}`",
            f"- 사용한 tool: {', '.join(f'`{t}`' for t in r['tools_used']) or '없음'}",
            f"- 참고 게시글: {', '.join(x['title'] for x in r['references']) or '없음'}",
            f"- 실패: {'; '.join(f['tool'] + ' (' + f['reason'] + ')' for f in r['failures']) or '없음'}",
            f"- 걸린 시간: {sec:.1f}초",
        ]
        if r["suggestion"]:
            s = r["suggestion"]
            out.append(f"- 제안: 중복 `{s['duplicate_level']}`, 행동 `{s['action']}`, "
                       f"제목 \"{s['title']}\", 태그 {', '.join(s['tags'])}")
        if r["study_path"]:
            out.append("- 공부 경로: " + " → ".join(p["keyword"] for p in r["study_path"]))
        out += ["", "답변:", "", block(r["answer"]), ""]

    path = ROOT / "docs" / "test-results.md"
    path.write_text("\n".join(out), encoding="utf-8")
    print("저장:", path)


asyncio.run(main())
