# =====================================================================
# agent.py : LLM이 tool을 골라 부르며 답을 만드는 agent
#
# Task 12 (지금) : run_loop  <- [직접] 사용자가 작성
# Task 13 (다음) : classify, run_agent (요청 분류, 유형별 지시문, 로그 저장)
#
# 실행: .venv\Scripts\python -m pytest tests/test_agent_loop.py -v
# =====================================================================

import asyncio
import json

import llm
from tools import OPENAI_TOOL_SCHEMAS, fail, run_tool

MAX_STEPS = 5              # LLM에게 묻는 최대 횟수 (tool 호출 왕복 횟수)
MAX_CALLS_PER_TOOL = 3     # 한 tool을 실제로 실행하는 최대 횟수
FINAL_PROMPT = "지금까지 결과로 최종 답변을 작성하세요."


# ---------------------------------------------------------------------
# (Claude가 만들어 둠) llm.chat의 응답을 messages에 넣을 assistant 메시지로 바꾼다
#
# llm.chat 반환:  {"content": "..." 또는 None,
#                  "tool_calls": [{"id": "call_1", "name": "get_post", "arguments": '{"post_id": "..."}'}]}
# OpenAI 규격:    {"role": "assistant", "content": ...,
#                  "tool_calls": [{"id", "type": "function", "function": {"name", "arguments"}}]}
#
# 왜 필요한가: tool 결과 메시지(role "tool")는 바로 앞 assistant 메시지의 tool_calls와 id로 짝이 맞아야 한다.
#             assistant 메시지 없이 tool 결과만 넣으면 API가 거절한다.
# ---------------------------------------------------------------------
def assistant_message(reply: dict) -> dict:
    return {
        "role": "assistant",
        "content": reply["content"],
        "tool_calls": [{"id": tc["id"], "type": "function",
                        "function": {"name": tc["name"], "arguments": tc["arguments"]}}
                       for tc in reply["tool_calls"]],
    }


# ---------------------------------------------------------------------
# run_loop: LLM <-> tool을 오가며 최종 답을 만든다
#
# messages: [{"role": "system", ...}, {"role": "user", ...}]  (Task 13의 run_agent가 만들어서 넘김)
#
# 반환:
#   {"final_message": "최종 답변 문장",
#    "steps":      [{"tool": "get_post", "args": '{"post_id": "..."}', "ok": True, "error": None}, ...],
#    "tools_used": ["search_posts", "get_post"],          # 실제로 실행한 tool, 중복 없이 처음 부른 순서
#    "failures":   [{"tool": "get_post", "reason": "NOT_FOUND: 글이 없습니다"}, ...]}
#
# 흐름 (최대 max_steps번 반복)
#   1. reply = await asyncio.to_thread(llm.chat, messages, tools=OPENAI_TOOL_SCHEMAS)   (동기 함수라 스레드로)
#   2. reply["tool_calls"]가 비었으면 -> reply["content"]가 최종 답. 끝 (content가 None이면 "")
#   3. 있으면 messages에 assistant_message(reply)를 붙이고, tool_call마다:
#        a. 같은 (name, arguments 원문)을 이미 실행했으면 -> 실행하지 않고 fail("REPEATED_CALL", ...)
#        b. 그 tool을 이미 MAX_CALLS_PER_TOOL번 실행했으면 -> 실행하지 않고 fail("TOOL_LIMIT", ...)
#        c. 아니면 result = await run_tool(name, arguments)   (arguments는 JSON 문자열 그대로 넘김)
#        결과를 messages에 붙인다:
#            {"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result, ensure_ascii=False)}
#        steps에 {"tool", "args": arguments 원문, "ok", "error": 실패면 error dict / 성공이면 None} 추가
#        실패면 failures에 {"tool": name, "reason": f"{code}: {message}"} 추가
#   4. max_steps번 다 돌아도 안 끝났으면 tools 없이 한 번 더:
#        await asyncio.to_thread(llm.chat, messages + [{"role": "user", "content": FINAL_PROMPT}])  -> 그 content가 최종 답
#
# 규칙
#   - REPEATED_CALL, TOOL_LIMIT도 steps와 failures에 들어간다 (실행만 안 할 뿐)
#   - REPEATED_CALL, TOOL_LIMIT 결과도 tool 메시지로 꼭 붙인다
#     (tool_call 하나에 tool 메시지 하나. 빠지면 다음 llm.chat이 거절당함 + LLM이 왜 막혔는지 알아야 함)
#   - tools_used에는 run_tool로 실제 실행한 것만 (막힌 것은 빼고, 실행했는데 실패한 것은 넣음)
#   - 받은 messages 리스트를 직접 바꾸지 말고 복사해서 쓴다 (부른 쪽 리스트가 몰래 바뀌지 않게)
#
# 힌트
#   - 이미 실행한 호출 기억: set에 (name, arguments) 튜플
#   - tool별 실행 횟수: dict {name: 횟수}
#   - fail(code, message)는 tools.py에 있는 그 함수 (import 해 둠)
#   - for ... else 대신: 반복 안에서 최종 답이 나오면 바로 return 하고, 반복 뒤에 4번을 쓰면 단순하다
#   - run_tool은 async -> await. 그래서 run_loop도 async
# ---------------------------------------------------------------------
async def run_loop(messages: list[dict], max_steps: int = MAX_STEPS) -> dict:
    messages = list(messages)          
    steps = []
    failures = []
    tools_used = []
    done = set()
    counts = {}

    def result_dict(content):
        return {"final_message": content or "", "steps": steps, "tools_used": tools_used, "failures": failures}

    for step in range(max_steps):
        reply = await asyncio.to_thread(llm.chat, messages, tools=OPENAI_TOOL_SCHEMAS)
        if not reply["tool_calls"]:
            return result_dict(reply["content"])

        messages.append(assistant_message(reply)) 

        for tc in reply["tool_calls"]:
            name, arguments = tc["name"], tc["arguments"]

            if (name, arguments) in done:
                result = fail("REPEATED_CALL", "이미 같은 인자로 호출했습니다")
            elif counts.get(name, 0) >= MAX_CALLS_PER_TOOL:
                result = fail("TOOL_LIMIT", f"{name}은(는) 최대 {MAX_CALLS_PER_TOOL}번까지 부를 수 있습니다")
            else:
                result = await run_tool(name, arguments)
                done.add((name, arguments))
                counts[name] = counts.get(name, 0) + 1
                if name not in tools_used:
                    tools_used.append(name)

            # LLM에게 결과 전달 + 기록
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result, ensure_ascii=False)})
            steps.append({"tool": name, "args": arguments, "ok": result["ok"], "error": result.get("error")})
            if not result["ok"]:
                err = result["error"]
                failures.append({"tool": name, "reason": f"{err['code']}: {err['message']}"})

    # 최종적으로 tool 없이 최종 답만 받기
    reply = await asyncio.to_thread(llm.chat, messages + [{"role": "user", "content": FINAL_PROMPT}])
    return result_dict(reply["content"])
    
    # raise NotImplementedError
