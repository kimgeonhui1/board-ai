# =====================================================================
# agent.py : LLM이 tool을 골라 부르며 답을 만드는 agent
#
# Task 12 : run_loop  <- [직접] 사용자가 작성
# Task 13 : classify, run_agent (요청 분류, 유형별 지시문, 로그 저장)
#
# 실행: .venv\Scripts\python -m pytest tests/test_agent_loop.py -v
# =====================================================================

import asyncio
import json

import llm
from db import get_db, normalize_tags, now_iso
from llm import LLMError
from rag import MIN_SCORE
from tools import DUP_MEDIUM, OPENAI_TOOL_SCHEMAS, fail, run_tool
from uuid import uuid4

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
                        "function": {"name": tc["name"], "arguments": tc["arguments"]},
                        # Gemini thought_signature (llm.chat이 받아 둔 것). 없으면 넣지 않음
                        **({"extra_content": tc["extra_content"]} if tc.get("extra_content") else {})}
                       for tc in reply["tool_calls"]],
    }


def call_key(arguments: str) -> str:
    # 반복 호출 판정용: 공백·키 순서만 다른 같은 인자를 같은 호출로 본다 (JSON이 깨졌으면 원문)
    try:
        return json.dumps(json.loads(arguments), sort_keys=True, ensure_ascii=False)
    except (json.JSONDecodeError, TypeError):
        return arguments


# ---------------------------------------------------------------------
# run_loop: LLM <-> tool을 오가며 최종 답을 만든다
#
# messages: [{"role": "system", ...}, {"role": "user", ...}]  (Task 13의 run_agent가 만들어서 넘김)
#
# 반환:
#   {"final_message": "최종 답변 문장",
#    "steps":      [{"tool": "get_post", "args": '{"post_id": "..."}', "ok": True, "error": None, "data": {...}}, ...],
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

            key = (name, call_key(arguments))
            if key in done:
                result = fail("REPEATED_CALL", "이미 같은 인자로 호출했습니다")
            elif counts.get(name, 0) >= MAX_CALLS_PER_TOOL:
                result = fail("TOOL_LIMIT", f"{name}은(는) 최대 {MAX_CALLS_PER_TOOL}번까지 부를 수 있습니다")
            else:
                result = await run_tool(name, arguments)
                done.add(key)
                counts[name] = counts.get(name, 0) + 1
                if name not in tools_used:
                    tools_used.append(name)

            # LLM에게 결과 전달 + 기록
            messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result, ensure_ascii=False)})
            steps.append({"tool": name, "args": arguments, "ok": result["ok"], "error": result.get("error"), "data": result.get("data")})
            if not result["ok"]:
                err = result["error"]
                failures.append({"tool": name, "reason": f"{err['code']}: {err['message']}"})

    # 최종적으로 tool 없이 최종 답만 받기
    reply = await asyncio.to_thread(llm.chat, messages + [{"role": "user", "content": FINAL_PROMPT}])
    return result_dict(reply["content"])


# =====================================================================
# Task 13: 요청 분류 + 유형별 지시문 + 최종 응답 정리 + 로그
#
# run_agent 흐름
#   1. 분류 (draft가 오면 "AI로 점검" 버튼이라 분류 없이 duplicate_check 고정, 로그에 forced)
#   2. unknown이면 tool 없이 안내문. 아니면 유형별 system 프롬프트로 run_loop
#   3. duplicate_check / writing_help는 json_mode 호출 한 번으로 suggestion을 구조화
#   4. references는 LLM에게 받지 않고 tool 결과(steps의 data)에서 모은다 -> 없는 글 id를 지어낼 수 없음
#   5. 실패한 tool이 답변에 안 나오면 답변 끝에 직접 붙인다
#   6. 전체를 agent_logs에 저장
# =====================================================================

REQUEST_TYPES = ["qa", "duplicate_check", "writing_help", "thread_summary", "study_path", "unknown"]

CLASSIFY_PROMPT = """사용자 요청을 아래 유형 중 하나로 분류한다.
- qa: 개념이나 게시판 글에 대한 질문 (예: "프로세스와 스레드 차이를 설명한 글을 찾아줘")
- duplicate_check: 이 질문/글을 새로 올려도 되는지, 비슷한 글이 있는지 (예: "이 질문을 새 글로 올려도 될까?")
- writing_help: 제목, 태그, 글 구성 추천 (예: "제목과 태그를 추천해줘")
- thread_summary: 특정 게시글이나 댓글 흐름 요약 (예: "이 게시글 댓글 흐름을 정리해줘")
- study_path: 무엇부터 공부해야 하는지, 모르는 개념의 선행 개념 순서 (예: "문맥 교환이 왜 비싼지 모르겠어, 뭐부터 봐야 해?")
- unknown: 위 어디에도 안 맞음 (잡담, 게시판과 무관한 요청)
반드시 {"type": "유형"} 형식의 JSON으로만 답한다."""

