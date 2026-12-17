# 정글 공부 키워드 게시판 (board-ai)

크래프톤 정글에서 공부하는 키워드를 정리하는 게시판이다. 그 위에 AI 도우미를 붙였다.
게시글 데이터가 RAG 검색, MCP tool 호출, Agent의 판단에 어떻게 쓰이는지 보여 주는 것이 목표다.

- 키워드 섹션 9개(CS 기초, 알고리즘/자료구조, Malloc Lab, 네트워크, OS, PintOS, AI, DB, 프로젝트 공통)와 "다뤄주세요" 요청 섹션 1개
- 키워드 글 75개, 요청 글 10개를 seed로 넣는다
- AI는 게시판 글에서만 답한다. 근거가 없으면 없다고 답하고, 억지로 끼워 맞추지 않는다
- 모르는 개념을 물으면 선행 개념부터 읽을 순서(공부 경로)를 노선도로 보여 준다

## 사용 기술

| 영역 | 기술 |
|---|---|
| 백엔드 | Python 3, FastAPI, uvicorn |
| DB | MongoDB (`pymongo`의 `AsyncMongoClient`) |
| LLM | Gemini (`gemini-3.5-flash`, `gemini-embedding-001`)를 OpenAI 호환 엔드포인트로 호출 (`openai` SDK) |
| 벡터 검색 | MongoDB에 임베딩 저장, numpy로 cosine 유사도 계산 |
| MCP | `mcp` Python SDK (`MCPServer`, stdio) |
| 프론트 | 바닐라 HTML/CSS/JS (`fetch`) |
| 테스트 | pytest, FastAPI `TestClient` (LLM은 가짜 객체로 대체) |

## 실행 방법

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # 그다음 .env에 API 키를 넣는다
python seed.py                # 글 85개를 넣고 RAG 인덱스를 만든다 (임베딩 API 호출)
uvicorn app:app --reload      # http://localhost:8000
```

MongoDB가 `localhost:27017`에서 실행 중이어야 한다.

### 환경 변수 (`.env`, 커밋하지 않음)

| 이름 | 설명 | 예시 |
|---|---|---|
| `MONGO_URI` | MongoDB 주소 | `mongodb://localhost:27017` |
| `MONGO_DB` | DB 이름 (테스트는 `board_ai_test`를 쓴다) | `board_ai` |
| `OPENAI_API_KEY` | Gemini API 키 | |
| `OPENAI_BASE_URL` | OpenAI 호환 엔드포인트 | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `CHAT_MODEL` | 답변 모델 | `gemini-3.5-flash` |
| `EMBED_MODEL` | 임베딩 모델 | `gemini-embedding-001` |

### 테스트와 스크립트

```powershell
.venv\Scripts\python -m pytest -v                    # 126개, 실제 API를 부르지 않는다
.venv\Scripts\python scripts/mcp_client_test.py      # MCP 서버에 stdio로 접속해 tool 호출
.venv\Scripts\python scripts/run_test_questions.py   # 테스트 질문 6개 -> docs/test-results.md
.venv\Scripts\python scripts/take_screenshots.py     # 화면 스크린샷 -> docs/images (서버 실행 중, playwright 필요)
```

## 웹 화면

| 화면 | 주소 | 내용 |
|---|---|---|
| 목록 | `/` | 섹션 선택(글 수 표시), 제목·섹션·태그·작성일. 키워드 글은 따로 표시 |
| 상세 | `/post.html?id=` | 본문, 태그, 댓글과 댓글 작성, "AI 요약" 버튼, 이 키워드의 선행 개념 노선도 |
| 글쓰기 | `/write.html` | 섹션, 제목, 본문, 태그, 작성자. "AI로 점검"을 누르면 중복 가능성, 관련 글, 추천 제목·태그가 나온다. 추천 값은 "적용" 버튼으로 입력칸에 넣는다 |
| AI 도우미 | `/assistant.html` | 자유 질문. 답변, 참고 게시글, 사용한 tool, 공부 경로 노선도 |

