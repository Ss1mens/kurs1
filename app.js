const formatMoney = value =>
    new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB" }).format(value);

const escapeHtml = value => String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

async function api(url, options = {}) {
    const response = await fetch(url, {
        headers: { "Content-Type": "application/json" },
        ...options
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Ошибка сервера");
    return data;
}

function showToast(message, isError = false) {
    const toast = document.querySelector("#toast");
    toast.textContent = message;
    toast.className = `toast show${isError ? " error" : ""}`;
    setTimeout(() => toast.className = "toast", 2500);
}

function openPage(pageId) {
    document.querySelectorAll(".page").forEach(page =>
        page.classList.toggle("active", page.id === pageId)
    );
    document.querySelectorAll(".tab").forEach(tab =>
        tab.classList.toggle("active", tab.dataset.page === pageId)
    );
}

async function loadSummary() {
    const data = await api("/api/summary");
    document.querySelector("#product-count").textContent = data.product_count;
    document.querySelector("#total-quantity").textContent = data.total_quantity;
    document.querySelector("#total-value").textContent = formatMoney(data.total_value);
    document.querySelector("#low-stock").textContent = data.low_stock;
}

async function loadProducts() {
    const products = await api("/api/products");
    const body = document.querySelector("#products-body");
    const empty = document.querySelector("#products-empty");
    const select = document.querySelector("#movement-product");

    empty.hidden = products.length > 0;
    body.innerHTML = products.map(product => `
        <tr>
            <td><strong>${escapeHtml(product.name)}</strong></td>
            <td>${escapeHtml(product.article)}</td>
            <td>${escapeHtml(product.category)}</td>
            <td class="${product.quantity <= 5 ? "stock-low" : ""}">${product.quantity} шт.</td>
            <td>${formatMoney(product.price)}</td>
            <td><button class="danger delete-product" data-id="${product.id}">Удалить</button></td>
        </tr>
    `).join("");

    select.innerHTML = products.length
        ? products.map(product =>
            `<option value="${product.id}">${escapeHtml(product.name)} — остаток ${product.quantity}</option>`
        ).join("")
        : '<option value="">Сначала добавьте товар</option>';

    document.querySelectorAll(".delete-product").forEach(button => {
        button.addEventListener("click", async () => {
            if (!confirm("Удалить товар и его историю операций?")) return;
            try {
                await api(`/api/products/${button.dataset.id}`, { method: "DELETE" });
                showToast("Товар удален");
                await refreshAll();
            } catch (error) {
                showToast(error.message, true);
            }
        });
    });
}

async function loadHistory() {
    const movements = await api("/api/movements");
    const body = document.querySelector("#history-body");
    document.querySelector("#history-empty").hidden = movements.length > 0;
    body.innerHTML = movements.map(item => `
        <tr>
            <td>${escapeHtml(item.created_at)}</td>
            <td>${escapeHtml(item.product_name)}<br><small>${escapeHtml(item.product_article)}</small></td>
            <td class="${item.operation === "Приход" ? "operation-in" : "operation-out"}">${item.operation}</td>
            <td>${item.quantity} шт.</td>
            <td>${escapeHtml(item.comment || "—")}</td>
        </tr>
    `).join("");
}

async function refreshAll() {
    await Promise.all([loadSummary(), loadProducts(), loadHistory()]);
}

document.querySelectorAll(".tab").forEach(tab =>
    tab.addEventListener("click", () => openPage(tab.dataset.page))
);

document.querySelector(".go-products").addEventListener("click", () => {
    openPage("products");
    document.querySelector("#product-form").classList.remove("hidden");
});

document.querySelector("#show-product-form").addEventListener("click", () =>
    document.querySelector("#product-form").classList.toggle("hidden")
);

document.querySelector("#cancel-product").addEventListener("click", () =>
    document.querySelector("#product-form").classList.add("hidden")
);

document.querySelector("#product-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    try {
        await api("/api/products", { method: "POST", body: JSON.stringify(data) });
        form.reset();
        form.elements.quantity.value = 0;
        form.elements.price.value = 0;
        form.classList.add("hidden");
        showToast("Товар добавлен в базу данных");
        await refreshAll();
    } catch (error) {
        showToast(error.message, true);
    }
});

document.querySelector("#movement-form").addEventListener("submit", async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    if (!data.product_id) {
        showToast("Сначала добавьте товар", true);
        return;
    }
    try {
        await api("/api/movements", { method: "POST", body: JSON.stringify(data) });
        form.elements.quantity.value = 1;
        form.elements.comment.value = "";
        showToast("Операция сохранена");
        await refreshAll();
        openPage("history");
    } catch (error) {
        showToast(error.message, true);
    }
});

refreshAll().catch(error => showToast(`Сервер недоступен: ${error.message}`, true));
