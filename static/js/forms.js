// Shared accessible form handling; each page supplies its payload and success behavior.
import { postJSON, requestJSON } from "./session.js";

export function showError(message, field) {
    document.getElementById("errorMessage").textContent = message;
    const error = document.getElementById("errorAlert");
    error.hidden = false;
    document.getElementById("successAlert").hidden = true;
    if (field) field.setAttribute("aria-invalid", "true");
    (field || error).focus();
}

export function showSuccess(message) {
    document.getElementById("successMessage").textContent = message;
    document.getElementById("successAlert").hidden = false;
    document.getElementById("errorAlert").hidden = true;
}

export function newPassword(form, name = "password", confirmation = "confirm_password") {
    const field = form.elements[name];
    const length = [...field.value].length;
    if (length < 15 || length > 128) {
        showError("Use a password between 15 and 128 characters. Spaces and Unicode are allowed.", field);
        return null;
    }
    if (field.value !== form.elements[confirmation].value) {
        showError("Passwords do not match.", form.elements[confirmation]);
        return null;
    }
    return field.value;
}

export function attachForm(form, url, read, onSuccess, method = "POST") {
    const button = form.querySelector("button[type='submit']");
    form.addEventListener("input", event => event.target.removeAttribute("aria-invalid"));
    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (button.disabled) return;
        document.getElementById("errorAlert").hidden = true;
        document.getElementById("successAlert").hidden = true;
        const payload = read(form);
        if (!payload) return;
        button.disabled = true;
        form.setAttribute("aria-busy", "true");
        try {
            const result = method === "POST" ? await postJSON(url, payload) : await requestJSON(url, {
                method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
            });
            await onSuccess(result);
        } catch (error) {
            form.querySelectorAll("input[type='password']").forEach(field => { field.value = ""; });
            if (error.status === 401 && form.closest("[data-profile-page]")) {
                window.location.replace("/login?session=expired");
                return;
            }
            showError(error.status ? error.message : "Unable to complete the request. Check your connection and try again.");
        } finally {
            button.disabled = false;
            form.removeAttribute("aria-busy");
        }
    });
    button.disabled = false;
}

export function setupAuthenticationForms() {
    const register = document.getElementById("registrationForm");
    const login = document.getElementById("loginForm");
    if (register) attachForm(register, "/register", form => {
        const username = form.elements.username;
        const email = form.elements.email;
        if ([...username.value.trim()].length < 3 || [...username.value.trim()].length > 50) {
            showError("Username must be between 3 and 50 characters.", username);
            return null;
        }
        if (!email.validity.valid || !email.value.trim() || email.value.trim().length > 120) {
            showError("Please enter a valid email address of at most 120 characters.", email);
            return null;
        }
        const password = newPassword(form);
        if (password === null) return null;
        return {
            username: username.value.trim(), email: email.value.trim(), password,
            first_name: form.elements.first_name.value.trim() || null,
            last_name: form.elements.last_name.value.trim() || null,
        };
    }, () => window.location.assign("/dashboard"));
    if (login) attachForm(login, "/login", form => {
        const username = form.elements.username;
        const password = form.elements.password;
        if (!username.value.trim() || !password.value) {
            showError("Please fill in all required fields.", !username.value.trim() ? username : password);
            return null;
        }
        return { username: username.value.trim(), password: password.value };
    }, () => window.location.assign("/dashboard"));
}
