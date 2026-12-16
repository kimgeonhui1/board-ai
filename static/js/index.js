// =====================================================================
// index.js : index.html 한 장이 "홈"과 "섹션 목록" 두 화면을 맡는다.
//   - 주소가 /              → renderHome()    (섹션 색인 9줄)
//   - 주소가 /?section=os   → renderSection() (OS 섹션 제목, 탭, 글 목록)
// 이 파일은 html 맨 아래 <script>로 불러오기 때문에,
// 실행되는 시점에는 html 태그들이 이미 다 만들어져 있다.
// =====================================================================


// ---------------------------------------------------------------------
// makeLink(href, text) : <a href="주소">글자</a> 태그를 하나 만들어 돌려준다.
//   href : 눌렀을 때 갈 주소 (예: "/?section=os")
//   text : 화면에 보일 글자 (예: "OS")
// 링크 만들 일이 계속 나오니까 함수 하나로 묶어 두었다.
// ---------------------------------------------------------------------
function makeLink(href, text) {
    // document : 지금 열려 있는 html 문서 전체를 가리키는 객체
    // createElement("a") : <a> 태그 만들기
    const a = document.createElement("a");

    // .href : <a> 태그의 링크 주소 속성. html의 <a href="...">와 같음
    a.href = href;

    // .textContent : 태그 안에 들어갈 "글자". 글자 그대로만 들어가서
    // 데이터에 <script> 같은 태그가 섞여 있어도 실행되지 않음 (XSS 방지)
    // 그래서 사용자/AI가 쓴 내용은 항상 textContent로 넣음 (innerHTML 금지)
    a.textContent = text;

    // 만든 태그 return
    return a;
}


// ---------------------------------------------------------------------
// renderHome() : 홈 화면의 섹션 색인(#section-index)에 섹션 9줄을 그림
//   한 줄 = [섹션 이름 링크] [키워드 글 링크들] [글 수]
//   "다뤄주세요"(request) 섹션은 홈 맨 아래 링크가 따로 맡으니 여기서는 뺌
//
// ---------------------------------------------------------------------
async function renderHome() {
    // fetch("/api/sections") : 서버(app.py)에 GET 요청을 보낸다. 결과는 "응답 객체".
    // .json() : 응답 본문(JSON 글자)을 자바스크립트 배열/객체로 바꾼다.
    // await : 둘 다 시간이 걸리는 작업이라 끝날 때까지 기다린다. 그래서 await가 두 번.
    // sections 예: [{id: "cs", name: "CS 기초", count: 7}, ...]
    const sections = await (await fetch("/api/sections")).json();
    // posts 예: [{id: "...", title: "...", section: "os", keyword: "TLB", ...}, ...]
    const posts = await (await fetch("/api/posts")).json();

    // 실제 DB 글로 홈 미리보기 가로 노선도 그리기 (발표 3초 임팩트)
    renderRoutePreview(posts);

    // querySelector("#section-index") : html에서 id가 section-index인 태그를 찾는다.
    //   "#이름" = id로 찾기, ".이름" = class로 찾기, "div" = 태그 이름으로 찾기 (CSS 선택자와 같음)
    const index = document.querySelector("#section-index");

    // for (const s of sections) : 배열을 앞에서부터 하나씩 꺼내 s에 넣고 반복.
    //   파이썬 for s in sections: 와 같음 (of 를 써야 값이 나옴. in 은 번호가 나옴)
    for (const s of sections) {
        if (s.id === "request") continue;

        // filter : 배열에서 조건에 맞는 것만 골라 새 배열을 만든다.
        //   p => 조건  : "글 하나(p)를 받아서 조건 결과를 돌려주는" 짧은 함수 (화살표 함수)
        //   && : 그리고(and). p.keyword가 있는 글 = 키워드 글
        //   파이썬으로 치면 [p for p in posts if p["section"] == s["id"] and p.get("keyword")]
        const keywordPosts = posts.filter(p => p.section === s.id && p.keyword);

        // 한 줄을 담을 <div> 만들기
        const row = document.createElement("div");

        // 칸 1: 섹션 이름 링크. 누르면 /?section=cs 처럼 그 섹션 목록으로 간다.
        // append : 태그 안 맨 뒤에 자식으로 붙인다.
        row.append(makeLink("/?section=" + s.id, s.name));

        // 칸 2: 키워드 링크들을 담을 <div>. 키워드 글마다 링크를 하나씩 붙인다.
        // "문자열" + 값 : 글자 이어 붙이기. "/post.html?id=" + "abc" → "/post.html?id=abc"
        const keywords = document.createElement("div");
        for (const p of keywordPosts){
            keywords.append(makeLink("/post.html?id=" + p.id, p.keyword));
        }
        row.append(keywords);

        // 칸 3: 글 수. <span>은 글자 몇 개를 감싸는 작은 태그.
        const count = document.createElement("span");
        count.textContent = s.count;

        // 줄을 화면(#section-index)에 붙이고, 칸 3을 줄에 붙인다.
        // row는 이미 화면에 붙은 태그를 가리키므로, 붙인 뒤에 count를 넣어도 화면에 그대로 보인다.
        index.append(row);
        row.append(count);
    }
}


