# AI 게시판 도우미 설계 (board-ai)

작성일: 2026-12-10

## 1. 의도와 이유

과제 원문 정리: [docs/assignment.md](../../assignment.md). tool 이름, API 경로, posts JSON, README 항목은 원문을 따른다.

정글 LLM 주차 개인 과제. 작은 게시판 위에 AI 도우미를 붙여서 게시글 데이터가 RAG 검색, MCP tool 호출, Agent 판단에 어떻게 쓰이는지 직접 구현하고 README로 설명한다. 웹 프레임워크 학습이 목적이 아니므로 게시판은 단순하게 둔다.

성공 기준:
- 브라우저에서 통합 시나리오("AI로 점검")를 시연할 수 있다.
- RAG, MCP, Agent 각 부분을 본인이 구현하고 동작 원리를 설명할 수 있다.
- README에 과제가 요구한 항목(테스트 질문 5개와 결과, 배운 점, 한계점 등)이 모두 있다.

## 2. 목표 / 비목표 / 반목표

목표:
- 게시판 4개 화면: 목록, 상세(AI 요약 버튼), 작성(AI로 점검 버튼), AI 도우미
- 필수 API 6개 + 요약 API 1개
- seed 게시글 30개 이상: 정글 공부 키워드 정리 글 75개 + "다뤄주세요" 요청 글 10개
- 키워드 섹션 9개 + 요청 섹션 1개로 글을 나누고, 목록 화면에서 섹션을 고른다
- "다뤄주세요" 섹션: 사용자가 아직 정리 글이 없는 개념을 요청하고 댓글로 의견을 단다 (일반 글쓰기와 같은 기능, 섹션만 다름)
- 공부 경로 추천: 사용자 입력에서 모르는 개념을 찾고, 선행 관계를 따라 읽을 키워드 글을 순서대로 추천한다
- RAG: 문서화, chunk, embedding, top-k, 출처 포함 답변, 근거 부족 응답
- MCP tool 6개 (입력 검증, 오류 응답, 호출 로그 포함)
- Agent: 요청 유형 4가지 + 공부 경로(study_path) 분류, tool 호출 루프, 반복 제한, 실패 반영, 사용 tool 표시, 실행 로그

비목표:
- 회원가입/로그인, 게시글 수정/삭제, 페이지네이션, 배포
- SPA 라우팅 (페이지별 HTML + 링크로 충분, 필수 기능이 끝나고 시간이 남으면 검토)
- 사용자가 글을 쓸 때 선행 관계(prereqs) 입력 (선행 관계는 seed 키워드 글에만 있다)
- Agent 요청 유형 중 "운영자 보조", "주간 리포트"
- 웹 UI에서 실제 MCP 프로토콜 경유 (방식 1 선택, 아래 4장)
- 스트리밍 응답

반목표 (기술적으로 동작해도 실패로 본다):
- 핵심 AI 로직을 이해 없이 생성 코드로 채움
- 출처 없이 답하거나, 근거가 없는데 그럴듯하게 지어냄
- API 키가 커밋됨

## 3. 제약

- 기간: Day 1~5 (과제 일정표 기준)
- 스택(사용자 결정): FastAPI(2026-12-11 Flask에서 변경, 학습 목적), MongoDB(로컬, 이미 설치됨), HTML/CSS/JS + fetch, OpenAI API, numpy로 직접 구현한 벡터 검색
- UI 다듬기는 `impeccable` 스킬 사용 (Day 1 디자인 토큰, Day 5 마감 다듬기)
- 개인 GitHub 리포(kimgeonhui1/board-ai, private)에서 시작, 팀 리포 발표 후 개인 브랜치로 push. 팀 리포 main에는 push하지 않는다.
- 프로젝트는 리포 루트에 둔다(Claude 판단). 팀이 개인 폴더 구조를 정하면 Day 2 이전에 옮긴다.
- 학습 방식(사용자 결정): 핵심 AI 로직은 사용자가 직접 작성하고, 반복 코드는 Claude가 생성한다. 6장 참고.

