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

// 주소에서 id와 (노선도를 타고 왔다면) goal 값을 꺼냄
const params = new URLSearchParams(location.search);
const id = params.get("id");
const goal = params.get("goal");


// 이벤트 등록
const form = document.querySelector("#comment-form");
form.addEventListener("submit", async(e) => {e.preventDefault();
    const author = document.querySelector("#c-author");
    const body = document.querySelector("#c-body");

    const author_value = author.value;
    const body_value = body.value;
    
    const button = form.querySelector("button");
    button.disabled = true;


    const res = await fetch("/api/posts/" + id + "/comments", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({author: author_value, body: body_value}),
    });
    const data = await res.json();    

    button.disabled = false;

    const comment_error = document.querySelector("#comment-error");

    if(!res.ok){
        comment_error.textContent = data.error.message;
        
        return;
    }

    comment_error.textContent = "";
    body.value = "";

    renderComments(data.comments);

});


async function renderPost(){
    
    const res = await fetch("/api/posts/" + id);

    const post = await res.json();

    // console.log(post);

    if(!res.ok){
        const message = document.querySelector("#message");
        message.textContent = post.error.message;

        document.querySelector('#comments').hidden = true;
        
        return;
    }

    const title = document.querySelector("#title");
    
    title.textContent = post.title;
    document.title = post.title;

    const sectionLink = document.querySelector("#section-link");  
    sectionLink.href = "/?section=" + post.section;                
    sectionLink.textContent = window.JungleUI ? window.JungleUI.sectionLabel(post.section) : post.section;

    if (post.keyword && window.JungleUI) {
        window.JungleUI.markKeywordRead(post.keyword);
    }

    const meta = document.querySelector("#meta");
    meta.textContent = post.author + " · " + post.created_at.slice(0, 10);

    const body = document.querySelector("#body");
    body.textContent = post.body;

    const tags = document.querySelector("#tags");
    tags.textContent = post.tags.map(t => "#" + t).join(" ");


    renderComments(post.comments);
    
    renderPath(post);

    // 글을 불러온 뒤에만 요약 버튼을 쓸 수 있게
    document.querySelector("#summary-btn").disabled = false;
}

// AI 요약 버튼: 누르면 글 + 댓글 요약을 받아 버튼 아래에 보여 준다
document.querySelector("#summary-btn").addEventListener("click", async () => {
    const btn = document.querySelector("#summary-btn");
    const summary = document.querySelector("#summary");

    // 요청 중에는 버튼을 막아 두 번 눌리지 않게
    btn.disabled = true;
    btn.textContent = "요약하는 중...";
    summary.hidden = false;
    summary.classList.remove("is-error");
    summary.textContent = "";

    try {
        const res = await fetch("/api/posts/" + encodeURIComponent(id) + "/summarize", { method: "POST" });
        const data = await res.json().catch(() => null);   // 5xx가 JSON이 아니면 null

        if (!res.ok || !data) {
            summary.classList.add("is-error");
            summary.textContent = data && data.error ? data.error.message : "서버 오류로 요약하지 못했습니다";
            return;
        }
        // AI가 만든 글이라 textContent로만 넣는다 (innerHTML 금지)
        summary.textContent = data.summary;
    } catch {
        summary.classList.add("is-error");
        summary.textContent = "서버에 연결하지 못했습니다";
    } finally {
        btn.disabled = false;
        btn.textContent = "AI 요약";
    }
});

function renderComments(comments){
    const comment_title = document.querySelector("#comment-title");
    comment_title.textContent = "댓글 " + comments.length;

    // 댓글 list 가져오기
    const list = document.querySelector("#comment-list");

    // 가져온 댓글 list 비우기
    list.replaceChildren();

    if (comments.length === 0){
        const li = document.createElement("li");

        li.textContent = "첫 댓글을 남겨 보세요";
        
        list.append(li);    
        
        return;
    }

    for (const c of comments){
        const li = document.createElement("li");

        const div = document.createElement("div");

        div.textContent = c.author + " · " + c.created_at.slice(0, 10);

        li.append(div);

        const bodyDiv = document.createElement("div");
        bodyDiv.textContent = c.body;
        li.append(bodyDiv);

        list.append(li);

    }


}

