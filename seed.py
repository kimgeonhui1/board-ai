import json
from dotenv import load_dotenv
from db import get_db
import asyncio
from rag import index_all

load_dotenv()

async def load_seed(path = "seed/posts.json"):
    # posts 컬렉션 비우기
    await get_db().posts.delete_many({})

    # JSON 파일 읽기
    with open(path, encoding='utf-8') as f:
        posts = json.load(f)

    # db에 넣기
    await get_db().posts.insert_many(posts)

    chunk_count = await index_all()
    print("chunks:", chunk_count)

    # db에 넣은 posts 수 return
    return len(posts)

if __name__ == "__main__":
    # asyncio.run은 이벤트 루프를 하나 만들어서 async 함수를 끝까지 실행
    print(asyncio.run(load_seed()))