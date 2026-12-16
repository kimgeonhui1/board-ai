# mcp_server.py 테스트: 서버를 같은 프로세스 안에서 MCP Client로 연결해 tool 목록과 실패 응답을 확인
# (stdio로 띄우는 실제 확인은 scripts/mcp_client_test.py)
# 실행: .venv\Scripts\python -m pytest tests/test_mcp_server.py -v

import json

from mcp import Client

import mcp_server


async def list_and_call():
    async with Client(mcp_server.server) as c:
        names = [t.name for t in (await c.list_tools()).tools]
        bad = await c.call_tool("get_post", {"post_id": "abc"})
        # 연결 방식에 따라 결과가 structured_content 또는 텍스트(JSON)로 온다
        data = bad.structured_content or json.loads(bad.content[0].text)
        return names, data.get("result", data)


def test_mcp_lists_seven_tools_and_returns_failure(client):
    names, bad = client.portal.call(list_and_call)

    assert sorted(names) == sorted(["search_posts", "get_post", "summarize_thread", "suggest_tags",
                                    "detect_duplicate", "rag_search", "study_path"])
    assert bad["ok"] is False
    assert bad["error"]["code"] == "INVALID_INPUT"