async function renderPath(post){
    const hasPrereqs = Array.isArray(post.prereqs) && post.prereqs.length > 0;
    if (!post.keyword && !hasPrereqs) return;

    const res = await fetch("/api/posts");
    if(!res.ok) return;

    const posts = await res.json();
    const study_path = document.querySelector("#study-path");
    const path_box = document.querySelector("#path-box");
    const path_title = document.querySelector("#path-title");
    const path_sub = document.querySelector("#path-sub");

    // 1) 노선도를 타고 들어온 경우 (?goal=목표키워드): 전체 노선 + 이전/다음 역 바 표시
    let usedGoalRoute = false;
    if (goal && post.keyword && window.JungleUI) {
        const route = window.JungleUI.buildStudyPath(posts, goal);
        const curIdx = route.findIndex(s => s.id === post.id || s.keyword === post.keyword);

        if (route.length >= 2 && curIdx !== -1) {
            usedGoalRoute = true;
            if (path_title) path_title.textContent = goal + " 공부 경로";
            if (path_sub) path_sub.textContent = (curIdx + 1) + " / " + route.length + "역 · 선행 개념 순서";

            window.JungleUI.renderRouteList(study_path, route, {
                goal,
                currentId: post.id,
                currentKeyword: post.keyword,
            });
            path_box.hidden = false;

            renderRoutePager(route, curIdx, goal);

            // 도착역에 다다랐으면 이어서 더 볼 수 있는 심화 개념도 아래에 제안
            if (curIdx === route.length - 1) {
                renderNextConcepts(posts, post.keyword);
            }
        }
    }

    // 2) 일반 진입(직접 들어온 경우): 먼저 읽을 글 + 이어서 읽을 개념(후속 개념) 함께 제공
    if (!usedGoalRoute) {
        if (hasPrereqs && window.JungleUI) {
            const items = [];
            for (const name of post.prereqs){
                const found = posts.find(p => p.keyword === name);
                items.push({
                    id: found ? found.id : null,
                    keyword: name,
                    section: found ? found.section : "",
                });
            }
            items.push({
                id: post.id,
                keyword: post.keyword,
                section: post.section,
            });

            window.JungleUI.renderRouteList(study_path, items, {
                currentId: post.id,
                currentKeyword: post.keyword,
            });
            path_box.hidden = false;
        }

        if (post.keyword) {
            renderNextConcepts(posts, post.keyword);
        }
    }
}


// 노선도 진행 중 본문 아래 이전 역 / 다음 역 이동 바
function renderRoutePager(route, curIdx, goalName) {
    const pager = document.querySelector("#route-pager");
    if (!pager) return;
    pager.replaceChildren();

    const prev = curIdx > 0 ? route[curIdx - 1] : null;
    const next = curIdx < route.length - 1 ? route[curIdx + 1] : null;

    if (prev && prev.id) {
        const a = document.createElement("a");
        a.className = "pager-card pager-prev";
        a.href = "/post.html?id=" + encodeURIComponent(prev.id) + "&goal=" + encodeURIComponent(goalName);

        const dir = document.createElement("span");
        dir.className = "pager-dir";
        dir.textContent = "이전 역";

        const name = document.createElement("strong");
        name.textContent = prev.keyword;

        a.append(dir, name);
        pager.append(a);
    } else {
        const spacer = document.createElement("div");
        spacer.className = "pager-spacer";
        pager.append(spacer);
    }

    if (next && next.id) {
        const a = document.createElement("a");
        a.className = "pager-card pager-next";
        a.href = "/post.html?id=" + encodeURIComponent(next.id) + "&goal=" + encodeURIComponent(goalName);

        const dir = document.createElement("span");
        dir.className = "pager-dir";
        dir.textContent = curIdx + 1 === route.length - 1 ? "도착역으로 이동" : "다음 역";

        const name = document.createElement("strong");
        name.textContent = next.keyword;

        a.append(dir, name);
        pager.append(a);
    } else {
        const done = document.createElement("div");
        done.className = "pager-card pager-done";

        const dir = document.createElement("span");
        dir.className = "pager-dir";
        dir.textContent = "도착역 완료";

        const name = document.createElement("strong");
        name.textContent = goalName + " 경로 끝";

        done.append(dir, name);
        pager.append(done);
    }

    pager.hidden = false;
}


// 이 키워드를 선행 개념(prereqs)으로 삼는 다음 개념 목록
function renderNextConcepts(posts, keyword) {
    const box = document.querySelector("#next-box");
    const list = document.querySelector("#next-list");
    if (!box || !list || !keyword) return;

    const nextPosts = posts.filter(
        (p) => Array.isArray(p.prereqs) && p.prereqs.includes(keyword)
    );
    if (nextPosts.length === 0) return;

    list.replaceChildren();
    for (const p of nextPosts) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = "/post.html?id=" + encodeURIComponent(p.id);

        const title = document.createElement("span");
        title.className = "next-name";
        title.textContent = p.keyword || p.title;

        const sec = document.createElement("small");
        sec.className = "badge-section";
        sec.textContent = window.JungleUI ? window.JungleUI.sectionLabel(p.section) : (p.section || "");

        a.append(title, sec);
        li.append(a);
        list.append(li);
    }

    box.hidden = false;
}

renderPost();