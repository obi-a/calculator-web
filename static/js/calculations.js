const operations = {
    add: { label: "Addition", symbol: "+", calculate: (a, b) => a + b },
    subtract: { label: "Subtraction", symbol: "−", calculate: (a, b) => a - b },
    multiply: { label: "Multiplication", symbol: "×", calculate: (a, b) => a * b },
    divide: { label: "Division", symbol: "÷", calculate: (a, b) => a / b },
};

export async function initializeCalculations(workspace, user, request) {
    const errorAlert = document.getElementById("errorAlert");
    const successAlert = document.getElementById("successAlert");
    const form = document.getElementById("calculationForm") || document.getElementById("editCalculationForm");
    const table = document.getElementById("calculationsTable");
    const calculationId = workspace.dataset.calculationId;
    const path = calculationId ? `/calculations/${encodeURIComponent(calculationId)}` : "/calculations";
    workspace.hidden = false;

    function clearMessages() {
        errorAlert.hidden = true;
        successAlert.hidden = true;
    }

    function showError(error, field) {
        if (error.status === 401) return;
        document.getElementById("errorMessage").textContent = error.message ||
            "Unable to complete the request. Check your connection and try again.";
        errorAlert.hidden = false;
        successAlert.hidden = true;
        if (field) field.setAttribute("aria-invalid", "true");
        (field || errorAlert).focus();
    }

    function showSuccess(message) {
        document.getElementById("successMessage").textContent = message;
        successAlert.hidden = false;
        errorAlert.hidden = true;
    }

    function setBusy(element, busy) {
        element.disabled = busy;
        if (busy) element.setAttribute("aria-busy", "true");
        else element.removeAttribute("aria-busy");
    }

    function tableMessage(message) {
        const cell = document.createElement("td");
        cell.colSpan = 5;
        cell.textContent = message;
        const row = document.createElement("tr");
        row.append(cell);
        table.replaceChildren(row);
    }

    async function deleteCalculation(id, button, onDeleted) {
        if (button.disabled || !window.confirm("Permanently delete this calculation?")) return;
        clearMessages();
        setBusy(button, true);
        try {
            await request(`/calculations/${encodeURIComponent(id)}`, { method: "DELETE" });
            await onDeleted();
        } catch (error) {
            showError(error);
        } finally {
            setBusy(button, false);
        }
    }

    function renderCalculations(calculations) {
        table.replaceChildren();
        if (!calculations.length) {
            tableMessage("No calculations yet. Create your first calculation above.");
            return;
        }
        for (const calculation of calculations) {
            const row = document.createElement("tr");
            row.dataset.id = calculation.id;
            for (const value of [operations[calculation.type].label, calculation.a, calculation.b, calculation.result]) {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.append(cell);
            }
            const actions = document.createElement("td");
            const group = document.createElement("div");
            group.className = "row-actions";
            for (const [action, label] of [["view", "View"], ["edit", "Edit"]]) {
                const link = document.createElement("a");
                link.href = `/dashboard/${action}/${encodeURIComponent(calculation.id)}`;
                link.textContent = label;
                group.append(link);
            }
            const button = document.createElement("button");
            button.type = "button";
            button.className = "danger";
            button.textContent = "Delete";
            button.addEventListener("click", () => deleteCalculation(calculation.id, button, async () => {
                row.remove();
                if (!table.children.length) tableMessage("No calculations yet. Create your first calculation above.");
                showSuccess("Calculation deleted successfully.");
            }));
            group.append(button);
            actions.append(group);
            row.append(actions);
            table.append(row);
        }
    }

    async function loadCalculations() {
        const reloadButton = document.getElementById("reloadCalculations");
        setBusy(reloadButton, true);
        table.setAttribute("aria-busy", "true");
        tableMessage("Loading calculations…");
        try {
            renderCalculations(await request("/calculations"));
            return true;
        } catch (error) {
            tableMessage("Unable to load calculations. Use Reload history to try again.");
            showError(error);
            return false;
        } finally {
            table.removeAttribute("aria-busy");
            setBusy(reloadButton, false);
        }
    }

    function renderCalculation(calculation) {
        if (form) {
            form.elements.type.value = calculation.type;
            form.elements.a.value = calculation.a;
            form.elements.b.value = calculation.b;
            document.getElementById("savedResult").textContent = calculation.result;
            updatePreview();
        } else {
            const details = document.getElementById("calcDetails");
            details.replaceChildren();
            for (const [label, value] of [
                ["Result", calculation.result],
                ["Operation", operations[calculation.type].label],
                ["First number", calculation.a],
                ["Second number", calculation.b],
                ["Calculation ID", calculation.id],
            ]) {
                const term = document.createElement("dt");
                term.textContent = label;
                const description = document.createElement("dd");
                description.textContent = value;
                if (label === "Result") description.className = "calculation-result";
                details.append(term, description);
            }
            document.getElementById("calculationVisual").textContent =
                `${calculation.a} ${operations[calculation.type].symbol} ${calculation.b} = ${calculation.result}`;
        }
    }

    async function loadCalculation() {
        const card = document.getElementById(form ? "editCard" : "calculationCard");
        const loading = document.getElementById("loadingState");
        const errorState = document.getElementById("errorState");
        loading.hidden = false;
        card.hidden = true;
        errorState.hidden = true;
        try {
            renderCalculation(await request(path));
            card.hidden = false;
        } catch (error) {
            errorState.hidden = false;
            showError(error);
        } finally {
            loading.hidden = true;
        }
    }

    function readForm(showErrors = true) {
        function reject(message, field) {
            if (showErrors) showError(new Error(message), field);
            return null;
        }
        const type = form.elements.type;
        if (!Object.hasOwn(operations, type.value)) {
            return reject("Choose a valid operation.", type);
        }
        const payload = { type: type.value, user_id: user.id };
        for (const name of ["a", "b"]) {
            const field = form.elements[name];
            const value = field.value.trim();
            // Require a complete decimal value rather than accepting a numeric prefix.
            if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value) || !Number.isFinite(Number(value))) {
                return reject("Enter a finite number in each operand field.", field);
            }
            payload[name] = Number(value);
        }
        if (payload.type === "divide" && payload.b === 0) {
            return reject("Division by zero is not allowed.", form.elements.b);
        }
        if (!Number.isFinite(operations[payload.type].calculate(payload.a, payload.b))) {
            return reject("Calculation result must be finite.", form.elements.a);
        }
        return payload;
    }

    function updatePreview() {
        const preview = document.getElementById("previewResult");
        if (!preview) return;
        const values = readForm(false);
        preview.textContent = values
            ? `${values.a} ${operations[values.type].symbol} ${values.b} = ${operations[values.type].calculate(values.a, values.b)}`
            : "Enter two valid numbers to preview the result.";
    }

    if (form) {
        function handleInput(event) {
            event.target.removeAttribute("aria-invalid");
            updatePreview();
        }
        form.addEventListener("input", handleInput);
        form.addEventListener("change", handleInput);
        form.addEventListener("submit", async event => {
            event.preventDefault();
            const button = form.querySelector("button[type='submit']");
            if (button.disabled) return;
            clearMessages();
            const payload = readForm();
            if (!payload) return;
            setBusy(button, true);
            try {
                const calculation = await request(path, {
                    method: calculationId ? "PUT" : "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify(payload),
                });
                if (calculationId) {
                    renderCalculation(calculation);
                    showSuccess(`Calculation updated successfully. Result: ${calculation.result}`);
                } else {
                    form.reset();
                    if (await loadCalculations()) {
                        showSuccess(`Calculation saved successfully. Result: ${calculation.result}`);
                    }
                }
            } catch (error) {
                showError(error);
            } finally {
                setBusy(button, false);
            }
        });
    }

    if (table) {
        document.getElementById("reloadCalculations").addEventListener("click", () => {
            clearMessages();
            loadCalculations();
        });
        await loadCalculations();
    } else {
        document.getElementById("retryCalculation").addEventListener("click", () => {
            clearMessages();
            loadCalculation();
        });
        document.getElementById("deleteBtn")?.addEventListener("click", event => {
            deleteCalculation(calculationId, event.currentTarget, async () => {
                document.getElementById("calculationCard").hidden = true;
                showSuccess("Calculation deleted successfully. Return to my calculations to continue.");
            });
        });
        await loadCalculation();
    }
}
