import json
from dotenv import load_dotenv
from db import get_db

load_dotenv()

def load_seed(path = "seed/posts.json"):
    # posts 컬렉션 비우기
    get_db().posts.delete_many({})

    # JSON 파일 읽기
    with open(path, encoding='utf-8') as f:
        posts = json.load(f)

    # db에 넣기
    get_db().posts.insert_many(posts)

    # db에 넣은 posts 수 return
    return len(posts)

if __name__ == "__main__":
    print(load_seed())