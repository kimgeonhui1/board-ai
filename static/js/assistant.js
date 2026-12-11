const params = new URLSearchParams(location.search);
const q = params.get("q");

if (q) {
    const input = document.querySelector("#q");
    input.value = q;

    const status = document.querySelector("#status");
    status.textContent = "AI 답변 기능은 준비 중이에요";
}