![목록 화면](docs/images/01-home.png)

사용자 입력과 LLM 출력은 모두 `textContent`로 넣는다. `innerHTML`에 데이터를 넣지 않는다 (XSS 방지).

## API 목록

오류 형식은 모두 `{"error": {"code": "...", "message": "..."}}`이다. 입력 오류는 400, 없는 글은 404, LLM 오류는 502를 돌려준다.

| Method | 경로 | 설명 |
|---|---|---|
| GET | `/api/posts?section=` | 글 목록 (최신순, 본문 제외, 댓글 수 포함) |
| GET | `/api/posts/{id}` | 글 상세 (본문, 댓글) |
| POST | `/api/posts` | 글 작성 `{section, title, body, tags, author}` |
| POST | `/api/posts/{id}/comments` | 댓글 작성 `{author, body}` |
| GET | `/api/sections` | 섹션 목록과 글 수 |
| POST | `/api/rag/ask` | RAG 질문 답변 `{question}` |
| POST | `/api/posts/{id}/summarize` | 글과 댓글 AI 요약 (`summarize_thread` tool) |
| POST | `/api/agent/run` | Agent 실행 `{message, draft?}` |

글이나 댓글을 저장하면 그 글의 RAG 조각을 바로 다시 만든다.

## 데이터 구조 (MongoDB)

```js
// posts: 과제 명세 필드 + section. 키워드 글은 keyword, prereqs(직접 선행 키워드)를 더 가진다
{ title, body, author, section: "os", tags: ["OS"], keyword: "Context Switching",
  prereqs: ["프로세스와 스레드", "캐시"], comments: [{ author, body, created_at }], created_at }

// chunks: RAG 조각
{ post_id, post_title, chunk_index, text, embedding: [float] }

// tool_logs: tool 호출마다 1건 (agent / mcp / api 어디서 불렀는지 source로 구분)
{ tool, args, ok, error, duration_ms, created_at, source }

// agent_logs: Agent 실행마다 1건
{ run_id, request, draft, request_type, forced, steps: [{ tool, args, ok, result(요약), error }],
  tools_used, failures, final_answer, suggestion, created_at }
```

시간은 초 단위 ISO 문자열(로컬 시간)로 저장한다.

## RAG 구현 방식

```mermaid
flowchart LR
  A[게시글 + 댓글] --> B[문서 문자열]
  B --> C[500자 조각, 100자 겹침]
  C --> D[임베딩]
  D --> E[(chunks)]
  Q[질문] --> QE[질문 임베딩]
  QE --> S[cosine 유사도로 전체 조각과 비교]
  E --> S
  S --> T[글 단위로 중복 제거, 상위 5개]
  T --> J{최고 점수 >= 0.65?}
  J -- 아니오 --> N[게시판에 관련 글이 없다고 답함]
  J -- 예 --> L[근거 글 번호를 붙여 LLM에 전달]
  L --> R["답변 + 인용 번호 [1] + 참고 게시글"]
```

- 문서화: 제목, 섹션, 태그, 본문, 댓글을 하나의 문자열로 만든다 (`rag.post_to_document`).
- 분할: 500자 조각, 이웃 조각과 100자 겹침 (`rag.split_chunks`).
- 검색: 질문 임베딩과 모든 조각의 cosine 유사도를 numpy로 계산한다. 같은 글의 조각이 여러 개 걸리면 가장 높은 것 하나만 쓴다.
- 근거 판정: 최고 점수가 `MIN_SCORE = 0.65`보다 낮으면 LLM을 부르지 않고 "근거 없음"으로 답한다. 0.65는 실제 질문으로 점수를 보며 정했다.
- "다뤄주세요" 글은 "이 개념을 써 달라"는 요청이라 근거에서 뺀다.
- 답변은 근거로 쓴 글 번호를 `[1]`처럼 붙인다. 화면에서 번호를 누르면 그 참고 글로 이동한다.