// 홈 질문창 아래 1줄 가로 노선도 프리뷰: 실제 DB 키워드의 선행 경로를 보여 준다
function renderRoutePreview(posts) {
    const box = document.querySelector("#route-preview");
    if (!box || !window.JungleUI) return;

    // 대표 키워드 후보 중 선행 개념이 2개 이상 이어지는 첫 경로를 고른다
    const preferred = ["페이지 폴트", "페이징", "Context Switching", "가상 메모리", "TLB"];
    let path = [];
    for (const kw of preferred) {
        const candidate = window.JungleUI.buildStudyPath(posts, kw);
        if (candidate.length >= 2) {
            path = candidate.slice(-4);
            break;
        }
    }
    if (path.length < 2) return;

    box.replaceChildren();

    const target = path[path.length - 1];

    const head = document.createElement("div");
    head.className = "preview-head";

    const label = document.createElement("span");
    const strong = document.createElement("strong");
    strong.textContent = "공부 경로 노선도";
    label.append(strong, " · 선행 개념부터 도착역까지");

    const askLink = makeLink(
        "/assistant.html?q=" + encodeURIComponent(target.keyword + "에 대해 알려줘"),
        "AI로 물어보기"
    );
    askLink.className = "preview-ask";

    head.append(label, askLink);

    const ol = document.createElement("ol");
    ol.className = "mini-route";

    for (const stop of path) {
        const li = document.createElement("li");
        const stopEl = stop.id ? document.createElement("a") : document.createElement("span");
        stopEl.className = "mini-stop";
        if (stop.id) {
            stopEl.href = "/post.html?id=" + encodeURIComponent(stop.id) + "&goal=" + encodeURIComponent(target.keyword);
        }

        const dot = document.createElement("span");
        dot.className = "mini-dot";
        dot.setAttribute("aria-hidden", "true");

        const name = document.createElement("span");
        name.textContent = stop.keyword;

        stopEl.append(dot, name);

        const sec = window.JungleUI.sectionLabel(stop.section);
        if (sec) {
            const secSpan = document.createElement("span");
            secSpan.className = "mini-sec";
            secSpan.textContent = sec;
            stopEl.append(secSpan);
        }

        li.append(stopEl);
        ol.append(li);
    }

    box.append(head, ol);
    box.hidden = false;
}


