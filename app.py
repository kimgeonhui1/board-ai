from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

# 앱 만들기
app = FastAPI()

# 정적 파일 연결
app.mount("/", StaticFiles(directory = "static", html = True), name = "static")