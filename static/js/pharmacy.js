document.addEventListener("DOMContentLoaded", () => {
    const rowsContainer = document.getElementById("rxItemsContainer");
    const addBtn = document.getElementById("addRxItemBtn");
    const template = document.getElementById("rxItemTemplate");

    if (!rowsContainer || !addBtn || !template) {
        return;
    }

    function wireRemoveButtons(root) {
        root.querySelectorAll(".remove-rx-row").forEach((btn) => {
            btn.addEventListener("click", () => {
                if (rowsContainer.querySelectorAll(".rx-item-row").length > 1) {
                    btn.closest(".rx-item-row").remove();
                }
            });
        });
    }

    addBtn.addEventListener("click", () => {
        const clone = template.content.cloneNode(true);
        rowsContainer.appendChild(clone);
        wireRemoveButtons(rowsContainer);
    });

    wireRemoveButtons(rowsContainer);
});