BASE_PROMPT = """너는 '정글 공부 키워드 게시판'의 AI 도우미다.
- 게시판 내용은 반드시 tool로 확인한 뒤 답한다. 게시판 글을 기억이나 추측으로 지어내지 않는다.
- 게시판에서 근거를 못 찾으면 "게시판에 관련 글이 없다"고 그대로 말한다. 억지로 끼워 맞추지 않는다.
- tool이 실패하면 어떤 tool이 왜 실패했는지 답변에 적는다.
- 게시글 id는 tool 호출에만 쓰고 답변에는 쓰지 않는다. 글은 제목으로 부른다.
- 답변은 화면에 글자 그대로 나온다. 마크다운 기호(**, #, 백틱, 링크 문법)를 쓰지 않는다. 목록은 '- '로 시작하는 줄만 쓴다.
- 답변은 한국어로, 핵심부터 짧게 쓴다."""

TYPE_PROMPTS = {
    "qa": "질문에 답한다. 먼저 rag_search로 관련 글을 찾고, 필요하면 get_post로 본문을 읽는다. 답변에 근거가 된 글 제목을 언급한다.",
    "duplicate_check": (
        "사용자가 올리려는 글이 기존 글과 겹치는지 본다. "
        "detect_duplicate를 초안 제목·본문으로 부르고, 후보 중 가장 비슷한 글을 get_post로 읽어 실제로 같은 질문인지 판단한다. "
        "suggest_tags로 태그도 추천받는다. 초안 제목이 없으면 사용자 메시지를 본문으로 보고 제목을 직접 지어 tool에 넣는다. "
        "답변에 중복 가능성, 관련 글, 새 글로 올릴지 기존 글에 댓글로 물을지, 더 나은 제목을 적는다."),
    "writing_help": (
        "글쓰기를 돕는다. suggest_tags로 태그를 추천받고, 필요하면 rag_search로 비슷한 글을 확인해 "
        "더 구체적인 제목과 본문 구성을 제안한다."),
    "thread_summary": (
        "게시글과 댓글 흐름을 정리한다. 어떤 글인지 모르면 search_posts나 rag_search로 찾고 summarize_thread로 요약한다. "
        "글을 하나로 특정할 수 없으면 후보 제목을 보여 주고 어떤 글인지 되묻는다."),
    "study_path": (
        "모르는 개념을 공부할 순서를 추천한다. rag_search로 관련 글을 확인한 뒤, 아래 키워드 목록에서 "
        "사용자가 이해해야 할 키워드를 1~3개 골라 study_path를 부른다. keywords에는 목록의 이름을 글자 그대로 넣는다. "
        "목록에 맞는 키워드가 없으면 study_path를 부르지 말고 게시판에 없다고 말한다. 답변에는 왜 그 순서인지 짧게 설명한다."),
}

UNKNOWN_ANSWER = """게시판 공부 도우미라 이런 요청을 도와드릴 수 있어요.
- 개념 질문: "페이지 폴트가 뭔지 알려줘"
- 중복 확인: "이 질문을 새 글로 올려도 될까? (질문 내용)"
- 글쓰기 보조: "이 글 제목과 태그를 추천해줘 (글 내용)"
- 댓글 요약: "Context Switching 글 댓글 흐름을 정리해줘"
- 공부 순서: "문맥 교환이 왜 비싼지 모르겠어, 뭐부터 봐야 해?\""""

SUGGEST_PROMPT = """게시판 도우미의 점검 결과를 정리한다.
반드시 {"duplicate_level": "high"|"medium"|"low"|null, "action": "new_post"|"comment_existing"|null, "title": "개선한 제목", "tags": ["태그"]} 형식의 JSON으로만 답한다.
- 기존 글과 사실상 같은 질문이면 action은 comment_existing, 아니면 new_post.
- 중복 확인이 아니면 duplicate_level과 action은 null.
- title은 무엇이 궁금한지 드러나게 200자 이하로."""

ACTIONS = {"new_post", "comment_existing"}
LEVELS = {"high", "medium", "low"}


async def classify(message: str) -> str:
    # LLMError는 그대로 올린다 (API가 502로 처리). 엉뚱한 응답만 unknown으로
    reply = await asyncio.to_thread(llm.chat, [
        {"role": "system", "content": CLASSIFY_PROMPT},
        {"role": "user", "content": message},
    ], json_mode=True)
    try:
        kind = json.loads(reply["content"] or "").get("type")
    except (json.JSONDecodeError, AttributeError):
        return "unknown"
    return kind if kind in REQUEST_TYPES else "unknown"


async def system_prompt(request_type: str) -> str:
    prompt = BASE_PROMPT + "\n\n" + TYPE_PROMPTS[request_type]
    if request_type == "study_path":
        posts = await get_db().posts.find({"keyword": {"$exists": True, "$ne": ""}}, {"keyword": 1, "section": 1}).to_list()
        prompt += "\n키워드 목록: " + ", ".join(sorted(p["keyword"] for p in posts))
    return prompt


def draft_text(draft: dict | None) -> str:
    if not draft:
        return ""
    return (f"\n\n[작성 중인 초안]\n제목: {draft.get('title') or '(없음)'}\n"
            f"태그: {draft.get('tags') or '(없음)'}\n본문:\n{draft.get('body') or '(없음)'}")


