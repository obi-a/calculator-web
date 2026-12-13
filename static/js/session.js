// Same-origin requests share the HttpOnly session cookie; JavaScript never reads it.
export async function requestJSON(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { ...options.headers };
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers["X-CSRF-Protection"] = "1";
    const response = await fetch(url, { ...options, headers, credentials: "same-origin" });
    const data = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) {
        const error = new Error(data?.error || "The request failed. Please try again.");
        error.status = response.status;
        error.retryAfter = Math.max(0, Number(response.headers.get("Retry-After")) || 0);
        if (error.retryAfter) error.message += ` Try again in ${error.retryAfter} seconds.`;
        throw error;
    }
    return data;
}

export function postJSON(url, payload) {
    return requestJSON(url, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
}

export async function authenticatedRequest(url, options = {}) {
    try {
        return await requestJSON(url, options);
    } catch (error) {
        if (error.status === 401) {
            document.querySelectorAll("[data-calculations-page], [data-profile-page]").forEach(
                element => { element.hidden = true; },
            );
            window.location.replace("/login?session=expired");
        }
        throw error;
    }
}

export function renderAccount(user) {
    document.querySelectorAll("[data-signed-in]").forEach(element => { element.hidden = !user; });
    document.querySelectorAll("[data-signed-out]").forEach(element => { element.hidden = Boolean(user); });
    const name = document.getElementById("account-name");
    if (name) name.textContent = user ? `Signed in as ${user.username}` : "";
    const brand = document.getElementById("brandLink");
    if (brand) brand.href = user ? "/dashboard" : "/";
    const notice = document.getElementById("verificationNotice");
    notice.hidden = !user || (user.is_verified && !user.pending_email);
    document.getElementById("verification-title").textContent = user?.pending_email
        ? "Confirm your new email" : "Confirm your email to use saved calculations";
    document.getElementById("verificationEmail").textContent = user?.pending_email || user?.email || "";
}

export function announce(message) {
    const box = document.getElementById("globalMessage");
    box.textContent = message;
    box.hidden = false;
}
