# llm이 정상적으로 작동하는지 테스트하는 파일

import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llm import chat, embed, LLMError

try:
    # 1) chat: 메시지 하나 보내고 답 문장(content)만 출력
    answer = chat([{"role": "user", "content": "한 줄로 인사해"}])
    print("chat:", answer["content"])

    # 2) embed: 문장 하나를 벡터로 바꾸고, 그 벡터의 길이(차원 수)를 출력. 정상이면 3072
    vectors = embed(["테스트"])
    print("embed 차원:", len(vectors[0]))                 
except LLMError as e:
    print("LLMError:", e)
