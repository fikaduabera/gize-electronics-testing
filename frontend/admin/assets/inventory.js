(() => {
    "use strict";

    const $ = id => document.getElementById(id);

    let inventory = [];
    let movements = [];

    const actionByReason = {
        "New Purchase": "addition",
        "Customer Return": "return",
        "Damaged Goods": "deduction",
        "Lost Stock": "deduction",
        "Stock Correction": "correction"
    };

    function esc(value) {
        return String(value ?? "").replace(/[&<>"']/g, char => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[char]);
    }

    function number(value) {
        return Number(value || 0).toLocaleString("en-US");
    }

    function formatDate(value) {
        if (!value) return "—";

        const date = new Date(value);
        if (Number.isNaN(date.getTime())) return esc(value);

        return date.toLocaleString("en-ET", {
            year: "numeric",
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit"
        });
    }

    async function req(url, options = {}) {
        const response = await fetch(url, {
            credentials: "same-origin",
            ...options,
            headers: {
                "Content-Type": "application/json",
                ...(options.headers || {})
            }
        });

        let data = {};
        try {
            data = await response.json();
        } catch {
            data = {};
        }

        if (response.status === 401) {
            location.replace("/admin/login.html");
            throw new Error("Your session has expired. Please sign in again.");
        }

        if (!response.ok) {
            throw new Error(data.error || "The request could not be completed.");
        }

        return data;
    }

    function notice(message, type = "error") {
        const el = $("notice");
        el.textContent = message;
        el.hidden = !message;
        el.classList.toggle("success", type === "success");
    }

    function getProductName(item) {
        return item.product_name_en || item.product_name_am || "Unnamed product";
    }

    function renderStats() {
        const physical = inventory.reduce(
            (sum, item) => sum + Number(item.quantity_on_hand || 0), 0
        );

        const reserved = inventory.reduce(
            (sum, item) => sum + Number(item.quantity_reserved || 0), 0
        );

        const available = inventory.reduce(
            (sum, item) => sum + Number(item.available_quantity || 0), 0
        );

        const low = inventory.filter(item =>
            item.is_low_stock ||
            Number(item.available_quantity || 0) <= Number(item.minimum_stock || 0)
        ).length;

        $("totalPhysical").textContent = number(physical);
        $("totalReserved").textContent = number(reserved);
        $("totalAvailable").textContent = number(available);
        $("lowStockCount").textContent = number(low);
    }

    function renderInventory() {
        const query = $("searchInventory").value.trim().toLowerCase();

        const filtered = inventory.filter(item => {
            const searchable = [
                getProductName(item),
                item.product_name_am,
                item.sku,
                item.model_number,
                item.category_name,
                item.brand_name
            ].join(" ").toLowerCase();

            return searchable.includes(query);
        });

        if (!filtered.length) {
            $("inventoryRows").innerHTML = `
                <tr>
                    <td colspan="7">
                        ${inventory.length
                            ? "No matching inventory records found."
                            : "No inventory records found."}
                    </td>
                </tr>`;
            return;
        }

        $("inventoryRows").innerHTML = filtered.map(item => {
            const available = Number(item.available_quantity || 0);
            const minimum = Number(item.minimum_stock || 0);

            let status = "In stock";
            let statusClass = "stock-ok";

            if (available <= 0) {
                status = "Out of stock";
                statusClass = "stock-out";
            } else if (item.is_low_stock || available <= minimum) {
                status = "Low stock";
                statusClass = "stock-low";
            }

            return `
                <tr>
                    <td>
                        <strong>${esc(getProductName(item))}</strong>
                        ${item.model_number
                            ? `<small>${esc(item.model_number)}</small>`
                            : ""}
                    </td>
                    <td>${esc(item.sku || "—")}</td>
                    <td>${number(item.quantity_on_hand)}</td>
                    <td>${number(item.quantity_reserved)}</td>
                    <td><strong>${number(available)}</strong></td>
                    <td>${number(minimum)}</td>
                    <td>
                        <span class="stock-status ${statusClass}">
                            ${status}
                        </span>
                    </td>
                </tr>`;
        }).join("");
    }

    function populateProducts() {
        const select = $("adjustProduct");
        const previous = select.value;

        if (!inventory.length) {
            select.innerHTML = `<option value="">No products available</option>`;
            return;
        }

        select.innerHTML = `
            <option value="">Select product</option>
            ${inventory.map(item => `
                <option value="${Number(item.product_id)}">
                    ${esc(getProductName(item))}
                    (${esc(item.sku || "No SKU")})
                    — Available: ${number(item.available_quantity)}
                </option>
            `).join("")}
        `;

        if (inventory.some(item => String(item.product_id) === previous)) {
            select.value = previous;
        }
    }

    function renderMovements() {
        const query = $("searchMovements").value.trim().toLowerCase();

        const filtered = movements.filter(item => {
            const searchable = [
                item.product_name_en,
                item.product_name_am,
                item.sku,
                item.movement_type,
                item.reason_name,
                item.reason_notes,
                item.staff_name
            ].join(" ").toLowerCase();

            return searchable.includes(query);
        });

        if (!filtered.length) {
            $("movementRows").innerHTML = `
                <tr>
                    <td colspan="8">
                        ${movements.length
                            ? "No matching stock movements found."
                            : "No stock movements have been recorded yet."}
                    </td>
                </tr>`;
            return;
        }

        $("movementRows").innerHTML = filtered.map(item => {
            const changed = Number(item.quantity_changed || 0);
            const quantityText = changed > 0 ? `+${number(changed)}` : number(changed);
            const movementType = String(item.movement_type || "").toLowerCase();

            return `
                <tr>
                    <td>${formatDate(item.created_at)}</td>
                    <td>
                        <strong>${esc(item.product_name_en || item.product_name_am || "Product")}</strong>
                        <small>${esc(item.sku || "")}</small>
                    </td>
                    <td>${esc(movementType)}</td>
                    <td><strong>${quantityText}</strong></td>
                    <td>${number(item.previous_quantity)}</td>
                    <td>${number(item.new_quantity)}</td>
                    <td>
                        ${esc(item.reason_name || "—")}
                        ${item.reason_notes
                            ? `<small>${esc(item.reason_notes)}</small>`
                            : ""}
                    </td>
                    <td>${esc(item.staff_name || "—")}</td>
                </tr>`;
        }).join("");
    }

    function updateAdjustmentFields() {
        const reason = $("adjustReason").value;
        const actionSelect = $("adjustAction");
        const quantityInput = $("adjustQuantity");
        const notesInput = $("adjustNotes");
        const help = $("adjustmentHelp");

        if (actionByReason[reason]) {
            actionSelect.value = actionByReason[reason];
            actionSelect.disabled = true;
        } else {
            actionSelect.disabled = false;

            if (reason !== "Other") {
                actionSelect.value = "";
            }
        }

        notesInput.required = reason === "Other";

        if (reason === "Stock Correction") {
            quantityInput.removeAttribute("min");
            quantityInput.placeholder = "Enter signed difference";
            help.textContent =
                "Enter the stock difference, not the final stock quantity. " +
                "Use a positive number to increase stock or a negative number to decrease it. Zero is not allowed.";
        } else if (reason === "Damaged Goods" || reason === "Lost Stock") {
            quantityInput.min = "1";
            quantityInput.placeholder = "Enter quantity to deduct";
            help.textContent =
                "Enter a positive whole number. The system will deduct this quantity from physical stock.";
        } else if (reason === "New Purchase" || reason === "Customer Return") {
            quantityInput.min = "1";
            quantityInput.placeholder = "Enter quantity to add";
            help.textContent =
                "Enter a positive whole number. The system will add this quantity to physical stock.";
        } else if (reason === "Other") {
            quantityInput.removeAttribute("min");
            quantityInput.placeholder = "Enter quantity";
            help.textContent =
                "Choose the movement action. For addition, deduction and return, enter a positive quantity. " +
                "For correction, enter a non-zero signed difference. Explain the reason in Notes.";
        } else {
            quantityInput.removeAttribute("min");
            quantityInput.placeholder = "Enter quantity";
            help.textContent = "Select an adjustment reason to see the quantity instructions.";
        }
    }

    async function load() {
        notice("");

        $("refreshButton").disabled = true;

        try {
            const [inventoryData, movementData] = await Promise.all([
                req("/api/admin/inventory"),
                req("/api/admin/inventory/movements")
            ]);

            inventory = Array.isArray(inventoryData.items)
                ? inventoryData.items
                : [];

            movements = Array.isArray(movementData.movements)
                ? movementData.movements
                : [];

            renderStats();
            renderInventory();
            populateProducts();
            renderMovements();

        } catch (error) {
            notice(error.message || "Unable to load inventory.");
        } finally {
            $("refreshButton").disabled = false;
        }
    }

    async function saveAdjustment(event) {
        event.preventDefault();
        notice("");

        const productId = Number($("adjustProduct").value);
        const reason = $("adjustReason").value;
        const action = $("adjustAction").value;
        const quantityText = $("adjustQuantity").value.trim();
        const notes = $("adjustNotes").value.trim();

        if (!productId) {
            notice("Please select a product.");
            return;
        }

        if (!reason || !action) {
            notice("Please select an adjustment reason and action.");
            return;
        }

        if (!/^-?\d+$/.test(quantityText)) {
            notice("Quantity must be a whole number.");
            return;
        }

        const quantity = Number(quantityText);

        if (!Number.isSafeInteger(quantity)) {
            notice("Enter a valid whole-number quantity.");
            return;
        }

        if (action === "correction") {
            if (quantity === 0 || Math.abs(quantity) > 100000000) {
                notice("Correction must be a non-zero difference within the allowed limit.");
                return;
            }
        } else if (quantity < 1 || quantity > 100000000) {
            notice("Quantity must be a positive whole number within the allowed limit.");
            return;
        }

        if (reason === "Other" && !notes) {
            notice("Please explain the reason in the notes.");
            return;
        }

        if (notes.length > 500) {
            notice("Notes must be 500 characters or fewer.");
            return;
        }

        const button = $("saveAdjustment");
        button.disabled = true;
        button.textContent = "Saving...";

        try {
            const result = await req("/api/admin/inventory/adjustments", {
                method: "POST",
                body: JSON.stringify({
                    product_id: productId,
                    reason,
                    action,
                    quantity,
                    notes
                })
            });

            $("adjustmentForm").reset();
            updateAdjustmentFields();

            await load();

            notice(
                `Stock adjustment recorded successfully. ` +
                `Previous stock: ${number(result.previous_quantity)}. ` +
                `New stock: ${number(result.new_quantity)}.`,
                "success"
            );

        } catch (error) {
            notice(error.message || "Unable to record stock adjustment.");
        } finally {
            button.disabled = false;
            button.textContent = "Record adjustment";
        }
    }

    $("refreshButton").onclick = load;

    $("searchInventory").oninput = renderInventory;
    $("searchMovements").oninput = renderMovements;

    $("adjustReason").onchange = updateAdjustmentFields;

    $("adjustmentForm").addEventListener("submit", saveAdjustment);

    $("adjustmentForm").addEventListener("reset", () => {
        setTimeout(updateAdjustmentFields, 0);
    });

    $("mobileMenu").onclick = () =>
        $("sidebar").classList.toggle("sidebar-open");

    $("logoutButton").onclick = async () => {
        try {
            await req("/api/admin/logout", { method: "POST" });
        } finally {
            location.replace("/admin/login.html");
        }
    };

    updateAdjustmentFields();

    req("/api/admin/me")
        .then(load)
        .catch(() => location.replace("/admin/login.html"));

})();
