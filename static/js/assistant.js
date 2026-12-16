// =====================================================================
// AI 도우미: 주소의 ?q=질문 을 /api/agent/run 으로 보내고 결과를 그린다
// agent가 요청 유형을 나누고 tool을 골라 부른다 (질문 답변, 중복 확인, 글쓰기 보조, 댓글 요약, 공부 순서)
// 데이터(답변, 글 제목)는 전부 textContent / append / createElement로만 넣는다
// innerHTML 금지: AI 답변이나 글 제목에 <script>가 섞여 와도 글자로만 보이게 (XSS 방지)
// =====================================================================

const params = new URLSearchParams(location.search);
const q = params.get("q");

// 게시판 글로 답할 수 있는 예시 질문 (홈 검색창 타이핑 문장과 같은 것)
const EXAMPLES = [
    "페이지 폴트가 뭔지 알려줘",
    "TCP랑 UDP 차이가 뭐야?",
    "문맥 교환이 왜 비싼지 모르겠어",
];

const result = document.querySelector("#result");
const answer = document.querySelector("#answer");
const statusBox = document.querySelector("#status");
const sources = document.querySelector("#sources");
const suggest = document.querySelector("#suggest");
const button = document.querySelector("form button");
const evidenceBadge = document.querySelector("#evidence-badge");
const routePanel = document.querySelector("#route-panel");
const studyPathEl = document.querySelector("#study-path");
const toolsEl = document.querySelector("#tools");

let cachedPosts = null;
let loadingFrameId = null;
let loadingState = null;

// 진행률에 맞춰 은은하게 바뀌는 안내 문구
function loadingMessageFor(pct) {
    if (pct < 35) return "게시판에서 관련 글을 찾는 중이에요";
    if (pct < 68) return "찾은 글의 근거를 확인하고 있어요";
    if (pct < 92) return "근거를 바탕으로 답변을 정리하고 있어요";
    return "답변을 마무리하고 있어요";
}

function stopLoadingAnimation() {
    if (loadingFrameId !== null) {
        cancelAnimationFrame(loadingFrameId);
        loadingFrameId = null;
    }
}

// 움직임 줄이기 설정을 켠 사용자에게는 부드러운 스크롤을 쓰지 않는다
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");


// 예시 질문 목록을 그리고 보여 준다 (질문이 없을 때, 근거가 없을 때)
function showExamples() {
    const list = document.querySelector("#examples");
    list.replaceChildren();

    for (const text of EXAMPLES) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = "/assistant.html?q=" + encodeURIComponent(text);   // 한글·공백·? 를 주소에 안전하게
        a.textContent = text;
        li.appendChild(a);
        list.appendChild(li);
    }

    suggest.hidden = false;
}


// 기다리는 동안: 끊기지 않고 99%까지 천천히 오르는 연속 프로그레스 바 + 버튼 잠금
function showLoading() {
    stopLoadingAnimation();

    result.hidden = false;
    suggest.hidden = true;
    sources.replaceChildren();
    if (toolsEl) toolsEl.textContent = "";
    if (evidenceBadge) evidenceBadge.hidden = true;
    if (routePanel) routePanel.hidden = true;
    if (studyPathEl) studyPathEl.replaceChildren();

    answer.replaceChildren();
    answer.setAttribute("aria-busy", "true");

    const wrap = document.createElement("div");
    wrap.className = "progress-wrap";
    wrap.setAttribute("role", "progressbar");
    wrap.setAttribute("aria-valuemin", "0");
    wrap.setAttribute("aria-valuemax", "100");
    wrap.setAttribute("aria-valuenow", "0");
    wrap.setAttribute("aria-label", "AI 답변 생성 진행률");

    const head = document.createElement("div");
    head.className = "progress-head";

    const stepEl = document.createElement("span");
    stepEl.className = "progress-step";
    stepEl.textContent = loadingMessageFor(0);

    const pctEl = document.createElement("span");
    pctEl.className = "progress-pct";
    pctEl.textContent = "0%";

    head.append(stepEl, pctEl);

    const track = document.createElement("div");
    track.className = "progress-track";

    const fill = document.createElement("div");
    fill.className = "progress-fill";
    fill.style.transition = "none";
    fill.style.transform = "scaleX(0)";
    track.append(fill);

    const hint = document.createElement("p");
    hint.className = "hint";
    hint.textContent = "보통 몇 초, 길면 20초쯤 걸려요.";

    wrap.append(head, track, hint);
    statusBox.replaceChildren(wrap);

    // 끊김 없이 일정한 속도로 오르다가 뒤쪽에서 천천히 감속해 99%에서 부드럽게 대기
    const startTime = performance.now();
    let lastShown = -1;
    let lastMsg = "";
    loadingState = { fill, pctEl, stepEl, wrap, pct: 0 };

    function calcProgress(sec) {
        if (sec <= 2.4) {
            return (sec / 2.4) * 82;                     // 0~2.4초: 0% -> 82%
        }
        if (sec <= 6.4) {
            return 82 + ((sec - 2.4) / 4) * 13;          // 2.4~6.4초: 82% -> 95%
        }
        return Math.min(99, 95 + ((sec - 6.4) / 5) * 4); // 6.4~11.4초: 95% -> 99%
    }

    function tick(now) {
        const elapsedSec = (now - startTime) / 1000;
        const pct = calcProgress(elapsedSec);
        if (loadingState) loadingState.pct = pct;
        fill.style.transform = "scaleX(" + (pct / 100) + ")";

        const shown = Math.min(99, Math.floor(pct));
        if (shown !== lastShown) {
            lastShown = shown;
            pctEl.textContent = shown + "%";
            wrap.setAttribute("aria-valuenow", String(shown));
        }

        const msg = loadingMessageFor(pct);
        if (msg !== lastMsg) {
            lastMsg = msg;
            stepEl.textContent = msg;
        }

        if (pct < 99) {
            loadingFrameId = requestAnimationFrame(tick);
        } else {
            loadingFrameId = null;
        }
    }

    loadingFrameId = requestAnimationFrame(tick);

    button.disabled = true;
    button.textContent = "찾는 중…";
}