// ---------------------------------------------------------------------
// renderSection(sectionId) : 섹션 하나의 화면을 그린다.
//   sectionId : 주소에서 읽은 섹션 id (예: "os")
//   1) 홈을 숨기고 섹션 화면을 보이게
//   2) 제목에 섹션 이름
//   3) 모든 섹션으로 가는 탭 (지금 섹션에는 active 표시)
//   (4, 5단계: 글 목록은 아직)
// ---------------------------------------------------------------------
async function renderSection(sectionId){
    // .hidden : true면 숨김, false면 보임.
    document.querySelector('#home').hidden = true;
    document.querySelector('#section-view').hidden = false;

    // 세션 목록 받기
    const sections = await (await fetch("/api/sections")).json();

    // find : 조건에 맞는 "첫 번째 하나"를 돌려준다. 없으면 undefined.
    // filter는 맞는 것 전부를 배열로, find는 하나만
    const current = sections.find(s => s.id === sectionId);

    // if (current) : current가 있으면(= 존재하는 섹션이면) 실행.
    //   undefined, null, 0, "" 는 조건문으로 걸러짐
    // 없는 섹션(?section=abc)이면 제목을 바꾸지 않고 넘어감 
    if (current) {
        document.querySelector("#section-title").textContent = current.name;
    }

    // 탭을 넣을 칸(#sections) 찾기
    const tabs = document.querySelector("#sections");

    // 섹션마다 탭 링크 하나
    for (const s of sections){
        const link = makeLink("/?section=" + s.id, s.name);

        // 지금 보고 있는 섹션의 탭이면 class="active"를 붙인다.
        // classList.add : 태그에 class를 추가. 모양은 나중에 CSS에서 .active로 꾸민다.
        if(s.id === sectionId) link.classList.add("active");

        tabs.append(link);
    }

    // 다뤄주세요 섹션이면 제목 줄 오른쪽에 "요청 글쓰기" 버튼
    // 제목(h1)과 버튼을 div.section-head 하나로 묶어서 CSS가 양쪽 끝으로 벌린다.
    // 글쓰기 화면이 ?section=request 를 읽어서 섹션을 미리 골라 둔다.
    if (sectionId === "request") {
        const navReq = document.querySelector('nav a[href="/?section=request"]');
        if (navReq) navReq.setAttribute("aria-current", "page");

        const title = document.querySelector("#section-title");
        const head = document.createElement("div");
        head.classList.add("section-head");
        title.before(head);            // 제목 바로 앞에 빈 div를 끼우고
        head.append(title);            // 제목을 그 안으로 옮김

        const writeLink = makeLink("/write.html?section=request", "요청 글쓰기");
        writeLink.classList.add("write-btn");   // 모양은 style.css의 .write-btn
        head.append(writeLink);
    }

    // 글 목록 요청을 보내고 응답 객체를 변수 res에 담기
    const res = await fetch("/api/posts?section=" + sectionId);

    const posts = await res.json();

    const list = document.querySelector("#post-list");

    if (!res.ok){
        const li = document.createElement("li");

        li.textContent = posts.error.message;

        list.append(li);

        return;
    }

    if (posts.length ===0){
        const li = document.createElement("li");

        li.textContent = "아직 글이 없어요";

        list.append(li);

        return;
    }
    
    for (const p of posts){
        const li = document.createElement("li");

        li.append(makeLink("/post.html?id=" + p.id, p.title));

        const meta = document.createElement("div");

        meta.textContent = p.author + " · " + p.created_at.slice(0, 10) + " · 댓글 " + p.comment_count;

        li.append(meta);

        if (p.tags.length > 0){
            const tagBox = document.createElement("div");

            tagBox.textContent = p.tags.map(t => "#" + t).join(" ");

            li.append(tagBox);

        }

        list.append(li);

    }

}


// =====================================================================
// 시작: 주소를 보고 어느 화면을 그릴지 정함
// =====================================================================

// location.search : 주소에서 ? 뒤쪽. /?section=os 라면 "?section=os"
// new URLSearchParams(...) : 그 문자열을 읽기 쉬운 객체로 만든다. (new = 객체 생성)
const params = new URLSearchParams(location.search);

// .get("section") : section 값 꺼내기. 있으면 "os", 없으면 null
const section = params.get("section");

function startTyping(){
    const input = document.querySelector("#q");
    const sentences = [
        "페이지 폴트가 뭔지 알려줘",
        "TCP랑 UDP 차이가 뭐야?",
        "해시 함수에 대해 알려줘"
    ];

    if(matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    let sentenceIndex = 0;      // 몇번째 문장인지
    let charIndex = 0;          // 몇번째 글자인지
    let deleting = false;       // 지우는 중인지

    let cursorOn = true;

    function typeStep(){
        const text = sentences[sentenceIndex];
        if (deleting) charIndex -= 1;
        else charIndex += 1;

        cursorOn = true;

        input.placeholder = text.slice(0, charIndex) + (cursorOn ? "|" : "");

        let delay = deleting ? 50 : 100;
        if (!deleting && charIndex === text.length){
            deleting = true;
            delay = 1500;
        }else if(deleting && charIndex === 0){
            deleting = false;
            sentenceIndex = (sentenceIndex + 1) % sentences.length;
        }
        setTimeout(typeStep, delay);
    }

    typeStep();

    setInterval((cursor_On_Off), 500);

    function cursor_On_Off(){
        cursorOn = !cursorOn;
        input.placeholder = sentences[sentenceIndex].slice(0, charIndex) + (cursorOn ? "|" : "");
    }
}

// section이 있으면 섹션 화면, 없으면 홈
if (section){
    renderSection(section);
}else{
    renderHome();
    startTyping();
}