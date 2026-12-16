# =====================================================================
# README용 화면 스크린샷 -> docs/images/*.png
#
# 준비: 서버가 http://localhost:8000 에서 실행 중이어야 한다 (uvicorn app:app)
#       pip install playwright && python -m playwright install chromium
# 실행: .venv\Scripts\python scripts/take_screenshots.py
#
# 주의: 실제 Gemini를 쓴다 (AI로 점검 1번, AI 도우미 질문 1번). 글은 저장하지 않는다.
# =====================================================================

from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8000"
OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
EXAMPLE = "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?"
AI_WAIT = 180_000   # Gemini가 느릴 때 Agent 한 번에 1~2분 걸리기도 한다


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 900}, color_scheme="dark")

        # 1. 목록
        page.goto(BASE + "/")
        page.wait_for_load_state("networkidle")
        page.screenshot(path=OUT / "01-home.png")

        # 2~3. 글쓰기 -> AI로 점검 -> 추천 제목·태그 적용
        page.goto(BASE + "/write.html")
        page.wait_for_load_state("networkidle")
        page.fill("#f-body", EXAMPLE)
        page.click("#check-btn")
        page.wait_for_selector("#check-body", state="visible", timeout=AI_WAIT)
        page.screenshot(path=OUT / "02-write-check.png", full_page=True)
        page.click("#apply-title")
        page.click("#apply-tags")
        page.locator("#f-title").scroll_into_view_if_needed()
        page.screenshot(path=OUT / "03-write-applied.png")

        # 4. AI 도우미: 공부 경로
        page.goto(BASE + "/assistant.html?q=" + "문맥 교환이 왜 비싼지 이해가 안 돼")
        page.wait_for_selector("#answer.arrived", timeout=AI_WAIT)
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / "04-assistant-study-path.png", full_page=True)

        browser.close()
    print("저장:", OUT)


if __name__ == "__main__":
    main()
