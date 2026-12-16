# =====================================================================
# MCP 클라이언트 테스트: mcp_server.py를 stdio로 띄워 tool 요청/응답을 확인한다
#
# 실행 (프로젝트 폴더에서): .venv\Scripts\python scripts/mcp_client_test.py
#
# 하는 일
#   1. tool 목록 받기 (7개)
#   2. search_posts(tag) -> 나온 첫 글로 get_post -> suggest_tags  (성공 3개)
#   3. get_post(post_id="abc")  (실패: INVALID_INPUT)
#
# 주의: .env의 실제 DB(board_ai)를 쓴다. tool_logs에 source="mcp" 기록이 남고,
#       suggest_tags는 실제 Gemini를 1번 부른다.
# =====================================================================

import asyncio
import json
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent


def show(title: str, result) -> dict:
    # run_tool 결과 dict는 structuredContent로 온다 (없으면 텍스트 content를 JSON으로 읽음)
    data = result.structured_content
    if data is None:
        data = json.loads(result.content[0].text)
    data = data.get("result", data)   # 반환 타입이 dict면 그대로, 감싸졌으면 꺼냄
    print(f"\n== {title}")
    print(json.dumps(data, ensure_ascii=False, indent=2)[:1200])
    return data


async def main():
    params = StdioServerParameters(command=sys.executable, args=["mcp_server.py"], cwd=str(ROOT))
    async with Client(params) as client:
        tools = (await client.list_tools()).tools
        print(f"tool {len(tools)}개:", ", ".join(t.name for t in tools))

        found = show("search_posts(tag='메모리', limit=3)",
                     await client.call_tool("search_posts", {"tag": "메모리", "limit": 3}))
        first_id = found["data"][0]["id"] if found.get("ok") and found["data"] else None

        if first_id:
            show(f"get_post({first_id})", await client.call_tool("get_post", {"post_id": first_id}))
        else:
            print("\nsearch_posts 결과가 없어 get_post를 건너뜀")

        show("suggest_tags", await client.call_tool("suggest_tags", {
            "title": "문맥 교환은 왜 비쌀까",
            "body": "프로세스를 바꿀 때 레지스터를 저장하고 TLB와 캐시가 비워져서 느려진다.",
        }))

        show("get_post(post_id='abc')  <- 실패해야 정상", await client.call_tool("get_post", {"post_id": "abc"}))


if __name__ == "__main__":
    asyncio.run(main())