## MCP tool 목록

tool 함수, 입력 검증, 오류 변환, 호출 로그는 `tools.py` 한 곳에 있다. `mcp_server.py`(MCP 서버)와 Agent, 웹 API가 같은 함수를 쓴다.

| tool | 입력 | 하는 일 |
|---|---|---|
| `search_posts` | `keyword`, `tag`, `date_from`, `date_to`, `limit` (하나 이상) | 글자 일치 검색 |
| `get_post` | `post_id` | 글 본문과 댓글 전체 |
| `summarize_thread` | `post_id` | 글과 댓글을 3~5문장으로 요약 (LLM) |
| `suggest_tags` | `title`, `body` | 태그 3~5개 추천, 기존 태그 우선 (LLM) |
| `detect_duplicate` | `title`, `body` | 비슷한 글 후보 3개와 중복 가능성 high/medium/low |
| `rag_search` | `question`, `k` | 의미 검색으로 관련 조각 찾기 |
| `study_path` | `keywords` (1~5개) | 선행 개념부터 읽을 순서 (위상 정렬) |

- 결과 형식: 성공 `{"ok": true, "data": ...}`, 실패 `{"ok": false, "error": {"code", "message"}}`
- 오류 코드: `INVALID_INPUT`, `NOT_FOUND`, `UNKNOWN_TOOL`, `LLM_ERROR`, `INTERNAL`
- LLM 오류 원문에는 키나 쿼터 정보가 섞일 수 있다. 그래서 원문은 서버 로그에만 남기고, 결과에는 고정 문구만 넣는다.
- 공부 경로: 키워드 글마다 `prereqs`가 있다. `study.build_path`가 Kahn 알고리즘으로 위상 정렬하므로, 같은 입력이면 항상 같은 순서가 나온다.

MCP 클라이언트 확인(`scripts/mcp_client_test.py`): tool 목록 7개를 받는다. `search_posts`, `get_post`, `suggest_tags`는 성공하고, `get_post("abc")`는 `INVALID_INPUT`으로 실패한다.

## Agent 처리 흐름

```mermaid
flowchart TD
  M[요청 message, 초안 draft] --> D{draft가 있나?}
  D -- 예 --> F[duplicate_check로 고정, 로그에 forced]
  D -- 아니오 --> C[LLM 분류 JSON: qa, duplicate_check, writing_help, thread_summary, study_path, unknown]
  C -- unknown --> U[tool 없이 가능한 요청 예시 안내]
  C --> P[유형별 지시문]
  F --> P
  P --> L[run_loop: LLM이 tool 선택]
  L --> G{같은 호출 반복? tool당 3번 초과?}
  G -- 예 --> B[실행하지 않고 실패 결과를 LLM에 전달]
  G -- 아니오 --> X[run_tool 실행, tool_logs 기록]
  B --> L
  X --> L
  L -- tool 호출 없음 또는 최대 5번 --> A[최종 답변]
  A --> S[duplicate_check, writing_help: 추천 제목·태그 JSON 정리]
  S --> R[응답: 답변, 사용 tool, 실패, 참고 게시글, 제안, 공부 경로]
  R --> LOG[(agent_logs)]
```

