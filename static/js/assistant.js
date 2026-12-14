const params = new URLSearchParams(location.search);
const q = params.get("q");

async function ask(q) {
    const status = document.querySelector("#status");
    let res;

    try{
        res = await fetch("/api/rag/ask", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({question: q}),
        });
    }
    catch(e){
        status.textContent = "서버에 연결할 수 없어요";
        return;
    }

    if (!res.ok) {
        const err = await res.json();      // {"error": {"code", "message"}}
        status.textContent = err.error.message;           // err 안에서 message 꺼내기
        return;
    }

    const data = await res.json();  

    const answer = document.querySelector("#answer");
    answer.textContent = data.answer;
    
    if (!data.enough_evidence){
        const a = document.createElement("a");
        a.href = "/?section=request"; 
        a.textContent = "다뤄주세요에 요청하기"

        const p = document.createElement("p");
        p.appendChild(a);
        answer.appendChild(p);
    }

    const sources = document.querySelector("#sources");
    
    for (const s of data.sources) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = "/post.html?id=" + s.id; 
        a.textContent = s.title;      // 글 제목
        li.appendChild(a);
        sources.appendChild(li);      // 화면의 ol(번호 목록)에 붙이기
    }


    status.textContent = "";
}

if (q) {
    const input = document.querySelector("#q");
    input.value = q;

    const status = document.querySelector("#status");
    status.textContent = "답변을 찾는 중...";

    ask(q)
}