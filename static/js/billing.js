document.addEventListener("DOMContentLoaded", () => {
    const itemsBody = document.getElementById("invoiceItemsBody");
    const addItemBtn = document.getElementById("addInvoiceItemBtn");
    const apptSelect = document.getElementById("appointment_id");
    const patientSelect = document.getElementById("patient_id");
    const loadApptBtn = document.getElementById("loadApptChargesBtn");
    const discountInput = document.getElementById("discount_amount");
    const taxInput = document.getElementById("tax_amount");
    const subtotalDisplay = document.getElementById("subtotalDisplay");
    const totalDisplay = document.getElementById("totalDisplay");

    if (!itemsBody || !addItemBtn) {
        return;
    }

    function recalculate() {
        let subtotal = 0;
        itemsBody.querySelectorAll(".invoice-item-row").forEach((row) => {
            const qty = parseFloat(row.querySelector(".item-qty")?.value || "0") || 0;
            const price = parseFloat(row.querySelector(".item-price")?.value || "0") || 0;
            const lineTotal = Math.max(0, qty * price);
            subtotal += lineTotal;
            const lineSpan = row.querySelector(".item-line-total");
            if (lineSpan) lineSpan.textContent = `$${lineTotal.toFixed(2)}`;
        });

        const discount = parseFloat(discountInput?.value || "0") || 0;
        const tax = parseFloat(taxInput?.value || "0") || 0;
        const grandTotal = Math.max(0, subtotal - discount + tax);

        if (subtotalDisplay) subtotalDisplay.textContent = `$${subtotal.toFixed(2)}`;
        if (totalDisplay) totalDisplay.textContent = `$${grandTotal.toFixed(2)}`;
    }

    function createRow(item = {}) {
        const tr = document.createElement("tr");
        tr.className = "invoice-item-row";
        const types = ["consultation", "medicine", "lab", "procedure", "other"];
        const selectedType = types.includes(item.item_type) ? item.item_type : "other";

        tr.innerHTML = `
            <td>
                <input type="hidden" name="reference_id" value="${item.reference_id || ""}">
                <select name="item_type">
                    ${types
                        .map(
                            (t) =>
                                `<option value="${t}" ${t === selectedType ? "selected" : ""}>${
                                    t.charAt(0).toUpperCase() + t.slice(1)
                                }</option>`
                        )
                        .join("")}
                </select>
            </td>
            <td><input type="text" name="description" value="${(item.description || "").replace(/"/g, "&quot;")}" placeholder="Service or medicine description" required></td>
            <td><input type="number" class="item-qty" name="quantity" min="1" value="${item.quantity || 1}" required></td>
            <td><input type="number" class="item-price" name="unit_price" step="0.01" min="0" value="${item.unit_price || "0.00"}" required></td>
            <td><span class="item-line-total">$0.00</span></td>
            <td><button type="button" class="btn btn-danger-outline btn-sm remove-inv-row">&times;</button></td>
        `;

        tr.querySelectorAll(".item-qty, .item-price").forEach((inp) => {
            inp.addEventListener("input", recalculate);
        });
        tr.querySelector(".remove-inv-row").addEventListener("click", () => {
            if (itemsBody.querySelectorAll(".invoice-item-row").length > 1) {
                tr.remove();
                recalculate();
            }
        });
        itemsBody.appendChild(tr);
        recalculate();
    }

    addItemBtn.addEventListener("click", () => createRow());
    discountInput?.addEventListener("input", recalculate);
    taxInput?.addEventListener("input", recalculate);

    itemsBody.querySelectorAll(".invoice-item-row").forEach((row) => {
        row.querySelectorAll(".item-qty, .item-price").forEach((inp) => {
            inp.addEventListener("input", recalculate);
        });
        row.querySelector(".remove-inv-row")?.addEventListener("click", () => {
            if (itemsBody.querySelectorAll(".invoice-item-row").length > 1) {
                row.remove();
                recalculate();
            }
        });
    });

    if (itemsBody.querySelectorAll(".invoice-item-row").length === 0) {
        createRow({ item_type: "consultation", description: "General Consultation", quantity: 1, unit_price: "100.00" });
    } else {
        recalculate();
    }

    loadApptBtn?.addEventListener("click", async () => {
        const apptId = apptSelect?.value;
        if (!apptId) return;
        const resp = await fetch(`/billing/api/appointment-charges/${encodeURIComponent(apptId)}`);
        const data = await resp.json();
        if (!resp.ok || !data.ok) return;

        if (patientSelect && data.patient_id) {
            patientSelect.value = String(data.patient_id);
        }
        itemsBody.innerHTML = "";
        (data.items || []).forEach((item) => createRow(item));
    });
});