## 4. 접근 방식

### MCP와 Agent 연결

| 방식 | 내용 | 장단점 |
|---|---|---|
| **1. 공유 함수 + 별도 MCP 서버 (선택)** | `tools.py`에 tool 함수와 검증/로그. `mcp_server.py`가 FastMCP로 노출. Agent는 같은 함수를 직접 호출. `scripts/mcp_client_test.py`가 stdio로 실제 MCP 호출을 검증 | 단순, 빠름. 웹 실행 경로는 MCP 프로토콜을 거치지 않음 |
| 2. Agent가 MCP 클라이언트 | 요청마다 MCP 서버를 subprocess로 띄우고 `list_tools`/`call_tool` | 웹에서도 실제 MCP 경유. async·프로세스 관리 부담, 요청당 약 1초 지연 |

사용자가 방식 1을 선택. 이유: 5일 안에 RAG와 Agent 루프에 시간을 쓰고, MCP는 클라이언트 테스트 스크립트로 시연.

### Agent 요청 유형 범위

| 안 | 내용 |
|---|---|
| **A. 필수 4가지 (선택)** | 게시판 질문 답변, 중복 글 확인, 글쓰기 보조, 댓글 요약 |
| B. A + 주간 리포트 | 날짜별 태그 집계 tool 추가 |
| C. 6가지 전부 | 논쟁 탐지 LLM tool 추가 |

사용자가 A를 선택.

### 공부 경로 추천 (2026-12-11 추가, 사용자 결정)

게시판 방향을 "정글 공부 키워드 게시판"으로 잡는다. 정글이 제공한 공부 키워드 목록을 섹션 9개로 나누고, 키워드마다 정리 글을 seed로 둔다. 사용자가 AI 도우미에 "문맥 교환이 왜 비싼지 모르겠어"처럼 입력하면 Agent가 모르는 개념을 찾고, 그 개념부터 먼저 알아야 할 키워드 글을 순서대로 추천한다.

| 안 | 내용 |
|---|---|
| **A. 선행 관계는 데이터, 순서는 코드 (선택)** | 키워드 글마다 `prereqs`(직접 선행 키워드 0~2개)를 seed에 넣고, 위상 정렬로 읽을 순서를 만든다. LLM은 "모르는 키워드"만 고른다 |
| B. LLM이 순서까지 결정 | 구현은 짧지만 매번 결과가 달라지고, 순서의 근거를 설명할 수 없다 |

A를 선택. 이유: 같은 입력이면 같은 순서가 나오고, "왜 이 순서인가"를 데이터로 설명할 수 있다. 위상 정렬은 사용자가 알고리즘 주차에서 배운 내용이라 직접 구현 범위로 둔다.

섹션(고정 10개, id → 화면 이름): 키워드 섹션 `cs` CS 기초, `algo` 알고리즘/자료구조, `malloc` Malloc Lab, `network` 네트워크, `os` OS, `pintos` PintOS, `ai` AI, `db` DB, `common` 프로젝트 공통, 요청 섹션 `request` 다뤄주세요.

**2026-12-11 변경 (사용자 결정):** 질문/회고 글 32개를 빼고 "다뤄주세요" 요청 섹션을 더한다. 요청 글은 일반 글이며 별도 기능은 없다. 댓글 요약과 의견이 갈리는 흐름 같은 시연 데이터는 요청 글과 일부 키워드 글의 댓글이 맡는다.

### 벡터 저장소

numpy cosine 직접 구현(사용자 결정). 과제 명세의 "단순 벡터 검색" 선택지에 해당. chunk 100개 안팎 규모라 충분하고, 내부 동작을 코드로 보여줄 수 있다. 한계(전수 비교, 규모 확장 불가)는 README 한계점에 적는다.

## 5. 설계

### 5.1 구조

