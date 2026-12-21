(() => {
    "use strict";

    const $ = id => document.getElementById(id);

    let rows = [];
    let currentImages = [];
    let pendingFiles = [];
    let previewUrls = [];

    const esc = value =>
        String(value ?? "").replace(/[&<>"']/g, char => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[char]);

    const etb = value =>
        (Number(value || 0) / 100).toLocaleString("en-ET", {
            style: "currency",
            currency: "ETB"
        });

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
        } catch {}

        if (response.status === 401) {
            location.replace("/admin/login.html");
            throw new Error("Please sign in again.");
        }

        if (!response.ok) {
            throw new Error(data.error || "Request failed.");
        }

        return data;
    }

    function notice(message) {
        $("notice").textContent = message;
        $("notice").hidden = !message;
    }

    function releasePreviewUrls() {
        previewUrls.forEach(url => URL.revokeObjectURL(url));
        previewUrls = [];
    }

    function clearImageSelection() {
        pendingFiles = [];
        releasePreviewUrls();

        if ($("productImages")) {
            $("productImages").value = "";
        }

        renderImages();
    }

    function reset() {
        $("productForm").reset();
        $("productId").value = "";

        $("stock").value = 0;
        $("minimum").value = 0;
        $("warranty").value = 0;
        $("active").checked = true;
        $("featured").checked = false;
        $("stock").disabled = false;

        $("formTitle").textContent = "Add a product";
        $("saveProduct").textContent = "Save product";

        currentImages = [];
        clearImageSelection();
        renderImages();
    }

    function render() {
        const query = $("searchProducts").value.trim().toLowerCase();

        const list = rows.filter(product =>
            [
                product.sku,
                product.product_name_en,
                product.product_name_am,
                product.model_number,
                product.brand_name,
                product.category_name
            ].some(value =>
                String(value || "").toLowerCase().includes(query)
            )
        );

        $("productRows").innerHTML = list.map(product => `
            <tr>
                <td>
                    <b>${esc(product.product_name_en)}</b>
                    ${product.model_number
                        ? `<small>${esc(product.model_number)}</small>`
                        : ""}
                </td>
                <td>${esc(product.sku)}</td>
                <td>
                    ${esc(product.category_name)}
                    ${product.brand_name
                        ? `<small>${esc(product.brand_name)}</small>`
                        : ""}
                </td>
                <td>${etb(product.selling_price)}</td>
                <td>${Number(product.quantity_on_hand) -
                    Number(product.quantity_reserved)}</td>
                <td>${product.is_active ? "Active" : "Inactive"}</td>
                <td>
                    <button class="table-action"
                        data-edit="${product.product_id}">
                        Edit
                    </button>
                </td>
            </tr>
        `).join("") || `
            <tr><td colspan="7">No matching products.</td></tr>
        `;
    }

    async function load() {
        notice("");

        try {
            const [categories, brands, products] = await Promise.all([
                req("/api/admin/catalog/categories"),
                req("/api/admin/catalog/brands"),
                req("/api/admin/catalog/products")
            ]);

            $("category").innerHTML =
                categories.items
                    .filter(item => item.is_active)
                    .map(item => `
                        <option value="${item.category_id}">
                            ${esc(item.name_en)}
                        </option>
                    `).join("") ||
                '<option value="">Create an active category first</option>';

            $("brand").innerHTML =
                '<option value="">No brand</option>' +
                brands.items
                    .filter(item => item.is_active)
                    .map(item => `
                        <option value="${item.brand_id}">
                            ${esc(item.brand_name)}
                        </option>
                    `).join("");

            rows = products.items;
            render();

        } catch (error) {
            notice(error.message);
        }
    }

    function payload() {
        return {
            sku: $("sku").value,
            product_name_en: $("nameEn").value,
            product_name_am: $("nameAm").value,
            category_id: $("category").value,
            brand_id: $("brand").value || null,
            model_number: $("model").value,
            selling_price: Math.round(Number($("price").value) * 100),
            purchase_cost: $("cost").value === ""
                ? null
                : Math.round(Number($("cost").value) * 100),
            warranty_months: Number($("warranty").value),
            opening_stock: Number($("stock").value),
            minimum_stock: Number($("minimum").value),
            is_featured: $("featured").checked,
            is_active: $("active").checked,
            description_en: $("descEn").value,
            description_am: $("descAm").value
        };
    }

    async function loadImages(productId) {
        const data = await req(
            `/api/admin/catalog/products/${productId}/images`
        );

        currentImages = data.items || [];
        renderImages();
    }

    function renderImages() {
        const grid = $("imagePreview");
        const count = $("imageCount");
        const help = $("imageHelp");

        if (!grid || !count || !help) return;

        const total = currentImages.length + pendingFiles.length;

        count.textContent = `${total} / 5 images`;

        const existingHtml = currentImages.map(image => `
            <div class="product-image-card">
                <img
                    src="${esc(image.image_path)}"
                    alt="Product image"
                    loading="lazy"
                >
                ${image.is_primary
                    ? '<span class="image-primary-label">Primary</span>'
                    : ""}
                <div class="image-card-actions">
                    ${!image.is_primary
                        ? `<button type="button"
                            class="table-action"
                            data-primary="${image.image_id}">
                            Make primary
                           </button>`
                        : ""}
                    <button type="button"
                        class="table-action image-delete-button"
                        data-delete="${image.image_id}">
                        Delete
                    </button>
                </div>
            </div>
        `).join("");

        const pendingHtml = pendingFiles.map((file, index) => `
            <div class="product-image-card pending-image">
                <img
                    src="${previewUrls[index] || ""}"
                    alt="${esc(file.name)}"
                >
                <span class="image-primary-label">Pending upload</span>
                <div class="image-card-actions">
                    <button type="button"
                        class="table-action image-delete-button"
                        data-remove-pending="${index}">
                        Remove
                    </button>
                </div>
            </div>
        `).join("");

        grid.innerHTML = existingHtml + pendingHtml;

        if (!currentImages.length && !pendingFiles.length) {
            grid.innerHTML =
                '<p class="muted">No product images added yet.</p>';
        }

        if (!$("productId").value) {
            help.textContent =
                "Select images now. They will upload after the product is saved.";
        } else if (pendingFiles.length) {
            help.textContent =
                "Selected images are waiting to be uploaded.";
        } else {
            help.textContent =
                "Manage the existing images or select additional images.";
        }

        if ($("productImages")) {
            $("productImages").disabled = total >= 5;
        }
    }

    async function uploadPendingImages(productId) {
        if (!pendingFiles.length) return;

        const formData = new FormData();

        pendingFiles.forEach(file => {
            formData.append("images", file);
        });

        const response = await fetch(
            `/api/admin/catalog/products/${productId}/images`,
            {
                method: "POST",
                credentials: "same-origin",
                body: formData
            }
        );

        let data = {};
        try {
            data = await response.json();
        } catch {}

        if (response.status === 401) {
            location.replace("/admin/login.html");
            throw new Error("Please sign in again.");
        }

        if (!response.ok) {
            throw new Error(data.error || "Image upload failed.");
        }

        clearImageSelection();
        await loadImages(productId);
    }

    async function saveProduct(event) {
        event.preventDefault();
        notice("");

        const button = $("saveProduct");
        button.disabled = true;

        try {
            let productId = $("productId").value;
            const editing = Boolean(productId);

            if (editing) {
                await req(`/api/admin/catalog/products/${productId}`, {
                    method: "PUT",
                    body: JSON.stringify(payload())
                });
            } else {
                const result = await req("/api/admin/catalog/products", {
                    method: "POST",
                    body: JSON.stringify(payload())
                });

                productId = result.product_id;

                if (!productId) {
                    throw new Error(
                        "Product was saved, but the server did not return its ID."
                    );
                }

                $("productId").value = productId;
            }

            $("stock").disabled = true;

            if (pendingFiles.length) {
                await uploadPendingImages(productId);
            }

            await load();

            if (editing || currentImages.length || !pendingFiles.length) {
                reset();
                notice("Product saved successfully.");
            }

        } catch (error) {
            notice(error.message);
        } finally {
            button.disabled = false;
        }
    }

    async function selectPrimary(imageId) {
        const productId = $("productId").value;

        if (!productId) return;

        try {
            await req(
                `/api/admin/catalog/products/${productId}/images/${imageId}/primary`,
                { method: "PUT" }
            );

            await loadImages(productId);
            notice("Primary image updated successfully.");

        } catch (error) {
            notice(error.message);
        }
    }

    async function deleteImage(imageId) {
        const productId = $("productId").value;

        if (!productId) return;

        if (!confirm("Are you sure you want to delete this image?")) {
            return;
        }

        try {
            await req(
                `/api/admin/catalog/products/${productId}/images/${imageId}`,
                { method: "DELETE" }
            );

            await loadImages(productId);
            notice("Product image deleted successfully.");

        } catch (error) {
            notice(error.message);
        }
    }

    function editProduct(product) {
        $("productId").value = product.product_id;
        $("sku").value = product.sku;
        $("nameEn").value = product.product_name_en;
        $("nameAm").value = product.product_name_am || "";
        $("category").value = product.category_id;
        $("brand").value = product.brand_id || "";
        $("model").value = product.model_number || "";
        $("price").value = (product.selling_price / 100).toFixed(2);

        $("cost").value = product.purchase_cost === null
            ? ""
            : (product.purchase_cost / 100).toFixed(2);

        $("warranty").value = product.warranty_months;
        $("minimum").value = product.minimum_stock;
        $("featured").checked = !!product.is_featured;
        $("active").checked = !!product.is_active;
        $("descEn").value = product.description_en || "";
        $("descAm").value = product.description_am || "";

        $("stock").value = product.quantity_on_hand;
        $("stock").disabled = true;

        $("formTitle").textContent =
            "Edit product (use Inventory to change stock)";

        $("saveProduct").textContent = "Update product";

        currentImages = [];
        clearImageSelection();
        loadImages(product.product_id).catch(error => notice(error.message));

        window.scrollTo({ top: 0, behavior: "smooth" });
    }

    $("productForm").addEventListener("submit", saveProduct);

    $("productRows").addEventListener("click", event => {
        const id = event.target.dataset.edit;

        if (!id) return;

        const product = rows.find(
            item => item.product_id === Number(id)
        );

        if (product) editProduct(product);
    });

    $("clearProduct").onclick = reset;
    $("refreshButton").onclick = load;
    $("searchProducts").oninput = render;

    $("mobileMenu").onclick = () =>
        $("sidebar").classList.toggle("sidebar-open");

    $("logoutButton").onclick = async () => {
        try {
            await req("/api/admin/logout", { method: "POST" });
        } finally {
            location.replace("/admin/login.html");
        }
    };

    if ($("productImages")) {
        $("productImages").addEventListener("change", event => {
            const selected = Array.from(event.target.files || []);
            const productId = $("productId").value;

            const remaining =
                5 - currentImages.length - pendingFiles.length;

            const accepted = [];

            for (const file of selected) {
                if (accepted.length >= remaining) break;

                if (![
                    "image/jpeg",
                    "image/png",
                    "image/webp"
                ].includes(file.type)) {
                    notice(`${file.name}: unsupported image format.`);
                    continue;
                }

                if (file.size > 5 * 1024 * 1024) {
                    notice(`${file.name}: maximum image size is 5 MB.`);
                    continue;
                }

                accepted.push(file);
            }

            if (accepted.length < selected.length && remaining <= 0) {
                notice("A product can have a maximum of five images.");
            }

            pendingFiles.push(...accepted);

            releasePreviewUrls();
            previewUrls = pendingFiles.map(file =>
                URL.createObjectURL(file)
            );

            if (accepted.length && !notice.textContent) {
                notice("");
            }

            renderImages();
            event.target.value = "";
        });
    }

    if ($("imagePreview")) {
        $("imagePreview").addEventListener("click", event => {
            const primaryId = event.target.dataset.primary;
            const deleteId = event.target.dataset.delete;
            const pendingIndex = event.target.dataset.removePending;

            if (primaryId) {
                selectPrimary(primaryId);
            } else if (deleteId) {
                deleteImage(deleteId);
            } else if (pendingIndex !== undefined) {
                pendingFiles.splice(Number(pendingIndex), 1);

                releasePreviewUrls();
                previewUrls = pendingFiles.map(file =>
                    URL.createObjectURL(file)
                );

                renderImages();
            }
        });
    }

    window.addEventListener("beforeunload", releasePreviewUrls);

    req("/api/admin/me")
        .then(load)
        .catch(() => location.replace("/admin/login.html"));

})();
