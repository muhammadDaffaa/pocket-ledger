document.addEventListener("DOMContentLoaded", () => {
    const settingsDeleteDialog = document.querySelector("#settings-delete-dialog");
    const settingsDeleteForm = settingsDeleteDialog?.querySelector("[data-settings-delete-form]");
    if (settingsDeleteDialog && settingsDeleteForm) {
        const nameField = settingsDeleteDialog.querySelector("[data-settings-delete-name]");
        document.querySelectorAll("[data-settings-delete]").forEach((button) => {
            button.addEventListener("click", () => {
                settingsDeleteForm.action = button.dataset.settingsDeleteUrl;
                nameField.textContent = button.dataset.settingsDeleteName;
                settingsDeleteDialog.showModal();
            });
        });
        settingsDeleteDialog.querySelector("[data-settings-delete-cancel]")?.addEventListener("click", () => {
            settingsDeleteDialog.close();
        });
        settingsDeleteDialog.addEventListener("click", (event) => {
            if (event.target === settingsDeleteDialog) settingsDeleteDialog.close();
        });
    }

    const deleteDialog = document.querySelector("#transaction-delete-dialog");
    const deleteForm = deleteDialog?.querySelector(".transaction-delete-form");
    let normalDeleteInitiator = null;
    if (deleteDialog && deleteForm) {
        const typeField = deleteDialog.querySelector("[data-delete-dialog-type]");
        const dateField = deleteDialog.querySelector("[data-delete-dialog-date]");
        const amountField = deleteDialog.querySelector("[data-delete-dialog-amount]");

        document.querySelectorAll("[data-delete-transaction]").forEach((button) => {
            button.addEventListener("click", () => {
                normalDeleteInitiator = button;
                typeField.textContent = `${button.dataset.deleteType} · ${button.dataset.deleteDescription}`;
                dateField.textContent = button.dataset.deleteDate;
                amountField.textContent = button.dataset.deleteAmount;
                deleteForm.action = button.dataset.deleteUrl;

                const previewUrl = `${button.dataset.deleteUrl}-preview`.replace("/delete-preview", "/delete-preview");
                fetch(previewUrl, { headers: { Accept: "application/json" } })
                    .then((response) => response.json().then((payload) => ({ response, payload })))
                    .then(({ response, payload }) => {
                        if (response.status === 404) {
                            deleteForm.action = button.dataset.deleteUrl;
                            deleteDialog.showModal();
                            return;
                        }
                        if (!response.ok) throw new Error(payload.message || "Unable to inspect delete dependency.");
                        if (payload.has_balance_correction) {
                            openLinkedDeleteDialog(button, payload);
                        } else {
                            deleteDialog.showModal();
                        }
                    })
                    .catch((error) => {
                        const linkedError = document.querySelector("[data-linked-delete-error]");
                        if (linkedError) {
                            linkedError.textContent = error.message;
                            linkedError.hidden = false;
                        }
                    });
            });
        });

        deleteDialog.querySelector("[data-delete-cancel]")?.addEventListener("click", () => {
            deleteDialog.close();
        });
        deleteDialog.addEventListener("click", (event) => {
            if (event.target === deleteDialog) deleteDialog.close();
        });
        deleteDialog.addEventListener("cancel", (event) => {
            event.preventDefault();
            deleteDialog.close();
        });
        deleteDialog.addEventListener("keydown", (event) => {
            if (event.key === "Escape") {
                event.preventDefault();
                deleteDialog.close();
            }
        });
        deleteDialog.addEventListener("close", () => {
            deleteForm.removeAttribute("action");
            normalDeleteInitiator?.focus();
        });
    }

    const linkedDeleteDialog = document.querySelector("#linked-delete-dialog");
    const linkedDeleteForm = linkedDeleteDialog?.querySelector(".linked-delete-form");
    let linkedDeleteInitiator = null;

    function openLinkedDeleteDialog(button, payload) {
        linkedDeleteInitiator = button;
        linkedDeleteDialog.querySelector("[data-linked-delete-transaction]").textContent =
            `${button.dataset.deleteType} · ${button.dataset.deleteDescription} · ${button.dataset.deleteDate}`;
        linkedDeleteDialog.querySelector("[data-linked-delete-correction]").textContent =
            `Correction transaction #${payload.correction_transaction_id}`;
        linkedDeleteDialog.querySelector("[data-linked-delete-account]").textContent =
            payload.affected_account_name || `Account #${payload.affected_account_id}`;
        linkedDeleteDialog.querySelector("[data-linked-delete-correction-amount]").textContent =
            new Intl.NumberFormat("id-ID", {
                style: "currency",
                currency: "IDR",
                maximumFractionDigits: 0,
            }).format(payload.correction_amount || 0);
        linkedDeleteForm.action = button.dataset.deleteUrl;
        linkedDeleteForm.querySelector("[data-linked-delete-correction-id]").value =
            payload.correction_id || "";
        linkedDeleteForm.querySelector("[data-linked-delete-referenced-id]").value =
            payload.referenced_transaction_id || "";
        linkedDeleteForm.querySelector("[data-linked-delete-movement-id]").value =
            payload.related_movement_id || "";
        const error = linkedDeleteDialog.querySelector("[data-linked-delete-error]");
        error.hidden = true;
        error.textContent = "";
        linkedDeleteDialog.showModal();
        linkedDeleteForm.querySelector("[data-linked-delete-cancel]").focus();
    }

    async function submitLinkedDelete(mode) {
        if (!linkedDeleteForm) return;
        linkedDeleteForm.querySelector("[data-linked-delete-mode]").value = mode;
        const formData = new FormData(linkedDeleteForm);
        try {
            const response = await fetch(linkedDeleteForm.action, {
                method: "POST",
                headers: { Accept: "application/json" },
                body: formData,
            });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok) {
                const message = payload.message || payload.detail?.message || "Delete could not be completed.";
                const error = linkedDeleteDialog.querySelector("[data-linked-delete-error]");
                error.textContent = message;
                error.hidden = false;
                window.plToast?.("error", `Failed to delete: ${message}`);
                return;
            }
            window.plFlashNext?.("success", "Transaction deleted (including its linked balance correction).");
            window.location.assign("/transactions");
        } catch (error) {
            const errorField = linkedDeleteDialog.querySelector("[data-linked-delete-error]");
            errorField.textContent = "Delete could not be completed. Please try again.";
            errorField.hidden = false;
            window.plToast?.("error", "Failed to delete: could not reach the server. Nothing was deleted — please try again.");
        }
    }

    linkedDeleteDialog?.querySelector("[data-linked-delete-cancel]")
        ?.addEventListener("click", () => linkedDeleteDialog.close());
    linkedDeleteDialog?.addEventListener("click", (event) => {
        if (event.target === linkedDeleteDialog) linkedDeleteDialog.close();
    });
    linkedDeleteDialog?.addEventListener("cancel", (event) => {
        event.preventDefault();
        linkedDeleteDialog.close();
    });
    linkedDeleteDialog?.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            event.preventDefault();
            linkedDeleteDialog.close();
        }
    });
    linkedDeleteDialog?.addEventListener("close", () => {
        linkedDeleteInitiator?.focus();
    });
    linkedDeleteDialog?.querySelector("[data-linked-correction-only]")
        ?.addEventListener("click", () => submitLinkedDelete("CORRECTION_ONLY"));
    linkedDeleteDialog?.querySelector("[data-linked-delete-both]")
        ?.addEventListener("click", () => {
            if (window.confirm("Delete both the balance correction and the referenced transaction?")) {
                submitLinkedDelete("BOTH");
            }
        });

    document.querySelectorAll("[data-auto-submit]").forEach((input) => {
        input.addEventListener("change", () => input.form?.requestSubmit());
    });

    document.querySelectorAll("[data-batch-form]").forEach((batchForm) => {
        const rowContainer = batchForm.querySelector("[data-batch-rows]");
        const rowTemplate = batchForm.querySelector("[data-batch-template]");
        let rowIndex = 0;

        function prepareRow(row) {
            rowIndex += 1;
            row.querySelectorAll("[data-batch-field]").forEach((input) => {
                const fieldName = input.dataset.batchField;
                const id = `${batchForm.dataset.batchForm}-${rowIndex}-${fieldName}`;
                input.id = id;
                row.querySelector(`[data-batch-label="${fieldName}"]`).htmlFor = id;
            });
        }

        function updateRows() {
            const rows = [...rowContainer.querySelectorAll("[data-batch-row]")];
            rows.forEach((row) => {
                const removeButton = row.querySelector("[data-batch-remove]");
                removeButton.disabled = rows.length === 1;
                removeButton.title = rows.length === 1 ? "At least one row is required" : "Remove row";
            });
        }

        function updateSavingsSubtype(row) {
            const kind = row.querySelector('[data-batch-field="kind"]');
            const subtype = row.querySelector('[data-batch-field="subtype"]');
            if (!kind || !subtype) return;
            const savingsOption = subtype.querySelector('[value="SAVINGS_FUND"]');
            savingsOption.disabled = kind.value === "LIABILITY";
            if (savingsOption.disabled && subtype.value === "SAVINGS_FUND") subtype.value = "BANK";
        }

        function updateCategoryParent(row) {
            const txType = row.querySelector('[data-batch-field="tx_type"]');
            const parent = row.querySelector("[data-category-parent-select]");
            if (!txType || !parent) return;
            [...parent.options].forEach((option) => {
                option.hidden = Boolean(option.value) && !(
                    txType.value === "ALLOCATION"
                        ? ["EXPENSE", "ALLOCATION"].includes(option.dataset.parentTxType)
                        : option.dataset.parentTxType === txType.value
                );
            });
            if (parent.selectedOptions[0]?.hidden) parent.value = "";
        }

        rowContainer.querySelectorAll("[data-batch-row]").forEach(prepareRow);
        rowContainer.querySelectorAll("[data-batch-row]").forEach(updateSavingsSubtype);
        rowContainer.querySelectorAll("[data-batch-row]").forEach(updateCategoryParent);
        updateRows();

        batchForm.addEventListener("click", (event) => {
            const addButton = event.target.closest("[data-batch-add]");
            if (addButton) {
                const row = rowTemplate.content.firstElementChild.cloneNode(true);
                rowContainer.append(row);
                prepareRow(row);
                updateSavingsSubtype(row);
                updateCategoryParent(row);
                updateRows();
                row.querySelector("input")?.focus();
                return;
            }

            const removeButton = event.target.closest("[data-batch-remove]");
            if (removeButton && rowContainer.querySelectorAll("[data-batch-row]").length > 1) {
                removeButton.closest("[data-batch-row]").remove();
                updateRows();
            }
        });

        batchForm.addEventListener("change", (event) => {
            if (event.target.matches('[data-batch-field="kind"]')) {
                updateSavingsSubtype(event.target.closest("[data-batch-row]"));
            }
            if (event.target.matches('[data-batch-field="tx_type"]')) {
                updateCategoryParent(event.target.closest("[data-batch-row]"));
            }
        });
    });

    function updateCategoryEditorParent(form) {
        const txType = form.querySelector("[data-category-tx-type]");
        const parent = form.querySelector("[data-category-parent-select]");
        if (!txType || !parent) return;
        [...parent.options].forEach((option) => {
            option.hidden = Boolean(option.value) && !(
                    txType.value === "ALLOCATION"
                        ? ["EXPENSE", "ALLOCATION"].includes(option.dataset.parentTxType)
                        : option.dataset.parentTxType === txType.value
                );
        });
        if (parent.selectedOptions[0]?.hidden) parent.value = "";
    }

    document.querySelectorAll("[data-category-editor]").forEach((form) => {
        updateCategoryEditorParent(form);
        form.addEventListener("change", (event) => {
            if (event.target.matches("[data-category-tx-type]")) updateCategoryEditorParent(form);
        });
    });

    const cycleType = document.querySelector("[data-cycle-type]");
    const anchorField = document.querySelector("[data-payday-anchor-field]");
    if (cycleType && anchorField) {
        const anchorInput = anchorField.querySelector("input");
        const updateAnchorField = () => {
            const selectedType = cycleType.type === "radio"
                ? document.querySelector("[data-cycle-type]:checked")?.value
                : cycleType.value;
            const payday = selectedType === "PAYDAY";
            anchorField.classList.toggle("hidden", !payday);
            anchorInput.disabled = !payday;
            anchorInput.required = payday;
        };
        document.querySelectorAll("[data-cycle-type]").forEach((input) => {
            input.addEventListener("change", updateAnchorField);
        });
        updateAnchorField();
    }

    function parseIdrInput(value) {
        const normalized = value.trim().replace(/^rp\s*/i, "");
        if (!normalized) return { digits: "", formatted: "" };
        if (/^\d+$/.test(normalized)) {
            return {
                digits: normalized,
                formatted: normalized.replace(/\B(?=(\d{3})+(?!\d))/g, "."),
            };
        }
        if (/^\d{1,3}(?:\.\d{3})+$/.test(normalized)) {
            const digits = normalized.replace(/\./g, "");
            return { digits, formatted: digits.replace(/\B(?=(\d{3})+(?!\d))/g, ".") };
        }
        return null;
    }

    document.querySelectorAll("[data-idr-form]").forEach((idrForm) => {
        const visibleInputs = [
            ...idrForm.querySelectorAll("[data-idr-visible]"),
            ...(idrForm.id
                ? document.querySelectorAll(`[form="${idrForm.id}"][data-idr-visible]`)
                : []),
        ];
        visibleInputs.forEach((input) => {
            const hiddenInput = input.parentElement.querySelector("[data-idr-value]");
            const initial = parseIdrInput(input.value || hiddenInput.value);
            if (!initial) {
                input.setCustomValidity("Enter whole Rupiah amounts using digits and thousands separators only");
                return;
            }
            input.value = initial.formatted;
            hiddenInput.value = initial.digits;

            input.addEventListener("focus", () => {
                input.value = hiddenInput.value;
                input.setCustomValidity("");
                input.select();
            });

            input.addEventListener("input", () => {
                const parsed = parseIdrInput(input.value);
                if (!parsed) {
                    input.setCustomValidity(
                        "Use whole Rupiah digits, such as 500000 or 500.000"
                    );
                    return;
                }
                input.setCustomValidity("");
                hiddenInput.value = parsed.digits;
                if (input.value !== parsed.digits) {
                    input.value = parsed.digits;
                    input.setSelectionRange(input.value.length, input.value.length);
                }
            });

            input.addEventListener("blur", () => {
                const parsed = parseIdrInput(input.value);
                if (!parsed) return;
                hiddenInput.value = parsed.digits;
                input.value = parsed.formatted;
            });
        });
    });

    const parentPlanForm = document.querySelector("[data-parent-plan-form]");
    if (parentPlanForm) {
        const selector = parentPlanForm.querySelector("[data-budget-category-selector]");
        let dirty = false;
        const money = (value) => new Intl.NumberFormat("id-ID", {
            style: "currency",
            currency: "IDR",
            maximumFractionDigits: 0,
        }).format(value);
        const amountInputs = [
            ...parentPlanForm.querySelectorAll("[data-idr-value]"),
        ];
        const updateDerivedTotals = () => {
            const ceiling = Number.parseInt(
                parentPlanForm.querySelector("[name='category_amount']")?.value,
                10,
            ) || 0;
            const childTotal = [
                ...parentPlanForm.querySelectorAll("[name='child_amount']"),
            ].reduce(
                (sum, input) => sum + (Number.parseInt(input.value, 10) || 0),
                0,
            );
            const allocated = parentPlanForm.querySelector("[data-parent-allocated]");
            const unallocated = parentPlanForm.querySelector("[data-parent-unallocated]");
            // Auto ceiling: filled subcategories lock the ceiling to
            // their total; it unlocks only when every subcategory is 0.
            const ceilingVisible = parentPlanForm.querySelector("[data-ceiling-input]");
            const ceilingHidden = parentPlanForm.querySelector("[name='category_amount']");
            const autoNote = parentPlanForm.querySelector("[data-ceiling-auto-note]");
            const effectiveCeiling = childTotal > 0 ? childTotal : ceiling;
            if (ceilingVisible) {
                ceilingVisible.readOnly = childTotal > 0;
                if (childTotal > 0) ceilingVisible.value = String(childTotal);
            }
            if (ceilingHidden && childTotal > 0) ceilingHidden.value = String(childTotal);
            if (autoNote) autoNote.textContent = childTotal > 0
                ? "(auto = total of subcategories, locked)"
                : "(manual — locks to the subcategory total once subcategories are filled)";
            if (allocated) allocated.textContent = money(childTotal);
            if (unallocated) unallocated.textContent = money(effectiveCeiling - childTotal);
        };
        parentPlanForm.addEventListener("input", (event) => {
            if (event.target.matches("[data-idr-visible]")) dirty = true;
            queueMicrotask(updateDerivedTotals);
        });
        amountInputs.forEach((input) => {
            input.addEventListener("change", () => {
                dirty = true;
                updateDerivedTotals();
            });
        });
        selector?.addEventListener("change", () => {
            if (dirty && !window.confirm("Discard unsaved changes and switch Category?")) {
                selector.value = selector.dataset.currentValue;
                return;
            }
            const period = document.querySelector("[name='parent_category_id']")?.form;
            const periodId = period?.dataset.periodId
                || parentPlanForm.action.match(/periods\/(\d+)/)?.[1];
            if (periodId) {
                const params = new URLSearchParams({
                    edit_period: periodId,
                    edit_section: "spending",
                    parent_category_id: selector.value,
                });
                window.location.assign(`/budgeting?${params}`);
            }
        });
    }

    const form = document.querySelector("[data-transaction-form]");
    if (!form) return;

    const modeInput = form.querySelector("[name='tx_type']");
    const modeButtons = [...form.querySelectorAll("[data-mode-select]")];
    const modePanels = [...form.querySelectorAll("[data-mode-panel]")];
    const itemTemplates = {
        EXPENSE: document.querySelector("#expense-item-row-template"),
    };
    const paymentTemplate = document.querySelector("#payment-row-template");
    const incomeTemplate = document.querySelector("#income-entry-row-template");
    const transferTemplate = document.querySelector("#transfer-entry-row-template");
    const saveButton = form.querySelector("[data-save-transaction]");
    const expenseTotal = form.querySelector("[data-expense-total]");
    const allocatedTotal = form.querySelector("[data-allocated-total]");
    const remainingTotal = form.querySelector("[data-remaining-total]");
    const actualDateInput = form.querySelector("[name='tx_date']");
    let cycleContextRequest;

    function updateSubcategoryRow(row) {
        const parentSelect = row.querySelector("[data-item-category]");
        const childSelect = row.querySelector("[data-item-subcategory]");
        const childValue = row.querySelector("[data-child-value]");
        if (!parentSelect || !childSelect || !childValue) return;
        const parentId = parentSelect.value;
        const matching = [...childSelect.options].filter(
            (option) => option.value && option.dataset.parentCategory === parentId,
        );
        [...childSelect.options].forEach((option) => {
            if (option.value) {
                option.hidden = !matching.includes(option);
                option.disabled = !matching.includes(option);
            }
        });
        if (!matching.some((option) => option.value === childSelect.value)) {
            childSelect.value = "";
        }
        childValue.value = childSelect.value;
        childSelect.disabled = !parentId || matching.length === 0;
    }

    form.querySelectorAll("[data-expense-item]").forEach(updateSubcategoryRow);

    async function refreshCycleContext() {
        const txDate = actualDateInput?.value;
        if (!txDate || !form.dataset.cycleContextUrl) return;
        cycleContextRequest?.abort();
        cycleContextRequest = new AbortController();
        const params = new URLSearchParams({ tx_date: txDate });
        if (form.dataset.plannedPeriodId) {
            params.set("planned_period_id", form.dataset.plannedPeriodId);
        }
        try {
            const response = await fetch(
                `${form.dataset.cycleContextUrl}?${params}`,
                { signal: cycleContextRequest.signal, headers: { Accept: "application/json" } },
            );
            if (!response.ok) return;
            const context = await response.json();
            form.querySelectorAll("[data-income-cycle-label]").forEach((label) => {
                label.textContent = context.cycle_label || "No configured cycle";
            });
            form.querySelectorAll("[data-transfer-cycle-label]").forEach((label) => {
                label.textContent = context.cycle_label || "No configured cycle";
            });
            const rows = [...form.querySelectorAll("[data-transfer-row]")];
            await Promise.all(rows.map(async (row) => {
                const destination = row.querySelector("[data-transfer-destination]")?.value;
                const savingsContext = row.querySelector("[data-savings-transfer-context]");
                if (!destination || !savingsContext) {
                    savingsContext?.classList.add("hidden");
                    return;
                }
                const rowParams = new URLSearchParams(params);
                rowParams.set("destination_account_id", destination);
                const rowResponse = await fetch(
                    `${form.dataset.cycleContextUrl}?${rowParams}`,
                    { signal: cycleContextRequest.signal, headers: { Accept: "application/json" } },
                );
                if (!rowResponse.ok) return;
                const rowContext = await rowResponse.json();
                savingsContext.classList.toggle("hidden", !rowContext.goal_name);
                if (!rowContext.goal_name) return;
                savingsContext.querySelector("[data-savings-goal-name]").textContent = rowContext.goal_name;
                savingsContext.querySelector("[data-transfer-date]").textContent = rowContext.transfer_date;
                savingsContext.querySelector("[data-row-cycle-label]").textContent = rowContext.cycle_label || "No configured cycle";
                savingsContext.querySelector("[data-cycle-warning]").textContent = rowContext.warning || "";
                savingsContext.querySelector("[data-cycle-warning]").classList.toggle("hidden", !rowContext.warning);
            }));
        } catch (error) {
            if (error.name !== "AbortError") throw error;
        }
    }

    const money = (value) => new Intl.NumberFormat("id-ID", {
        style: "currency",
        currency: "IDR",
        maximumFractionDigits: 0,
    }).format(value);

    const numbers = (selector) => [...form.querySelectorAll(selector)]
        .map((input) => Number.parseInt(input.value, 10) || 0);

    function updateMode(mode) {
        modeInput.value = mode;
        modeButtons.forEach((button) => {
            button.setAttribute("aria-pressed", String(button.dataset.modeSelect === mode));
        });
        modePanels.forEach((panel) => {
            panel.classList.toggle("hidden", panel.dataset.modePanel !== mode);
            panel.querySelectorAll("input, select, textarea").forEach((input) => {
                input.disabled = panel.dataset.modePanel !== mode;
            });
        });
        updateTotals();
        refreshCycleContext();
    }

    function updateTotals() {
        const type = modeInput.value;
        const items = numbers("[data-item-amount]:not(:disabled)");
        const total = items.reduce((sum, amount) => sum + amount, 0);
        const allocated = numbers("[data-payment-amount]:not(:disabled)")
            .reduce((sum, amount) => sum + amount, 0);
        const remaining = total - allocated;

        if (expenseTotal) expenseTotal.textContent = money(total);
        if (allocatedTotal) allocatedTotal.textContent = money(allocated);
        if (remainingTotal) {
            remainingTotal.textContent = money(remaining);
            remainingTotal.classList.toggle("remaining-zero", remaining === 0);
            remainingTotal.classList.toggle("remaining-nonzero", remaining !== 0);
        }

        const batchTotal = numbers("[data-batch-amount]:not(:disabled)")
            .reduce((sum, amount) => sum + amount, 0);
        const batchTotalLabel = type === "INCOME"
            ? form.querySelector("[data-income-batch-total]")
            : type === "TRANSFER"
                ? form.querySelector("[data-transfer-batch-total]")
                : null;
        if (batchTotalLabel) batchTotalLabel.textContent = money(batchTotal);
        const batchRows = [...form.querySelectorAll(`[data-mode-panel="${type}"] [data-entry-row]`)];

        const validMode = type === "EXPENSE"
            ? total > 0 && remaining === 0
            : type === "INCOME"
                ? batchRows.length > 0 && batchRows.every((row) =>
                    Number.parseInt(row.querySelector("[name='batch_income_amount']")?.value, 10) > 0
                    && row.querySelector("[name='batch_income_destination_account_id']")?.value
                    && row.querySelector("[name='batch_income_category_id']")?.value)
                : type === "TRANSFER"
                    ? batchRows.length > 0 && batchRows.every((row) =>
                    Number.parseInt(row.querySelector("[name='batch_transfer_amount']")?.value, 10) > 0
                    && row.querySelector("[name='batch_transfer_source_account_id']")?.value
                    && row.querySelector("[name='batch_transfer_destination_account_id']")?.value
                    && row.querySelector("[name='batch_transfer_source_account_id']")?.value
                    !== row.querySelector("[name='batch_transfer_destination_account_id']")?.value)
                    : type === "LIABILITY_REPAYMENT"
                        ? Number.parseInt(form.querySelector("[name='liability_repayment_amount']")?.value, 10) > 0
                            && form.querySelector("[name='liability_repayment_asset_id']")?.value
                            && form.querySelector("[name='liability_repayment_liability_id']")?.value
                        : type === "LIABILITY_DISBURSEMENT"
                            ? Number.parseInt(form.querySelector("[name='liability_disbursement_amount']")?.value, 10) > 0
                                && form.querySelector("[name='liability_disbursement_liability_id']")?.value
                                && form.querySelector("[name='liability_disbursement_asset_id']")?.value
                            : false;
        saveButton.disabled = !validMode || !form.checkValidity();
    }

    function addRow(list, template) {
        const row = template.content.firstElementChild.cloneNode(true);
        row.querySelectorAll("input, select, textarea").forEach((input) => {
            if (input.tagName === "SELECT") input.selectedIndex = 0;
            else input.value = "";
        });
        list.append(row);
        updateSubcategoryRow(row);
        row.querySelector("input, select")?.focus();
        updateTotals();
        refreshCycleContext();
    }

    form.addEventListener("click", (event) => {
        const modeButton = event.target.closest("[data-mode-select]");
        if (modeButton) updateMode(modeButton.dataset.modeSelect);
        const addItemButton = event.target.closest("[data-add-item]");
        if (addItemButton) {
            const panel = addItemButton.closest("[data-mode-panel]");
            addRow(panel.querySelector("[data-item-list]"), itemTemplates[modeInput.value]);
        }
        const addPaymentButton = event.target.closest("[data-add-payment]");
        if (addPaymentButton) {
            const panel = addPaymentButton.closest("[data-mode-panel]");
            addRow(panel.querySelector("[data-payment-list]"), paymentTemplate);
        }
        const addIncomeButton = event.target.closest("[data-add-income]");
        if (addIncomeButton) {
            addRow(form.querySelector("[data-income-list]"), incomeTemplate);
        }
        const addTransferButton = event.target.closest("[data-add-transfer]");
        if (addTransferButton) {
            addRow(form.querySelector("[data-transfer-list]"), transferTemplate);
        }
        const removeButton = event.target.closest("[data-remove-row]");
        if (removeButton) {
            const rows = removeButton.closest("[data-row-list]").querySelectorAll("[data-entry-row]");
            if (rows.length > 1) removeButton.closest("[data-entry-row]").remove();
            updateTotals();
        }
    });

    form.addEventListener("input", updateTotals);
    form.addEventListener("change", (event) => {
        updateTotals();
        const expenseRow = event.target.closest("[data-expense-item]");
        if (expenseRow && event.target.matches("[data-item-category]")) {
            expenseRow.querySelector("[data-item-subcategory]").value = "";
            updateSubcategoryRow(expenseRow);
        }
        if (expenseRow && event.target.matches("[data-item-subcategory]")) {
            const childValue = expenseRow.querySelector("[data-child-value]");
            if (childValue) childValue.value = event.target.value;
        }
        if (event.target === actualDateInput || event.target.matches("[data-transfer-destination]")) {
            refreshCycleContext();
        }
        // Allocation default suggestion: choosing a destination
        // pre-selects its suggested allocation category. The user
        // can still change or clear the picker before saving.
        if (event.target.matches("[data-transfer-destination]")) {
            const row = event.target.closest("[data-transfer-row]");
            const picker = row?.querySelector("[data-allocation-picker]");
            const suggested = event.target.selectedOptions[0]
                ?.dataset.suggestedAllocation;
            if (picker) picker.value = suggested || "";
        }
        if (event.target.matches("[data-liability-picker]")) {
            const panel = event.target.closest("[data-mode-panel]");
            const picker = panel?.querySelector("[data-allocation-picker]");
            const suggested = event.target.selectedOptions[0]
                ?.dataset.suggestedAllocation;
            if (picker) picker.value = suggested || "";
        }
    });
    updateMode(modeInput.value);
});