- 요청 유형 분류: LLM이 JSON으로 유형을 고른다. 목록 밖 값이나 깨진 JSON이면 `unknown`으로 처리한다.
- 최대 반복: `MAX_STEPS = 5`. 다 쓰면 tool 없이 "지금까지 결과로 답하라"고 한 번 더 부른다.
- 반복 방지: 같은 tool을 같은 인자로 다시 부르면 실행하지 않고 `REPEATED_CALL`을 돌려준다. 한 tool은 3번까지만 실행하고 넘으면 `TOOL_LIMIT`이다.
- 실패 반영: 실패한 tool과 이유를 `failures`에 쌓는다. 답변에 그 tool 이름이 없으면 답변 끝에 직접 붙인다.
- 참고 게시글: LLM에게 받지 않고 tool 결과에서 모은다. 그래서 없는 글 id를 지어낼 수 없다. 점수가 근거 기준보다 낮은 글은 뺀다.
- 중복 가능성은 LLM의 말보다 `detect_duplicate`가 계산한 값을 쓴다.
- 로그: 실행마다 `agent_logs`에 단계별 tool, 인자, 결과 요약, 오류를 저장한다.

## 통합 시나리오 실행 결과

글쓰기 화면 본문에 과제 예시 입력을 넣고 "AI로 점검"을 눌렀다.

> 프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다. 이 질문을 게시판에 올려도 될까요?

| 출력 항목 | 결과 |
|---|---|
| 중복 가능성 | 높음 |
| 관련 게시글 | Context Switching (문맥 교환), 프로세스와 스레드 |
| 제안 | 새 글보다 Context Switching 글에 댓글로 묻기 |
| 추천 제목 | 프로세스와 스레드의 문맥 교환 비용 차이가 궁금합니다 |
| 추천 태그 | 프로세스, 스레드, 문맥교환, 운영체제 |
| 사용한 tool | `detect_duplicate`, `get_post`, `suggest_tags` |

"적용" 버튼을 누르면 추천 제목과 태그가 입력칸에 들어간다. 한 번 점검하는 데 10~40초 걸렸다.

| AI로 점검 결과 | 추천 제목·태그 적용 후 |
|---|---|
| ![AI로 점검 결과](docs/images/02-write-check.png) | ![적용 후](docs/images/03-write-applied.png) |

AI 도우미에서 "문맥 교환이 왜 비싼지 이해가 안 돼"라고 물으면 공부 경로 노선도가 나온다.

![AI 도우미 공부 경로](docs/images/04-assistant-study-path.png)

## 테스트 질문과 결과

전체 결과(답변 원문 포함)는 [docs/test-results.md](docs/test-results.md)에 있다.

| # | 질문 | 기대 | 분류 | 사용한 tool | 결과 |
|---|---|---|---|---|---|
| 1 | 프로세스와 스레드 차이를 설명한 글을 찾아줘 | qa, 근거 있음 | qa | `rag_search` | "프로세스와 스레드" 글로 답함 |
| 2 | (글쓰기 "AI로 점검") 과제 예시 입력 | duplicate_check, 중복 높음 | duplicate_check | `detect_duplicate`, `get_post`, `suggest_tags` | 중복 high, 기존 글에 댓글 권장, 추천 제목·태그 |
| 3 | TCP 3-way handshake 질문 글을 쓰려는데 제목과 태그를 추천해줘 | writing_help | writing_help | `suggest_tags`, `rag_search` | 추천 제목, 태그 TCP·네트워크·전송계층, 참고 글 "TCP와 UDP" |
| 4 | '(댓글이 가장 많은 글)' 게시글 댓글 흐름을 정리해줘 | thread_summary | thread_summary | `search_posts`, `summarize_thread` | 의견이 갈린 흐름과 절충안을 요약 |
| 5 | 쿠버네티스 오토스케일링 설정 방법 알려줘 | 관련 글 없음 | qa | `rag_search` | "게시판에 관련 글이 없다", 참고 게시글 없음 |
| 6 | 문맥 교환이 왜 비싼지 이해가 안 돼 | study_path | study_path | `rag_search`, `study_path` | 메모리 구조 → … → 프로세스와 스레드 → Context Switching → … → TLB |

## 구현하며 배운 점

### LLM은 글을 받아 글을 돌려줄 뿐이다

