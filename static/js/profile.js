import { attachForm, newPassword, showError, showSuccess } from "./forms.js";
import { renderAccount } from "./session.js";

export function initializeProfile(initialUser) {
    let user = initialUser;
    const panel = document.querySelector("[data-profile-page]");
    const profile = document.getElementById("profileForm");
    const password = document.getElementById("passwordForm");

    function populate() {
        for (const key of ["username", "first_name", "last_name"]) profile.elements[key].value = user[key] || "";
        profile.elements.email.value = user.pending_email || user.email;
        document.getElementById("currentEmail").textContent = user.email;
        const pending = document.getElementById("pendingEmail");
        pending.hidden = !user.pending_email;
        pending.textContent = user.pending_email
            ? `Awaiting confirmation of ${user.pending_email}. Your current email remains active. To cancel, save your current email with your current password.`
            : "";
        renderAccount(user);
    }
    populate();
    panel.hidden = false;
    attachForm(profile, "/users/me", form => {
        const changes = {};
        for (const key of ["username", "first_name", "last_name"]) {
            const value = form.elements[key].value.trim() || null;
            if (value !== (user[key] || null)) changes[key] = value;
        }
        const email = form.elements.email;
        if (!email.validity.valid || !email.value.trim()) {
            showError("Please enter a valid email address.", email);
            return null;
        }
        if (email.value.trim() !== (user.pending_email || user.email)) changes.email = email.value.trim();
        if (!Object.keys(changes).length) {
            showSuccess("Your profile is already up to date.");
            return null;
        }
        if ("username" in changes && (!changes.username || [...changes.username].length < 3 || [...changes.username].length > 50)) {
            showError("Username must be between 3 and 50 characters.", form.elements.username);
            return null;
        }
        if ("username" in changes || "email" in changes) {
            if (!form.elements.current_password.value) {
                showError("Enter your current password to change your username or email.", form.elements.current_password);
                return null;
            }
            changes.current_password = form.elements.current_password.value;
        }
        return changes;
    }, updated => {
        user = updated;
        profile.elements.current_password.value = "";
        populate();
        showSuccess(user.pending_email
            ? "Profile saved. Confirm the link sent to your new email to complete the email change."
            : "Profile updated successfully.");
    }, "PATCH");

    attachForm(password, "/users/me/password", form => {
        const current = form.elements.current_password;
        if (!current.value) {
            showError("Enter your current password.", current);
            return null;
        }
        const next = newPassword(form, "new_password", "confirm_new_password");
        return next === null ? null : { current_password: current.value, new_password: next };
    }, () => window.location.assign("/login?session=password_changed"));
}
