import { attachForm, newPassword, showError, showSuccess } from "./forms.js";

// Fragments are not sent to the server or SMTP click-tracking hosts.
const actionPanel = document.querySelector("[data-email-action]");
const actionToken = actionPanel ? new URLSearchParams(location.hash.slice(1)).get("token") : null;
if (actionPanel && location.hash) history.replaceState(null, "", location.pathname);

export function setupEmailActions() {
    const forgot = document.getElementById("forgotPasswordForm");
    if (forgot) attachForm(forgot, "/users/forgot-password", form => {
        const email = form.elements.email;
        if (!email.validity.valid || !email.value.trim()) {
            showError("Please enter a valid email address.", email);
            return null;
        }
        return { email: email.value.trim() };
    }, data => showSuccess(data.message));

    if (!actionPanel) return;
    const form = document.getElementById("emailActionForm");
    const action = actionPanel.dataset.emailAction;
    if (!actionToken) {
        showError("This link is missing its token. Reopen the link from your email or request another.");
        form.querySelector("button[type='submit']").disabled = true;
        return;
    }
    attachForm(form, `/users/${action}`, () => {
        if (action !== "reset-password") return { token: actionToken };
        const password = newPassword(form, "new_password", "confirm_new_password");
        return password === null ? null : { token: actionToken, new_password: password };
    }, () => {
        if (action === "verify-email") window.location.assign("/dashboard");
        else window.location.assign(`/login?session=${action === "reset-password" ? "password_reset" : "email_changed"}`);
    });
}