LLM은 텍스트를 받아 텍스트를 내놓는 것 이상을 하지 못한다. DB 검색이나 함수 실행은 LLM이 하지 않는다. 내 코드가 해서 결과를 텍스트로 넘겨 줘야 한다. 이걸 이해하고 나니 RAG, tool, MCP, Agent가 모두 "LLM에게 무엇을 어떤 모양으로 넘기고, 돌아온 요청을 누가 실행하나"의 문제로 보였다.

### RAG

- RAG는 답하기 전에 근거를 먼저 찾아 붙이는 것이다. 게시글을 500자 조각(100자 겹침)으로 자르고 임베딩해 두면, 질문과 뜻이 가까운 조각을 cosine 유사도로 찾을 수 있다. 단어가 정확히 같지 않아도 찾는다.
- "없으면 없다고" 답하게 하는 기준은 감으로 정할 수 없었다. 실제 질문으로 점수를 재 보니 관련 질문은 0.70~0.87, 관계없는 질문은 0.52~0.61이 나왔다. 그래서 `MIN_SCORE`를 0.65로 정했다. 기준보다 낮으면 LLM을 아예 부르지 않는다.
- 데이터의 성격도 근거 품질에 영향을 준다. "다뤄주세요" 글은 "이 개념을 써 주세요"라는 요청이라 개념 이름이 많이 들어 있지만 답의 근거는 아니다. 그래서 검색 대상에서 뺐다.

### tool과 MCP

- tool은 "실행할 함수 + LLM에게 보여 줄 설명서(schema)"다. LLM은 "이 tool을 이 인자로 불러 달라"고 요청만 하고, 실제 실행은 내 코드가 한다.
- 입력 검증을 직접 짜면서 함정을 여럿 만났다. 파이썬에서는 `True`도 `int`라서 bool을 먼저 걸러야 했다. 길이는 `strip()`한 뒤에 재야 했다. 잘못된 ObjectId는 `ObjectId.is_valid`로 먼저 막아야 500 대신 400이 나간다.
- `run_tool` 하나에 JSON 파싱, 검증, 오류 코드 변환, 로그 저장을 모았다. 실패도 예외로 던지지 않고 결과 dict로 돌려주니, LLM이 실패 이유를 읽고 인자를 고쳐 다시 부를 수 있었다.
- 예상 못 한 오류의 내용과 LLM 오류 원문은 화면에 내보내지 않는다. DB 주소나 API 키·쿼터 정보가 섞일 수 있어서 서버 로그에만 남긴다.
- MCP는 같은 tool을 표준 프로토콜로 밖에 내놓는 방법이다. 함수를 `tools.py` 한 곳에 두니 웹 API, Agent, MCP 서버가 같은 검증과 로그를 공유했다. stdio 방식에서는 stdout이 통신 채널이라 `print`를 쓰면 안 된다는 것도 배웠다. 라이브러리 버전에 따라 API 이름이 바뀌기도 해서(`FastMCP` → `MCPServer`) 문서보다 설치된 코드를 먼저 확인해야 했다.

### Agent

- Agent는 "LLM이 tool을 고르고 → 내가 실행해서 결과를 돌려주고 → LLM이 다시 판단"하는 반복이다. assistant 메시지의 `tool_calls`와 tool 결과 메시지는 `tool_call_id`로 짝이 맞아야 한다. 실행하지 않고 막은 호출에도 결과 메시지를 꼭 붙여야 했다. 빠지면 다음 요청이 거절되고, LLM도 왜 막혔는지 모른다.
- 무한 반복은 규칙으로 막는다. 같은 호출 반복(`REPEATED_CALL`), tool당 3번 제한(`TOOL_LIMIT`), 최대 5번 왕복 뒤 강제 마무리. 같은 호출인지 볼 때 인자 문자열을 그대로 비교하면 공백만 다른 호출을 놓쳐서, JSON을 정규화해 비교했다.
- LLM에게 맡길 것과 코드로 정할 것을 나눴다. 참고 게시글은 tool 결과에서만 모아서 없는 글 id를 지어낼 수 없게 했다. 중복 가능성도 LLM의 말보다 `detect_duplicate`가 계산한 값을 믿는다. 공부 경로 순서는 LLM이 아니라 위상 정렬로 정한다.