def collect_references(steps: list[dict]) -> list[dict]:
    # tool 결과에 나온 글을 처음 나온 순서대로, 중복 없이 (study_path는 따로 보여 주므로 제외)
    # 의미 검색 결과는 top-k라 관계없는 글도 섞인다 -> RAG 근거 기준(MIN_SCORE) 미만은 뺀다
    refs, seen = [], set()
    for s in steps:
        data = s.get("data")
        # study_path는 따로 보여 주고, search_posts는 글자 일치 후보 목록이라 (실제로 읽은 글은 get_post 등으로 들어옴) 뺀다
        if not s["ok"] or s["tool"] in ("study_path", "search_posts") or data is None:
            continue
        min_score = MIN_SCORE
        if s["tool"] == "detect_duplicate":
            items = data.get("candidates", [])
            min_score = DUP_MEDIUM          # 중복 판정 '중간' 후보까지는 보여 준다
        elif isinstance(data, list):
            items = data
        else:
            items = [data]
        for it in items:
            if it.get("score", 1.0) < min_score:
                continue
            pid = it.get("id") or it.get("post_id")
            if pid and pid not in seen:
                seen.add(pid)
                refs.append({"id": pid, "title": it.get("title", "")})
    return refs[:8]


def last_data(steps: list[dict], tool: str):
    for s in reversed(steps):
        if s["tool"] == tool and s["ok"]:
            return s["data"]
    return None


async def make_suggestion(message: str, draft: dict | None, out: dict) -> dict:
    results = "\n".join(f"- {s['tool']}: {json.dumps(s['data'], ensure_ascii=False)[:1500]}"
                        for s in out["steps"] if s["ok"])
    reply = await asyncio.to_thread(llm.chat, [
        {"role": "system", "content": SUGGEST_PROMPT},
        {"role": "user", "content": f"요청: {message}{draft_text(draft)}\n\ntool 결과:\n{results or '(없음)'}"
                                    f"\n\n도우미 답변:\n{out['final_message']}"},
    ], json_mode=True)
    try:
        data = json.loads(reply["content"] or "")
        if not isinstance(data, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        raise LLMError("제안이 JSON 형식이 아닙니다") from None

    title = data.get("title")
    tags = data.get("tags")
    suggestion = {
        "duplicate_level": data.get("duplicate_level") if data.get("duplicate_level") in LEVELS else None,
        "action": data.get("action") if data.get("action") in ACTIONS else None,
        "title": title.strip()[:200] if isinstance(title, str) else "",
        "tags": normalize_tags([t for t in tags if isinstance(t, str)])[:5] if isinstance(tags, list) else [],
    }
    # tool이 계산한 값이 있으면 LLM 말보다 그걸 믿는다
    dup = last_data(out["steps"], "detect_duplicate")
    if dup:
        suggestion["duplicate_level"] = dup["level"]
    tagged = last_data(out["steps"], "suggest_tags")
    if tagged and not suggestion["tags"]:
        suggestion["tags"] = tagged["tags"]
    return suggestion


def summarize_data(data) -> str | None:
    return None if data is None else json.dumps(data, ensure_ascii=False)[:300]


async def run_agent(message: str, draft: dict | None = None) -> dict:
    run_id = uuid4().hex
    forced = draft is not None
    request_type = "duplicate_check" if forced else await classify(message)

    if request_type == "unknown":
        out = {"final_message": UNKNOWN_ANSWER, "steps": [], "tools_used": [], "failures": []}
    else:
        out = await run_loop([
            {"role": "system", "content": await system_prompt(request_type)},
            {"role": "user", "content": message + draft_text(draft)},
        ])

    failures = list(out["failures"])
    suggestion = None
    if request_type in ("duplicate_check", "writing_help"):
        try:
            suggestion = await make_suggestion(message, draft, out)
        except LLMError as e:
            print("제안 정리 실패:", e)          # 원문은 서버 로그에만
            failures.append({"tool": "제안 정리", "reason": "LLM_ERROR: 추천 제목·태그를 만들지 못했습니다"})

    answer = out["final_message"].strip() or "답변을 만들지 못했어요."
    missing = [f for f in failures if f["tool"] not in answer]
    if missing:
        answer += "\n\n실패한 작업: " + "; ".join(f"{f['tool']} ({f['reason']})" for f in missing)

    response = {
        "run_id": run_id,
        "request_type": request_type,
        "answer": answer,
        "tools_used": out["tools_used"],
        "failures": failures,
        "references": collect_references(out["steps"]),
        "suggestion": suggestion,
        "study_path": last_data(out["steps"], "study_path") or [],
    }

    await get_db().agent_logs.insert_one({
        "run_id": run_id,
        "request": message,
        "draft": draft,
        "request_type": request_type,
        "forced": forced,
        "steps": [{"tool": s["tool"], "args": s["args"], "ok": s["ok"],
                   "result": summarize_data(s.get("data")), "error": s["error"]} for s in out["steps"]],
        "tools_used": out["tools_used"],
        "failures": failures,
        "final_answer": answer,
        "suggestion": suggestion,
        "created_at": now_iso(),
    })
    return response