// 응답 도착 시 현재 %에서 100%까지 짧고 부드럽게 채운 뒤 결과로 전환
function finishLoading() {
    stopLoadingAnimation();
    const state = loadingState;
    loadingState = null;

    if (!state || reduceMotion.matches) {
        return Promise.resolve();
    }

    const from = state.pct;
    const duration = 220;
    const start = performance.now();

    return new Promise((resolve) => {
        function glide(now) {
            const t = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - t, 3);
            const pct = from + (100 - from) * eased;

            state.fill.style.transform = "scaleX(" + (pct / 100) + ")";
            const shown = Math.round(pct);
            state.pctEl.textContent = shown + "%";
            state.wrap.setAttribute("aria-valuenow", String(shown));

            if (t < 1) {
                loadingFrameId = requestAnimationFrame(glide);
            } else {
                loadingFrameId = null;
                state.stepEl.textContent = "답변이 준비됐어요";
                setTimeout(resolve, 60);
            }
        }
        loadingFrameId = requestAnimationFrame(glide);
    });
}


function stopLoading() {
    stopLoadingAnimation();
    loadingState = null;
    answer.removeAttribute("aria-busy");
    button.disabled = false;
    button.textContent = "물어보기";
}


// 실패: 오류 문장 + 다시 시도 버튼
function showError(message) {
    answer.replaceChildren();

    const p = document.createElement("p");
    p.className = "error";
    p.textContent = message;

    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = "다시 시도";
    retry.addEventListener("click", () => ask(q));

    statusBox.replaceChildren(p, retry);
}


// 답변 문장을 그린다. 문장 속 [1], [2], [1, 2]는 참고 글로 가는 작은 번호 링크로 바꾼다.
// split에 괄호 ( ) 로 감싼 정규식을 주면 잘라낸 [1] 조각도 결과 배열에 남는다:
//   "예외다 [1]." -> ["예외다 ", "[1]", "."]
function renderAnswer(text, sourceCount) {
    answer.replaceChildren();

    for (const part of text.split(/(\[\d+(?:\s*,\s*\d+)*\])/)) {
        const match = part.match(/^\[(\d+(?:\s*,\s*\d+)*)\]$/);
        const nums = match ? match[1].split(",").map(n => Number(n.trim())) : [];

        // 일반 글자, 또는 참고 글에 없는 번호면 글자 그대로 (append(문자열) = 텍스트 노드, 안전)
        if (!match || nums.some(n => n < 1 || n > sourceCount)) {
            answer.append(part);
            continue;
        }

        for (const n of nums) {
            const a = document.createElement("a");
            a.className = "cite";
            a.href = "#source-" + n;
            a.textContent = n;
            a.setAttribute("aria-label", "참고 게시글 " + n + "번");
            a.addEventListener("click", (e) => {
                e.preventDefault();          // 주소 뒤에 #source-1이 붙어 뒤로가기 기록이 쌓이지 않게
                jumpToSource(n);
            });
            answer.appendChild(a);
        }
    }

    // 막대가 답으로 바뀌는 순간을 짧은 페이드인으로 (클래스를 뗐다 붙여야 매번 다시 재생됨)
    answer.classList.remove("arrived");
    void answer.offsetWidth;
    answer.classList.add("arrived");
}


// 인용 번호를 누르면 그 참고 글 줄로 이동하고, 줄 배경이 잠깐 비쳤다 사라진다
function jumpToSource(n) {
    const li = document.querySelector("#source-" + n);
    if (!li) return;

    li.scrollIntoView({ block: "center", behavior: reduceMotion.matches ? "auto" : "smooth" });
    li.querySelector("a").focus({ preventScroll: true });   // 키보드 사용자는 바로 Enter로 글을 열 수 있게

    li.classList.remove("flash");
    void li.offsetWidth;
    li.classList.add("flash");
}


