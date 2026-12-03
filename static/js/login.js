const form = document.getElementById("login-form");
const password = document.getElementById("password");
const nicknameInput = document.getElementById("nickname");
const toggle = document.getElementById("toggle-password");
const feedback = document.getElementById("login-feedback");
// 아래 요소들은 회원가입 화면에만 있어요
const userIdInput = document.getElementById("user-id");
const userIdHelp = document.getElementById("user-id-help");
const confirmInput = document.getElementById("password-confirm");
const confirmHelp = document.getElementById("password-confirm-help");
const USER_ID_RULE = /^[A-Za-z0-9_]{4,20}$/;
const USER_ID_HINT = "영문, 숫자, 밑줄(_) 4~20자";

toggle.addEventListener("click", () => {
    const visible = password.type === "password";
    password.type = visible ? "text" : "password";
    if (confirmInput) confirmInput.type = password.type;
    toggle.textContent = visible ? "숨김" : "표시";
    toggle.setAttribute("aria-pressed", String(visible));
});

// 닉네임은 회원가입 화면에만 있어요
nicknameInput?.addEventListener("input", () => {
    nicknameInput.setCustomValidity(
        nicknameInput.value.trim().length < 2 ? "닉네임을 2자 이상 입력해주세요." : ""
    );
});

// 비밀번호 확인: 두 칸이 다르면 가입 버튼을 눌러도 막고 바로 알려줘요
function checkConfirm() {
    if (!confirmInput) return;
    const mismatch = confirmInput.value !== "" && confirmInput.value !== password.value;
    confirmInput.setCustomValidity(mismatch ? "비밀번호가 서로 달라요." : "");
    confirmHelp.textContent = !confirmInput.value ? "" : mismatch ? "비밀번호가 서로 달라요." : "비밀번호가 일치해요.";
    confirmHelp.dataset.state = !confirmInput.value ? "" : mismatch ? "bad" : "good";
}
password.addEventListener("input", checkConfirm);
confirmInput?.addEventListener("input", checkConfirm);

// 아이디 중복 확인: 입력을 멈추면 잠시 뒤 서버에 물어봐요
let idTimer = null;
let idRequest = 0;
function showIdState(text, state) {
    userIdHelp.textContent = text;
    userIdHelp.dataset.state = state;
}
userIdInput.addEventListener("input", () => {
    if (!userIdHelp) return;
    clearTimeout(idTimer);
    userIdInput.setCustomValidity("");
    const value = userIdInput.value.trim();
    if (!value) { showIdState(USER_ID_HINT, ""); return; }
    if (!USER_ID_RULE.test(value)) { showIdState(USER_ID_HINT, "bad"); return; }
    showIdState("확인하는 중…", "");
    const ticket = ++idRequest;
    idTimer = setTimeout(async () => {
        try {
            const response = await fetch(`/api/users/check-id?user_id=${encodeURIComponent(value)}`, { headers: { Accept: "application/json" } });
            const data = await response.json();
            if (ticket !== idRequest) return;  // 그사이 다시 입력했으면 이전 답은 버려요
            if (data.available) {
                showIdState("사용할 수 있는 아이디예요.", "good");
            } else {
                userIdInput.setCustomValidity("이미 사용 중인 아이디예요.");
                showIdState(data.error || "이미 사용 중인 아이디예요.", "bad");
            }
        } catch {
            if (ticket === idRequest) showIdState(USER_ID_HINT, "");
        }
    }, 350);
});

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const submit = form.querySelector('[type="submit"]');
    submit.disabled = true;
    feedback.textContent = nicknameInput ? "가입하는 중…" : "로그인 요청 중…";
    try {
        const response = await fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            headers: { Accept: "application/json" }
        });
        const data = await response.json();
        if (response.ok && data.ok) {
            window.location.assign(data.redirect_url);
            return;
        }
        feedback.textContent = data.error || "로그인 응답을 확인할 수 없습니다.";
    } catch {
        feedback.textContent = "서버에 연결할 수 없습니다. 잠시 후 다시 시도해주세요.";
    } finally {
        password.value = "";
        if (confirmInput) { confirmInput.value = ""; confirmInput.type = "password"; checkConfirm(); }
        password.type = "password";
        toggle.textContent = "표시";
        toggle.setAttribute("aria-pressed", "false");
        submit.disabled = false;
    }
});