```
board-ai/
  app.py              # FastAPI 라우트, 정적 파일 서빙
  db.py               # pymongo 연결, 컬렉션 접근
  llm.py              # OpenAI chat/embedding 호출 래퍼
  rag.py              # 문서화, chunk, 인덱싱, top-k, 답변 생성
  tools.py            # tool 6개 + 입력 검증 + 오류 형식 + 호출 로그
  mcp_server.py       # FastMCP로 tools.py 노출
  agent.py            # 요청 분류 + tool 루프 + 실행 로그
  study.py            # 선행 관계를 따라 공부 순서 만들기 (위상 정렬)
  seed.py             # seed/posts.json 적재 + 전체 인덱싱
  seed/posts.json
  static/             # index.html, post.html, write.html, assistant.html, css, js
  scripts/
    mcp_client_test.py      # stdio MCP 클라이언트로 tool 호출 검증
    run_test_questions.py   # 테스트 질문 5개 실행, 결과를 파일로 저장
  tests/              # pytest
  .env.example
  requirements.txt
  README.md
```

### 5.2 데이터 (MongoDB, DB 이름은 `MONGO_DB`)

`posts`: 과제 명세 JSON 그대로. `_id`는 ObjectId, API 응답에서는 문자열 `id`로 변환.
```json
{ "title": "...", "body": "...", "author": "student01", "section": "os",
  "tags": ["RAG"], "comments": [{"author": "...", "body": "...", "created_at": "..."}],
  "created_at": "2026-08-05T09:30:00" }
```

과제 명세 필드에 `section`(필수, 10개 id 중 하나)을 더한다. 키워드 정리 글에는 `keyword`(고유한 짧은 이름, 예: `"Context Switching"`)와 `prereqs`(직접 선행 키워드 이름 목록)가 더 있다. 일반 글에는 두 필드가 없다.

`chunks`: `{post_id, post_title, chunk_index, text, embedding: [float]}`

`tool_logs`: `{tool, args, ok, error, duration_ms, created_at, source: "agent"|"mcp"|"api"}`

`agent_logs`: `{run_id, request, request_type, steps: [{tool, args, ok, result 요약, error}], tools_used, final_answer, created_at}`

시간은 ISO 문자열(초 단위, 로컬 시간)로 저장.

### 5.3 API

| Method | Path | 역할 |
|---|---|---|
| GET | /api/sections | 섹션 목록 `[{id, name, count}]` |
| GET | /api/posts | 목록 (최신순, body/comments 제외). `?section=os`로 섹션 필터, 없는 섹션이면 400 |
| GET | /api/posts/<id> | 상세 |
| POST | /api/posts | 작성 `{title, body, author, tags, section}` (section 없거나 목록 밖이면 400) |
| POST | /api/posts/<id>/comments | 댓글 `{author, body}` |
| POST | /api/posts/<id>/summarize | 상세 화면 AI 요약 (summarize_thread 호출) |
| POST | /api/rag/ask | `{question}` → `{answer, sources: [{id, title, score}], enough_evidence}` |
| POST | /api/agent/run | `{message, draft?: {title, body}}` → 5.6 응답 |

입력 오류는 400 + `{error: {code, message}}`, 없는 게시글은 404.

게시글 작성과 댓글 작성 시 해당 게시글을 재인덱싱(기존 chunk 삭제 후 재생성).

### 5.4 RAG

1. 문서화: 게시글 하나를 `제목 / 태그 / 본문 / 댓글(작성자: 내용)` 텍스트 하나로 만든다.
2. chunk: 문자 수 기준 고정 크기 + overlap. 초기값 size 500, overlap 100 (상수로 두고 실험).
3. embedding: OpenAI embedding 모델로 chunk마다 생성, `chunks`에 저장.
4. 검색: 질문 embedding과 전체 chunk embedding의 cosine 유사도를 numpy로 계산, 상위 k개(기본 5). 같은 게시글의 chunk는 게시글 단위로 묶어 최고 점수를 쓴다.
5. 근거 판정: 최고 점수가 임계값(초기 0.3, 실험으로 조정) 미만이면 LLM을 호출하지 않고 "관련 게시글이 부족해 답하기 어렵다"와 `enough_evidence: false` 반환.
6. 생성: 검색된 chunk를 `[post_id] 제목\n내용` 형식으로 context에 넣고, 시스템 프롬프트로 "context에 있는 내용만 쓰고 근거 게시글 ID를 표시, 없으면 모른다고 답하라"를 지시.
7. 응답에 `sources`(id, 제목, 점수)를 함께 반환해 화면에 참고 게시글 목록으로 표시.

