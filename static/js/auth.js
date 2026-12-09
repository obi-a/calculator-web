(() => {
    "use strict";

    const tokenKey = "access_token";
    const registrationForm = document.getElementById("registrationForm");
    const loginForm = document.getElementById("loginForm");
    const errorBox = document.getElementById("errorAlert");
    const successBox = document.getElementById("successAlert");
    const sessionMessage = document.getElementById("session-message");

    function showError(message, field) {
        document.getElementById("errorMessage").textContent = message;
        errorBox.hidden = false;
        successBox.hidden = true;
        if (field) {
            field.setAttribute("aria-invalid", "true");
            field.focus();
        } else {
            errorBox.focus();
        }
    }

    function showSuccess(message) {
        document.getElementById("successMessage").textContent = message;
        successBox.hidden = false;
        errorBox.hidden = true;
    }

    function renderAccount(user) {
        document.querySelectorAll("[data-signed-in]").forEach(element => { element.hidden = !user; });
        document.querySelectorAll("[data-signed-out]").forEach(element => { element.hidden = Boolean(user); });
        const accountName = document.getElementById("account-name");
        if (accountName) accountName.textContent = user ? `Signed in as ${user.username}` : "";
        const brandLink = document.getElementById("brandLink");
        if (brandLink) brandLink.href = user ? "/dashboard" : "/";
    }

    function announceSession(message) {
        if (sessionMessage) {
            sessionMessage.textContent = message;
            sessionMessage.hidden = false;
        } else if (errorBox) {
            showError(message);
        }
    }

    async function requestJSON(url, options = {}) {
        const response = await fetch(url, options);
        const data = response.status === 204 ? null : await response.json().catch(() => null);
        if (!response.ok) {
            const error = new Error(data?.error || "The request failed. Please try again.");
            error.status = response.status;
            throw error;
        }
        return data;
    }

    async function authenticatedRequest(url, options = {}) {
        const token = localStorage.getItem(tokenKey);
        try {
            return await requestJSON(url, {
                ...options,
                headers: { ...options.headers, Authorization: `Bearer ${token}` },
            });
        } catch (error) {
            if (error.status === 401 && localStorage.getItem(tokenKey) === token) {
                localStorage.removeItem(tokenKey);
                renderAccount(null);
                document.querySelector("[data-calculations-page]").hidden = true;
                window.location.replace("/login?session=expired");
            }
            throw error;
        }
    }

    async function loadAccount() {
        let token;
        try {
            token = localStorage.getItem(tokenKey);
            if (!token) return null;
            const user = await requestJSON("/users/me", {
                headers: { Authorization: `Bearer ${token}` },
            });
            if (localStorage.getItem(tokenKey) === token) {
                renderAccount(user);
                return user;
            }
        } catch (error) {
            if (token && localStorage.getItem(tokenKey) !== token) return;
            if (error.status === 401 || error.status === 400) {
                localStorage.removeItem(tokenKey);
                renderAccount(null);
                announceSession(error.status === 401
                    ? "Your session has expired. Please log in again."
                    : error.message);
                return null;
            } else {
                announceSession("Unable to check your session. Please reload the page to try again.");
            }
        }
    }

    function isValidEmail(email) {
        return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
    }

    function isValidPassword(password) {
        return [...password].length >= 6 &&
               /\p{Uppercase}/u.test(password) &&
               /\p{Lowercase}/u.test(password) &&
               /\p{Nd}/u.test(password);
    }

    function storeTokens(tokenData) {
        localStorage.setItem('access_token', tokenData.access_token);
    }

    function validatePasswordSize(password, field) {
        if (new TextEncoder().encode(password).length > 72) {
            showError("Password must not exceed 72 UTF-8 bytes.", field);
            return false;
        }
        return true;
    }

    function attachForm(form, isRegistration) {
        form.addEventListener("input", event => event.target.removeAttribute("aria-invalid"));
        form.addEventListener("submit", async event => {
            event.preventDefault();
            errorBox.hidden = true;
            successBox.hidden = true;
            const username = form.elements.username;
            const password = form.elements.password;
            const payload = { username: username.value.trim(), password: password.value };

            if (!payload.username || !payload.password) {
                showError("Please fill in all required fields.", !payload.username ? username : password);
                return;
            }
            if (!validatePasswordSize(payload.password, password)) return;

            if (isRegistration) {
                if (payload.username.length < 3 || payload.username.length > 50) {
                    showError("Username must be between 3 and 50 characters.", username);
                    return;
                }
                payload.first_name = form.elements.first_name.value.trim() || null;
                payload.last_name = form.elements.last_name.value.trim() || null;
                const email = form.elements.email;
                payload.email = email.value.trim();
                if (payload.email.length > 120 || !isValidEmail(payload.email)) {
                    showError("Please enter a valid email address of at most 120 characters.", email);
                    return;
                }
                if (!isValidPassword(payload.password)) {
                    showError("Password must be at least 6 characters and include an uppercase letter, a lowercase letter, and a number.", password);
                    return;
                }
                if (payload.password !== form.elements.confirm_password.value) {
                    showError("Passwords do not match.", form.elements.confirm_password);
                    return;
                }
            }

            const button = form.querySelector("button[type='submit']");
            if (button.disabled) return;
            button.disabled = true;
            form.setAttribute("aria-busy", "true");
            try {
                const data = await requestJSON(isRegistration ? "/register" : "/login", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                });
                if (isRegistration) {
                    form.reset();
                    showSuccess("Registration successful! You can now log in.");
                } else {
                    storeTokens(data);
                    renderAccount(data.user);
                    form.reset();
                    showSuccess("Login successful! You are signed in. Continue to the calculator when ready.");
                }
            } catch (error) {
                showError(error.status ? error.message
                    : "Unable to complete the request. Check your connection and allow browser storage, then try again.");
            } finally {
                button.disabled = false;
                form.removeAttribute("aria-busy");
            }
        });
    }

    document.getElementById("logout")?.addEventListener("click", () => {
        localStorage.removeItem(tokenKey);
        renderAccount(null);
        if (successBox) successBox.hidden = true;
        window.location.assign("/login");
    });

    if (registrationForm) attachForm(registrationForm, true);
    if (loginForm) attachForm(loginForm, false);
    async function initializePage() {
        if (loginForm && new URLSearchParams(window.location.search).get("session") === "expired") {
            announceSession("Your session has expired. Please log in again.");
        }
        const user = await loadAccount();
        const workspace = document.querySelector("[data-calculations-page]");
        if (!workspace) return;
        if (user === null) {
            window.location.replace("/login");
        } else if (user) {
            try {
                const { initializeCalculations } = await import("./calculations.js");
                await initializeCalculations(workspace, user, authenticatedRequest);
            } catch (error) {
                announceSession("Unable to open your calculations. Please reload the page to try again.");
            }
        }
    }

    initializePage();
})();
