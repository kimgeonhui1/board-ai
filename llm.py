# =====================================================================
# OpenAI 호출 래퍼
# 나머지 코드(RAG, Agent, MCP)는 OpenAI를 직접 부르지 않고 이 파일의 chat(), embed()만 쓴다.
# -> 모델을 바꾸거나 에러 처리를 고칠 때 이 파일 하나만 고치면 됨
# =====================================================================

import os
import openai                 # 에러 클래스(openai.OpenAIError)를 쓰려고 모듈째로 가져옴
from openai import OpenAI     # API를 부르는 클라이언트 클래스
from dotenv import load_dotenv

# .env 파일을 읽어서 환경변수로 등록한다. (OPENAI_API_KEY, CHAT_MODEL, EMBED_MODEL)
# 이걸 OpenAI() 보다 먼저 해야 키를 찾을 수 있다.
load_dotenv()

# 클라이언트 = OpenAI 서버와 통신하는 객체. 키는 환경변수 OPENAI_API_KEY에서 알아서 읽는다.
# db.py의 AsyncMongoClient처럼 한 번만 만들고 계속 재사용한다.
client = OpenAI()

# 모델 이름도 코드에 박지 않고 .env에서 읽는다. 두 번째 인자는 .env에 없을 때 쓸 기본값.
CHAT_MODEL = os.getenv("CHAT_MODEL", "gemini-3.5-flash")
EMBED_MODEL = os.getenv("EMBED_MODEL", "gemini-embedding-001")            


# 우리 프로젝트 전용 에러.
# OpenAI 에러 종류(키 없음, 잔액 없음, 시간 초과 ...)가 많은데, 부르는 쪽은 이것 하나만 잡으면 되게 한다.
# Exception을 상속하면 그대로 raise / except 할 수 있는 에러 클래스가 된다. 안은 비워도 됨(pass).
class LLMError(Exception):
    pass


# ai에게 문장(임베딩한 숫자 벡터)을 보내 ai에게 답장을 받음
# ai가 원하는 함수를 호출 가능하게 함
def chat(messages, tools=None, json_mode=False):
    # API에 넘길 값을 dict로 모아 넘김
    kwargs = {"model": CHAT_MODEL, "messages": messages}

    # tools가 있을 때만 dict에 넣음
    if tools:
        kwargs["tools"] = tools                             

    # JSON으로만 답하게 하는 옵션
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    try:
        # ** = dict를 "이름=값" 인자로 풀어서 넘긴다.
        # create(**{"model": "a", "messages": m})  ==  create(model="a", messages=m)
        resp = client.chat.completions.create(**kwargs)
    except openai.OpenAIError as e:
        # OpenAI 에러를 우리 에러로 바꿔서 다시 던진다.
        # from e : 원래 에러도 같이 붙어 있어서, 디버깅할 때 진짜 원인을 볼 수 있다.
        raise LLMError(str(e)) from e                                   

    # 응답에는 후보 답(choices)이 여러 개 올 수 있는데 우리는 항상 첫 번째만 쓴다.
    msg = resp.choices[0].message

    # 모델이 부르겠다고 한 함수들을 우리 모양(dict)으로 바꾼다.
    # msg.tool_calls는 tool을 안 부르면 None이라서, "or []"로 빈 리스트로 바꿔 for가 안 터지게 한다.
    tool_calls = []
    for tc in msg.tool_calls or []:
        # tc.id                 : 이 호출의 번호. 나중에 결과를 돌려줄 때 짝을 맞추는 데 씀
        # tc.function.name      : 부를 함수 이름
        # tc.function.arguments : 인자. JSON "문자열" 그대로 둔다 (파싱은 부르는 쪽, Task 9에서)
        call = {"id": tc.id, "name": tc.function.name, "arguments": tc.function.arguments}
        # Gemini는 호출마다 thought_signature를 extra_content에 담아 준다.
        # 다음 요청의 assistant 메시지에 그대로 돌려주지 않으면 400 오류 -> 받은 그대로 보관
        extra = (tc.model_extra or {}).get("extra_content")
        if extra:
            call["extra_content"] = extra
        tool_calls.append(call)   

    return {"content": msg.content, "tool_calls": tool_calls}


# 임베딩 (문장을 숫자 벡터로 바꿈)
def embed(texts):
    # 보낼 문장이 없으면 바로 return
    if not texts:
        return []                                       

    try:
        resp = client.embeddings.create(model=EMBED_MODEL, input=texts)
    except openai.OpenAIError as e:
        # raise -> "여기서 에러를 일으켜라"는 함수
        raise LLMError(str(e)) from e                                   

    # resp.data = 문장마다 결과 하나씩 담김

    return [d.embedding for d in resp.data]
