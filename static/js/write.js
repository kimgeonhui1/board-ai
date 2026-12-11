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