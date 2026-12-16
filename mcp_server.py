# =====================================================================
# mcp_server.py : 게시판 tool 7개를 MCP 서버로 연다 (stdio)
#
# 실행: .venv\Scripts\python mcp_server.py
#   보통 직접 실행하지 않고, MCP 클라이언트(scripts/mcp_client_test.py, Claude Desktop 등)가
#   이 파일을 하위 프로세스로 띄워 stdin/stdout으로 대화한다.
#
# 본문은 tools.py에 있다. 여기서는 MCP 규격에 맞는 "입구"만 만든다.
#   - 함수의 타입 힌트와 설명으로 MCP가 tool 설명서(input schema)를 만든다
#   - 실행은 모두 run_tool(..., source="mcp") -> 검증·오류 매핑·tool_logs 기록이 웹·agent와 같다
#   - 결과는 run_tool의 {"ok": ..., "data" | "error": ...} 그대로 돌려준다
#
# 주의: stdout은 MCP 메시지 통로라서 print를 쓰면 안 된다 (클라이언트가 메시지를 못 읽음)
# mcp 2.x 기준 (1.x의 FastMCP가 2.x에서 MCPServer로 이름이 바뀜)
# =====================================================================

from dotenv import load_dotenv

load_dotenv()   # db가 MONGO_URI를 읽기 전에

from mcp.server.mcpserver import MCPServer

from tools import TOOLS, run_tool

server = MCPServer("board-ai", instructions="정글 공부 키워드 게시판의 글 검색·조회·요약·태그 추천·중복 확인·공부 경로 tool")


def _desc(name: str) -> str:
    # 설명은 agent용 schema와 같은 문장을 쓴다 (한 곳만 고치면 되게)
    return TOOLS[name].schema["function"]["description"]


async def _run(name: str, args: dict) -> dict:
    # 안 준 선택 인자(None)는 빼고 넘긴다 -> tools.py의 기본값이 쓰이게
    return await run_tool(name, {k: v for k, v in args.items() if v is not None}, source="mcp")


@server.tool(description=_desc("search_posts"))
async def search_posts(keyword: str | None = None, tag: str | None = None,
                       date_from: str | None = None, date_to: str | None = None,
                       limit: int | None = None) -> dict:
    return await _run("search_posts", {"keyword": keyword, "tag": tag, "date_from": date_from,
                                       "date_to": date_to, "limit": limit})


@server.tool(description=_desc("get_post"))
async def get_post(post_id: str) -> dict:
    return await _run("get_post", {"post_id": post_id})


@server.tool(description=_desc("summarize_thread"))
async def summarize_thread(post_id: str) -> dict:
    return await _run("summarize_thread", {"post_id": post_id})


@server.tool(description=_desc("suggest_tags"))
async def suggest_tags(title: str, body: str) -> dict:
    return await _run("suggest_tags", {"title": title, "body": body})


@server.tool(description=_desc("detect_duplicate"))
async def detect_duplicate(title: str, body: str) -> dict:
    return await _run("detect_duplicate", {"title": title, "body": body})


@server.tool(description=_desc("rag_search"))
async def rag_search(question: str, k: int | None = None) -> dict:
    return await _run("rag_search", {"question": question, "k": k})


@server.tool(description=_desc("study_path"))
async def study_path(keywords: list[str]) -> dict:
    return await _run("study_path", {"keywords": keywords})


if __name__ == "__main__":
    server.run()   # 기본 transport = stdio
