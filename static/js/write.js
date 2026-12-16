async function loadSections(){
    const sections = await (await fetch("/api/sections")).json();

    const select = document.querySelector("#f-section");

    for (const s of sections){
        const option = document.createElement("option");

        option.value = s.id;
        option.textContent = s.name;

        select.append(option);
    }

    // 주소에 ?section=request 같은 값이 있으면 그 섹션을 미리 골라 둔다.
    // <select>의 .value에 option의 value를 넣으면 그 항목이 선택된다.
    const wanted = new URLSearchParams(location.search).get("section");
    if (wanted) select.value = wanted;
}


const form = document.querySelector("#post-form");
form.addEventListener("submit", async (e) => { e.preventDefault(); 
    const section = document.querySelector("#f-section");
    const title = document.querySelector("#f-title");
    const body = document.querySelector("#f-body");
    const tags = document.querySelector("#f-tags");
    const author = document.querySelector("#f-author");

    const section_value = section.value;
    const title_value = title.value;
    const body_value = body.value;
    const tags_value = tags.value;
    const author_value = author.value;


    const btn = document.querySelector("#save-btn");
    btn.disabled = true;

    const res = await fetch("/api/posts", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({section: section_value, title: title_value, body: body_value, tags: tags_value, author: author_value}),
    });
    const data = await res.json();    

    btn.disabled = false;

    const form_error = document.querySelector("#form-error");

    if(!res.ok){
        form_error.textContent = data.error.message;
        
        return;
    }

    location.href = "/post.html?id=" + data.id;
});

loadSections();


// ---------------------------------------------------------------------
// "AI로 점검": 초안을 /api/agent/run에 draft로 보내 중복 가능성, 관련 글, 추천 제목·태그를 받는다
// 결과는 전부 textContent / createElement로만 넣는다 (AI 출력에 태그가 섞여 와도 글자로만 보이게)
// ---------------------------------------------------------------------
const checkBtn = document.querySelector("#check-btn");
const checkResult = document.querySelector("#check-result");
const checkStatus = document.querySelector("#check-status");
const checkBody = document.querySelector("#check-body");
let lastSuggestion = null;

const DUP_LABEL = {
    high: "중복 가능성 높음: 거의 같은 내용의 글이 있어요",
    medium: "중복 가능성 중간: 비슷한 글이 있어요",
    low: "중복 가능성 낮음: 비슷한 글이 거의 없어요",
};
const ACTION_LABEL = {
    new_post: "새 글로 올려도 좋아요",
    comment_existing: "새 글보다 관련 글에 댓글로 묻는 걸 추천해요",
};

function fillCheck(data) {
    const s = data.suggestion || {};
    document.querySelector("#check-dup").textContent = DUP_LABEL[s.duplicate_level] || "중복 가능성을 판단하지 못했어요";
    document.querySelector("#check-action").textContent = ACTION_LABEL[s.action] || "";
    document.querySelector("#check-title").textContent = s.title || "없음";
    document.querySelector("#check-tags").textContent = (s.tags || []).length ? s.tags.join(", ") : "없음";
    document.querySelector("#apply-title").disabled = !s.title;
    document.querySelector("#apply-tags").disabled = !(s.tags || []).length;

    const refs = document.querySelector("#check-refs");
    refs.replaceChildren();
    for (const r of data.references) {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = "/post.html?id=" + encodeURIComponent(r.id);
        a.target = "_blank";              // 새 탭: 쓰던 초안이 날아가지 않게
        a.rel = "noopener";
        a.textContent = r.title;
        li.append(a);
        refs.append(li);
    }
    if (!data.references.length) {
        const li = document.createElement("li");
        li.textContent = "관련 게시글 없음";
        refs.append(li);
    }

    document.querySelector("#check-answer").textContent = data.answer;
    document.querySelector("#check-tools").textContent = data.tools_used.length ? data.tools_used.join(", ") : "없음";
    lastSuggestion = s;
}

checkBtn.addEventListener("click", async () => {
    const draft = {
        title: document.querySelector("#f-title").value,
        body: document.querySelector("#f-body").value,
        tags: document.querySelector("#f-tags").value,
    };
    checkResult.hidden = false;
    if (!draft.title.trim() && !draft.body.trim()) {
        checkBody.hidden = true;
        checkStatus.textContent = "제목이나 본문을 먼저 써 주세요.";
        return;
    }

    checkBtn.disabled = true;
    checkBtn.textContent = "점검 중…";
    checkBody.hidden = true;
    checkStatus.textContent = "비슷한 글을 찾고 읽어 보는 중이에요. 10초쯤 걸려요.";

    try {
        const res = await fetch("/api/agent/run", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({draft}),
        });
        const data = await res.json().catch(() => null);   // 5xx가 JSON이 아니면 null
        if (!res.ok || !data) {
            checkStatus.textContent = data && data.error ? data.error.message : "서버 오류로 점검하지 못했어요.";
            return;
        }
        checkStatus.textContent = "";
        fillCheck(data);
        checkBody.hidden = false;
    } catch {
        checkStatus.textContent = "서버에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요.";
    } finally {
        checkBtn.disabled = false;
        checkBtn.textContent = "AI로 점검";
    }
});

document.querySelector("#apply-title").addEventListener("click", () => {
    if (lastSuggestion && lastSuggestion.title) document.querySelector("#f-title").value = lastSuggestion.title;
});
document.querySelector("#apply-tags").addEventListener("click", () => {
    if (lastSuggestion && lastSuggestion.tags) document.querySelector("#f-tags").value = lastSuggestion.tags.join(", ");
});

checkBtn.disabled = false;