### 5.5 Tool (tools.py, MCP와 Agent 공용)

| Tool | 입력 | 동작 |
|---|---|---|
| search_posts | keyword?, tag?, date_from?, date_to?, limit(기본 10, 최대 50) | MongoDB 조건 검색 (keyword는 제목/본문 대소문자 무시 regex). 최소 1개 조건 필요 |
| get_post | post_id | 본문과 댓글 반환 |
| summarize_thread | post_id | 게시글과 댓글 흐름을 LLM으로 요약 |
| suggest_tags | title, body | 기존 태그 목록을 참고해 LLM이 태그 3~5개 추천 |
| detect_duplicate | title, body | 벡터 검색으로 유사 게시글 상위 3개와 점수, 가능성(높음/중간/낮음, 점수 구간 기준) 반환 |
| rag_search | question, k? | RAG 4번 단계 결과(게시글 단위)만 반환 (답변 생성 없음) |
| study_path | keywords (1~5개) | 선행 관계를 따라 읽을 키워드 글을 순서대로 반환 `[{id, title, keyword, section}]`. 없는 키워드는 `NOT_FOUND` |

공통 규칙:
- 입력 검증: 필수값, 타입, 길이 상한(title 200자, body 5000자), post_id ObjectId 형식, 날짜 ISO 형식, limit 범위.
- 반환 형식: 성공 `{ok: true, data}`, 실패 `{ok: false, error: {code, message}}`. code 예: `INVALID_INPUT`, `NOT_FOUND`, `LLM_ERROR`, `INTERNAL`.
- 예외를 밖으로 던지지 않고 실패 형식으로 바꾼다.
- 모든 호출을 `tool_logs`에 기록.
- tool마다 OpenAI function calling용 JSON schema를 함께 정의 (Agent용). MCP 쪽은 FastMCP 함수 시그니처로 노출.

### 5.6 Agent

흐름:
1. **분류**: LLM에 JSON 출력으로 요청 유형을 받는다. `qa | duplicate_check | writing_help | thread_summary | study_path | unknown`. `draft`가 함께 오면("AI로 점검" 버튼) 분류를 건너뛰고 `duplicate_check`로 고정하고, 로그에 `forced`로 남긴다.
2. **루프**: 유형별 시스템 프롬프트와 tool 6개를 주고 OpenAI function calling 루프 실행.
   - 최대 반복 `MAX_STEPS = 6`.
   - 같은 tool을 같은 인자로 다시 부르면 실행하지 않고 "이미 같은 호출을 했다"는 오류 결과를 모델에 돌려준다. 같은 tool 호출이 총 3회를 넘으면 그 tool을 막는다.
   - tool 실패는 실패 결과를 모델에 그대로 넘기고 `failures`에 쌓는다.
   - 최대 반복에 도달하면 지금까지 결과로 최종 답변을 강제 생성.
3. **최종 답변**: 응답 JSON
```json
{ "run_id": "...", "request_type": "duplicate_check",
  "answer": "...", "tools_used": ["detect_duplicate", "get_post", "suggest_tags"],
  "failures": [{"tool": "...", "reason": "..."}],
  "references": [{"id": "...", "title": "..."}],
  "suggestion": { "duplicate_level": "high|medium|low", "action": "new_post|comment_existing",
                  "title": "...", "tags": ["..."] } }
```
   `suggestion`은 `duplicate_check`, `writing_help`에서만 채운다. `study_path` 유형은 응답에 `study_path: [{id, title, keyword, section}]`(읽을 순서)를 더한다. 이 유형의 시스템 프롬프트에는 키워드 이름 목록을 넣고, 모델이 `rag_search`로 관련 글을 확인한 뒤 모르는 키워드를 골라 `study_path` tool을 부르게 한다. 실패가 있으면 답변 본문에도 실패 이유를 적도록 시스템 프롬프트로 지시.
