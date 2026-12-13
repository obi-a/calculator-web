import { authenticatedRequest, announce, postJSON, renderAccount, requestJSON } from "./session.js";
import { setupAuthenticationForms } from "./forms.js";
import { setupEmailActions } from "./email-actions.js";

setupAuthenticationForms();
setupEmailActions();

const sessionMessages = {
    expired: "Your session has expired. Please log in again.",
    password_changed: "Your password was changed. Please sign in with your new password.",
    password_reset: "Your password was reset. Please sign in with your new password.",
    email_changed: "Your email was changed. Please sign in again.",
};
const sessionMessage = sessionMessages[new URLSearchParams(location.search).get("session")];
if (sessionMessage) announce(sessionMessage);

document.getElementById("logout")?.addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
        await postJSON("/logout", {});
        window.location.assign("/login");
    } catch {
        announce("Unable to log out. Please try again.");
        button.disabled = false;
    }
});

function startResendCooldown(button, seconds) {
    const until = Date.now() + seconds * 1000;
    let timer;
    function update() {
        const remaining = Math.max(0, Math.ceil((until - Date.now()) / 1000));
        const wait = remaining >= 60 ? `${Math.ceil(remaining / 60)}m` : `${remaining}s`;
        button.disabled = remaining > 0;
        button.textContent = remaining > 0
            ? `Resend in ${wait}`
            : "Resend confirmation";
        if (!remaining) clearInterval(timer);
    }
    update();
    timer = setInterval(update, 1000);
}

document.getElementById("resendVerification")?.addEventListener("click", async event => {
    const button = event.currentTarget;
    let cooldown = 0;
    button.disabled = true;
    try {
        const result = await postJSON("/users/me/verification", {});
        renderAccount(result.user);
        const workspace = document.querySelector("[data-calculations-page]");
        if (result.user.is_verified && workspace?.hidden) await initializePage();
        announce(result.message);
        cooldown = result.retry_after;
    } catch (error) {
        if (error.status === 401) {
            window.location.replace("/login?session=expired");
            return;
        }
        announce(error.message || "Unable to request confirmation. Please try again.");
        cooldown = error.retryAfter;
    } finally {
        if (cooldown > 0) startResendCooldown(button, cooldown);
        else button.disabled = false;
    }
});

async function initializePage() {
    let user;
    try {
        user = await requestJSON("/users/me");
    } catch (error) {
        if (error.status !== 401) {
            announce("Unable to check your session. Please reload the page to try again.");
            return;
        }
        user = null;
    }
    renderAccount(user);
    const workspace = document.querySelector("[data-calculations-page]");
    const profile = document.querySelector("[data-profile-page]");
    if (!user && (workspace || profile)) {
        window.location.replace("/login");
        return;
    }
    if (profile) {
        const { initializeProfile } = await import("./profile.js");
        initializeProfile(user);
    }
    if (workspace && user?.is_verified) {
        try {
            const { initializeCalculations } = await import("./calculations.js");
            await initializeCalculations(workspace, user, authenticatedRequest);
        } catch {
            announce("Unable to open your calculations. Please reload the page to try again.");
        }
    }
}
initializePage();