### 공부 경로와 위상 정렬

키워드 글마다 직접 선행 개념(`prereqs`)을 넣고, 순서는 Kahn 알고리즘으로 만들었다. 먼저 목표 키워드에서 출발해 필요한 선행만 모으고(스택으로 DFS), 그것만 정렬한다. 같은 단계 안에서는 `heapq`로 이름순으로 꺼내서 같은 입력이면 늘 같은 순서가 나온다. 정렬이 끝났는데 결과 개수가 모은 개수보다 적으면 사이클이다. 알고리즘 주차에 배운 내용을 실제 서비스 기능에 처음 써 봤다.

### 가짜 테스트로는 못 잡는 문제

- LLM을 가짜 객체로 바꾼 테스트는 빠르고 돈이 들지 않지만, 실제 API에서만 나는 문제는 못 잡는다. tool을 한 번 부른 뒤 다음 요청이 400으로 실패했는데, Gemini가 tool 호출마다 주는 `thought_signature`를 그대로 돌려받아야 했기 때문이었다. 테스트는 전부 통과하고 있었다.
- 실제로 돌려 보니 분당 호출 한도(429)와 서버 과부하(503)도 만났다. tool 실패를 답변에 반영하는 로직이 실제로 필요하다는 걸 이때 확인했다.
- LLM 호출은 한 번에 2~5초, DB 조회는 수 ms였다. 그런데 동기 함수인 LLM 호출을 async 라우트에서 그대로 부르면 기다리는 동안 서버 전체가 멈춘다. `asyncio.to_thread`로 감싸서 해결했다.

### 그 밖에

- 사용자 입력과 LLM 출력은 모두 `textContent`로만 화면에 넣었다. LLM 출력도 신뢰할 수 없는 입력으로 다뤄야 한다.
- 테스트는 실제 DB(`board_ai`)를 건드리지 않게 `board_ai_test`를 따로 쓰고, 지우기 전에 DB 이름을 확인했다.

## 한계점과 개선 아이디어

- **전수 비교 벡터 검색**: 질문마다 모든 조각을 DB에서 읽어 numpy로 비교한다. 글이 수천 개가 되면 느려진다. MongoDB Atlas Vector Search나 FAISS 같은 벡터 인덱스로 바꿀 수 있다.
- **웹 경로는 MCP 프로토콜을 거치지 않음**: Agent와 웹 API는 `tools.py` 함수를 직접 부른다. MCP 프로토콜로 부르는 것은 `scripts/mcp_client_test.py`뿐이다. 요청마다 MCP 서버를 띄우는 비용을 피하려고 이렇게 했다.
- **글자 수 기준 조각 분할**: 500자로 자르므로 문장이나 문단 중간에서 끊길 수 있다. 문단이나 제목 단위로 자르면 검색 품질이 나아질 수 있다.
- **임계값 수동 조정**: `MIN_SCORE`, `DUP_HIGH`, `DUP_MEDIUM`은 실제 질문 몇 개로 정했다. 질문 세트를 만들어 수치로 조정할 수 있다.
- **응답 시간**: Agent는 LLM을 3~6번 부르므로 한 번에 10~40초 걸린다. 답변을 스트리밍하거나 진행 단계를 화면에 보여 주면 기다림이 덜할 것이다.
- **결과가 매번 다름**: 분류와 tool 선택을 LLM이 하므로 같은 질문에도 조금씩 다른 답이 나온다. 공부 경로 순서만은 위상 정렬이라 항상 같다.
- **로그인 없음**: 작성자는 입력한 이름 그대로다. 수정·삭제 기능도 없다.