4. **로그**: 실행 전체를 `agent_logs`에 저장.

`unknown`이면 tool 없이 처리 가능한 요청 예시를 안내.

### 5.7 화면 (static, 페이지별 HTML + JS, fetch 사용)

- `index.html` 목록: 상단에 섹션 선택(전체 + 10개, 글 수 표시, "다뤄주세요"는 키워드 섹션과 구분해 배치). 제목, 섹션, 작성자, 태그, 작성일. 키워드 글은 표시를 구분. 글쓰기, AI 도우미 링크.
- `post.html?id=` 상세: 본문, 태그, 댓글 목록, 댓글 작성 폼, "AI 요약" 버튼과 요약 영역.
- `write.html` 작성: 섹션 선택(필수), 제목, 본문, 태그(쉼표 구분), 작성자 입력. "AI로 점검" 버튼 → `/api/agent/run`에 `draft` 전달 → 중복 가능성, 관련 게시글 링크, 새 글/기존 글 댓글 제안, 추천 제목, 추천 태그, 사용 tool 표시. 추천 제목/태그는 "적용" 버튼으로 입력칸에 반영. 저장 버튼.
- `assistant.html` AI 도우미: "무엇이든 물어보세요" 입력, 답변, 참고 게시글 목록, 사용 tool 목록. 기본은 `/api/agent/run` 호출. 공부 경로가 오면 "1. [OS] Context Switching"처럼 번호 매긴 목록으로 보여 주고, 각 항목은 상세 화면 링크.
- 사용자 입력과 LLM 출력은 모두 `textContent`로 렌더링(XSS 방지).
- 로딩 중 버튼 비활성화와 진행 표시, 실패 시 오류 메시지 표시.

### 5.8 seed 데이터

`seed/posts.json`. 두 종류:
- 키워드 정리 글 75개: 정글 공부 키워드 목록에서 섹션별로 골라 개념을 정리한 글. `keyword`, `prereqs` 포함. 작성자 `jungle_keywords`.
- "다뤄주세요" 요청 글 10개: 키워드 글이 아직 없는 개념(위상 정렬, SSD/HDD, Deep Copy, PintOS 파일 시스템 등)을 요청하는 글과 댓글.
- 시연용으로 일부러 포함:
  - 프로세스와 스레드, Context Switching 키워드 글 (통합 시나리오의 중복 판단용, Context Switching 글은 댓글 4개)
  - 댓글이 4개 이상인 글 4개 이상, 그중 1개는 의견이 갈리는 흐름 (댓글 요약용)
  - 쿠버네티스/오토스케일링 글 0개 (테스트 질문 5의 근거 부족용)

선행 관계 규칙: 직접 선행만 적는다("이걸 모르면 이 글을 못 읽는다" 수준), 글 하나당 0~2개, 대부분 같은 섹션 안. 모든 `prereqs` 이름은 실제 키워드 글을 가리키고, 사이클이 없어야 한다(seed 검증 스크립트로 확인).

`python seed.py`가 컬렉션을 비우고 적재한 뒤 전체 인덱싱.

### 5.9 설정 (.env, .env.example 커밋)

`OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, `OPENAI_EMBED_MODEL`, `MONGO_URI`(기본 `mongodb://localhost:27017`), `MONGO_DB`(기본 `board_ai`). 모델 이름은 구현 시점에 OpenAI 문서에서 확인해 기본값을 정한다.

## 6. 누가 무엇을 작성하나

