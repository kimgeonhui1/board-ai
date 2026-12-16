// =====================================================================
// ui.js : 모든 화면 공통 UI 도우미 (시안 1: 에디토리얼 노선도)
//   - 다크 / 라이트 수동 테마 전환 (localStorage 저장)
//   - "/" 키 단축키로 질문창 바로 포커스
//   - 섹션 id -> 한글 이름 변환표
//   - 읽은 키워드 기록 (노선도에서 이미 읽은 역 체크 표시)
//   - 공부 경로 노선도(<li>) 생성 공통 함수 (textContent만 사용, innerHTML 금지)
// =====================================================================

(function () {
    const THEME_KEY = "jungle_theme";
    const READ_KEY = "jungle_read_keywords";

    const SECTION_NAMES = {
        cs: "CS 기초",
        algo: "알고리즘/자료구조",
        malloc: "Malloc Lab",
        network: "네트워크",
        os: "OS",
        pintos: "PintOS",
        ai: "AI",
        db: "DB",
        common: "프로젝트 공통",
        request: "다뤄주세요",
    };

    // ----- 1. 테마 적용 & 토글 -----
    function getSavedTheme() {
        try {
            return localStorage.getItem(THEME_KEY);
        } catch {
            return null;
        }
    }

    function getEffectiveTheme() {
        const saved = getSavedTheme();
        if (saved === "light" || saved === "dark") return saved;
        return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }

    function applyTheme(theme) {
        document.documentElement.dataset.theme = theme;
        const btn = document.querySelector("#theme-toggle");
        if (btn) {
            const nextLabel = theme === "dark" ? "라이트 모드로 전환" : "다크 모드로 전환";
            btn.setAttribute("aria-label", nextLabel);
            btn.setAttribute("title", nextLabel);
            btn.setAttribute("aria-pressed", String(theme === "light"));
        }
    }

    // 페이지 열리자마자 저장된 테마가 있으면 즉시 적용
    const initialSaved = getSavedTheme();
    if (initialSaved === "light" || initialSaved === "dark") {
        document.documentElement.dataset.theme = initialSaved;
    }

    // ----- 2. 읽은 키워드 기록 (노선도 체크 표시용) -----
    function getReadSet() {
        try {
            const raw = localStorage.getItem(READ_KEY);
            return new Set(raw ? JSON.parse(raw) : []);
        } catch {
            return new Set();
        }
    }

    function markKeywordRead(keyword) {
        if (!keyword) return;
        const set = getReadSet();
        set.add(keyword);
        try {
            localStorage.setItem(READ_KEY, JSON.stringify([...set]));
        } catch {
            // 저장소가 잠긴 환경(시크릿 모드 등)에서는 조용히 무시
        }
    }

    function isKeywordRead(keyword) {
        return Boolean(keyword && getReadSet().has(keyword));
    }

    // ----- 3. 섹션 이름 변환 -----
    function sectionLabel(sectionId) {
        if (!sectionId) return "";
        return SECTION_NAMES[sectionId] || sectionId;
    }

    // ----- 4. 키워드 글 목록에서 선행 개념 위상 순서 계산 -----
    // targetKeyword까지 도달하는 선행 개념 경로를 [{id, keyword, section}, ...]로 반환
    function buildStudyPath(posts, targetKeyword) {
        const byKeyword = new Map();
        for (const p of posts) {
            if (p.keyword) byKeyword.set(p.keyword, p);
        }
        const target = byKeyword.get(targetKeyword);
        if (!target) return [];

        const visited = new Set();
        const visiting = new Set();
        const order = [];

        function dfs(kw) {
            if (visited.has(kw) || visiting.has(kw)) return;
            visiting.add(kw);
            const post = byKeyword.get(kw);
            if (post && Array.isArray(post.prereqs)) {
                for (const pre of post.prereqs) {
                    dfs(pre);
                }
            }
            visiting.delete(kw);
            visited.add(kw);
            if (post) {
                order.push({ id: post.id, keyword: post.keyword, section: post.section });
            } else {
                order.push({ id: null, keyword: kw, section: "" });
            }
        }

        dfs(targetKeyword);
        return order;
    }

    // ----- 5. 노선도 <ol>에 역 항목들을 그려 넣는 공통 함수 -----
    // items: [{ id, keyword, section }], 마지막 항목이 도착역
    // options: { goal?: string, currentId?: string, currentKeyword?: string }
    function renderRouteList(ol, items, options = {}) {
        ol.replaceChildren();
        if (!items || items.length === 0) return;

        const { goal = "", currentId = "", currentKeyword = "" } = options;

        items.forEach((item, idx) => {
            const isLast = idx === items.length - 1;
            const isCurrent = Boolean(
                (currentId && item.id === currentId) ||
                (currentKeyword && item.keyword === currentKeyword)
            );
            const li = document.createElement("li");

            if (!isLast && !isCurrent && isKeywordRead(item.keyword)) {
                li.classList.add("is-read");
            }
            if (isCurrent) {
                li.classList.add("is-current");
                li.setAttribute("aria-current", "step");
            }
            if (isLast) {
                li.classList.add("is-target");
            }

            // 역 이름: 현재 보고 있는 글이 아니고 id가 있으면 이동 링크
            const nameWrap = document.createElement("span");
            nameWrap.className = "station-name";
            if (item.id && !isCurrent) {
                const a = document.createElement("a");
                let href = "/post.html?id=" + encodeURIComponent(item.id);
                if (goal) href += "&goal=" + encodeURIComponent(goal);
                a.href = href;
                a.textContent = item.keyword;
                nameWrap.append(a);
            } else {
                nameWrap.textContent = item.keyword;
            }

            // 현재 보고 있는 개념이면 이름 바로 옆에 선명한 "현재" 표시
            if (isCurrent) {
                const tag = document.createElement("span");
                tag.className = "badge-current";
                tag.textContent = "현재";
                nameWrap.append(tag);
            }
            li.append(nameWrap);

            // 오른쪽에는 섹션 이름만 깔끔하게 표시
            const secText = sectionLabel(item.section);
            if (secText) {
                const badges = document.createElement("span");
                badges.className = "station-badges";
                const sec = document.createElement("small");
                sec.className = "badge-section";
                sec.textContent = secText;
                badges.append(sec);
                li.append(badges);
            }

            ol.append(li);
        });
    }

    // ----- 6. DOM 준비 후 테마 버튼 + "/" 단축키 연결 -----
    function initCommonUI() {
        applyTheme(getEffectiveTheme());

        const toggleBtn = document.querySelector("#theme-toggle");
        if (toggleBtn) {
            toggleBtn.addEventListener("click", () => {
                const next = getEffectiveTheme() === "dark" ? "light" : "dark";
                try {
                    localStorage.setItem(THEME_KEY, next);
                } catch {
                    // ignore
                }
                applyTheme(next);
            });
        }

        // "/" 키를 누르면 질문 입력칸(#q)으로 즉시 포커스
        document.addEventListener("keydown", (e) => {
            if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
            const active = document.activeElement;
            if (active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA" || active.tagName === "SELECT" || active.isContentEditable)) {
                return;
            }
            const qInput = document.querySelector("#q");
            if (!qInput) return;
            e.preventDefault();
            qInput.focus();
            qInput.select();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", initCommonUI);
    } else {
        initCommonUI();
    }

    window.JungleUI = {
        sectionLabel,
        markKeywordRead,
        isKeywordRead,
        buildStudyPath,
        renderRouteList,
    };
})();