// 참고 글 목록: 한 줄 = 번호 | 제목 링크 | 섹션 이름
function renderSources(list) {
    sources.replaceChildren();

    list.forEach((s, i) => {
        const li = document.createElement("li");
        li.id = "source-" + (i + 1);

        const num = document.createElement("span");
        num.className = "num";
        num.textContent = i + 1;

        const a = document.createElement("a");
        a.href = "/post.html?id=" + encodeURIComponent(s.id);
        a.textContent = s.title;

        const section = document.createElement("span");
        section.className = "section";
        section.textContent = window.JungleUI ? window.JungleUI.sectionLabel(s.section) : (s.section || "");

        li.append(num, a, section);
        sources.appendChild(li);
    });
}


// 공부 경로 노선도 패널 그리기
// 백엔드가 study_path를 주면 그대로 쓰고, 아직 없으면 참고 게시글 중 키워드 글의 선행 경로를 계산한다
async function renderStudyPathPanel(data) {
    if (!routePanel || !studyPathEl || !window.JungleUI) return;

    let items = [];
    if (Array.isArray(data.study_path) && data.study_path.length > 0) {
        items = data.study_path.map((s) => ({
            id: s.id || s.post_id || null,
            keyword: s.keyword || s.title || "",
            section: s.section || "",
        }));
    } else if (Array.isArray(data.references) && data.references.length > 0) {
        try {
            if (!cachedPosts) {
                const res = await fetch("/api/posts");
                if (res.ok) cachedPosts = await res.json();
            }
            if (Array.isArray(cachedPosts)) {
                const byId = new Map(cachedPosts.map((p) => [p.id, p]));
                // 참고 게시글 순서대로 선행 개념이 있는 첫 키워드 글 찾기
                for (const src of data.references) {
                    const full = byId.get(src.id);
                    if (full && full.keyword) {
                        const built = window.JungleUI.buildStudyPath(cachedPosts, full.keyword);
                        if (built.length >= 2) {
                            items = built;
                            break;
                        }
                    }
                }
            }
        } catch {
            // 노선도 보조 조회 실패 시 조용히 패널만 숨김
        }
    }

    if (items.length === 0) {
        routePanel.hidden = true;
        studyPathEl.replaceChildren();
        return;
    }

    const targetKeyword = items[items.length - 1].keyword;
    window.JungleUI.renderRouteList(studyPathEl, items, { goal: targetKeyword });
    routePanel.hidden = false;
}


// 근거 부족: 그 사실 + 다뤄주세요 요청 링크 + 예시 질문
function renderNoEvidence(text) {
    answer.replaceChildren(text);

    const p = document.createElement("p");
    p.className = "request";
    const a = document.createElement("a");
    a.href = "/write.html?section=request";
    a.textContent = "다뤄주세요에 요청하기";
    p.appendChild(a);
    answer.appendChild(p);

    showExamples();
}


async function ask(q) {
    showLoading();

    let res;
    let data;
    try {
        res = await fetch("/api/agent/run", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({message: q}),
        });
        // 성공이면 답, 실패면 {"error": {"code", "message"}}. 5xx가 JSON이 아니면 null
        data = await res.json().catch(() => null);
    }
    catch (e) {
        stopLoading();
        showError("서버에 연결할 수 없어요. 서버가 켜져 있는지 확인하고 다시 시도해 주세요.");
        return;
    }

    if (!res.ok || !data) {
        stopLoading();
        showError(data && data.error ? data.error.message : "서버 오류로 답변을 받지 못했어요.");
        return;
    }

    await finishLoading();
    stopLoading();
    statusBox.replaceChildren();

    // 질문 답변(qa)인데 참고 글이 없으면 게시판에 근거가 없는 답 -> 다뤄주세요 요청 안내
    // (글쓰기 보조·댓글 요약은 참고 글 없이도 정상 답이라 제외)
    if (data.request_type === "qa" && data.references.length === 0) {
        renderNoEvidence(data.answer);
    } else {
        renderAnswer(data.answer, 0);       // agent 답변엔 [n] 인용 번호가 없어 숫자 링크를 만들지 않음
    }
    if (data.request_type === "unknown") showExamples();

    renderSources(data.references);
    if (toolsEl) toolsEl.textContent = data.tools_used.length ? data.tools_used.join(", ") : "사용한 tool 없음";
    if (evidenceBadge && data.references.length > 0) {
        evidenceBadge.textContent = "게시판 글 " + data.references.length + "건 참고";
        evidenceBadge.hidden = false;
    }
    renderStudyPathPanel(data);
}


if (q) {
    document.querySelector("#q").value = q;
    ask(q);
} else {
    showExamples();
}