사용자 직접 작성 (Claude는 함수 시그니처와 실패하는 테스트를 먼저 주고, 개념 설명, 작성 후 리뷰):
- `rag.py`: 게시글 → 문서 텍스트 변환, chunk 분할, cosine top-k, 근거 판정
- `tools.py`: 입력 검증 함수, 실패 형식으로 감싸는 공통 래퍼(검증 → 실행 → 로그)
- `agent.py`: tool 호출 루프, 반복 방지, 최대 반복, 실패 수집
- `study.py`: 선행 관계를 따라 공부 순서 만들기 (위상 정렬)

Claude 생성 (사용자는 읽고 이해):
- tool 6개의 본문(DB 조회, LLM 호출 부분), Agent의 분류 프롬프트와 최종 응답 조립
- FastAPI CRUD, DB 연결, LLM 래퍼, embedding 저장, 정적 화면, seed 데이터, MCP 서버 래핑, 스크립트, README 초안

계획 문서에는 사용자 작성 단계를 별도 단계로 두고, 그 단계에서 Claude는 코드를 쓰지 않는다.

**2026-12-10 변경 (사용자 결정):** 직접 작성 범위를 AI 영역 Python 코드 전체(`llm.py`, `rag.py`, `tools.py`, `mcp_server.py`, `agent.py`, MCP 클라이언트 테스트)로 넓힌다. Claude는 CRUD API, 화면, seed 데이터, AI 라우트 연결, 테스트 코드, README 초안을 맡는다.

## 7. 테스트

- pytest: chunk 경계와 overlap, cosine top-k 순서, 근거 부족 판정, tool 입력 검증과 오류 형식, Agent 반복 방지와 최대 반복(LLM을 가짜 객체로 대체).
- `scripts/mcp_client_test.py`: MCP 서버에 stdio로 접속해 `list_tools`와 tool 호출 3개 이상, 잘못된 입력 1개의 결과 출력.
- 테스트 질문 5개 (과제는 질문을 주지 않으므로 직접 정함, seed 데이터가 이 질문을 받쳐야 함):
  1. "프로세스와 스레드 차이를 설명한 글을 찾아줘" (qa, 근거 있음)
  2. 통합 시나리오 예시 입력 (duplicate_check, 중복 높음)
  3. "TCP 3-way handshake 질문 글을 쓰려는데 제목과 태그를 추천해줘" (writing_help)
  4. "<댓글 많은 글 ID> 게시글 댓글 흐름을 정리해줘" (thread_summary)
  5. "쿠버네티스 오토스케일링 설정 방법 알려줘" (qa, 관련 글 없음 → 근거 부족)
  6. (추가) "문맥 교환이 왜 비싼지 이해가 안 돼" (study_path, 프로세스와 스레드 등 선행 글이 Context Switching보다 먼저 나옴)
- `scripts/run_test_questions.py`: 테스트 질문 5개를 Agent/RAG로 실행하고 결과를 `docs/test-results.md`로 저장해 README에 옮긴다.
- 통합 시나리오는 `webapp-testing`(Playwright)으로 실행하고 스크린샷을 README에 넣는다.

## 8. 일정

| Day | 목표 |
|---|---|
| 1 | FastAPI + MongoDB CRUD API, 4개 화면, seed 데이터, impeccable로 디자인 토큰 |
| 2 | LLM 래퍼, 문서화와 chunk(직접), embedding 인덱싱 |
| 3 | top-k 검색과 근거 판정(직접), `/api/rag/ask`, AI 도우미 화면 연결 |
| 4 | 검증과 공통 래퍼(직접), tool 본문 6개, MCP 서버, 클라이언트 테스트 스크립트, AI 요약 버튼 |
| 5 | Agent 루프와 반복 방지(직접), AI로 점검 통합, 테스트 질문 실행, README, UI 마감 |

## 9. 구현자에게 맡기는 것

- CSS 디자인 세부 (impeccable 사용)
- 시스템 프롬프트 문구
- 중복 가능성 점수 구간과 RAG 임계값의 최종 값 (seed 데이터로 실험해 정함)
- 로그 컬렉션 인덱스 여부
