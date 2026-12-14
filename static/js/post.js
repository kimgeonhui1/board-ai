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

// 주소에서 id값을 꺼내 id변수에 담음
const params = new URLSearchParams(location.search);
const id = params.get("id");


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
    sectionLink.textContent = post.section;                        

    const meta = document.querySelector("#meta");
    meta.textContent = post.author + " · " + post.created_at.slice(0, 10);

    const body = document.querySelector("#body");
    body.textContent = post.body;

    const tags = document.querySelector("#tags");
    tags.textContent = post.tags.map(t => "#" + t).join(" ");


    renderComments(post.comments);
    
    renderPath(post);
}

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
    if (!post.prereqs || post.prereqs.length === 0) return;
    const res = await fetch("/api/posts");

    if(!res.ok)    return;

    const posts = await res.json();

    const study_path = document.querySelector("#study-path");

    for (const name of post.prereqs){
        let found = posts.find(p => p.keyword === name);
    
        const li_1 = document.createElement("li");

        if(found){
            const a = document.createElement("a");
            a.href = "/post.html?id=" + found.id;
            a.textContent = name;
            li_1.append(a);
        }else{
            li_1.textContent = name;
        }

        study_path.append(li_1);
    }

    const li_2 = document.createElement("li");

    li_2.textContent = post.keyword;

    study_path.append(li_2);

    const path_box = document.querySelector("#path-box");
    path_box.hidden = false;

}

renderPost();