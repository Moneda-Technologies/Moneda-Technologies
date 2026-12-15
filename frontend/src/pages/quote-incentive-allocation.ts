import { orderApi } from "../api";
import { ApiError } from "../api/client";
import { quoteAllocationApi, type AllocationEmployees, type AllocationHistory, type AllocationPreview, type AllocationRecipient, type AllocationRevision, type AllocationStatus, type CustomerCommission } from "../api/quote-allocation";
import { openModal } from "../components/modal";
import { refreshIcons } from "../components/icons";
import { toast } from "../components/toast";
import type { Quotation, User } from "../types/domain";
import { exactMoney } from "../utils/commission-display";
import { escapeHtml as h, formatMoney, skeleton } from "../utils/dom";

const categories = { blankets: "Blanket", mpacks: "Underpacking", chemicals: "Chemical" };
type Category = keyof typeof categories;
const labels = { EDITABLE: "Editable", LOCKED: "Locked", VOIDED: "Voided", HISTORICAL: "Historical" };

export function canManageQuoteAllocations(user: Pick<User, "role_id" | "permissions"> | null | undefined) {
  return user?.role_id === "superadmin" || (user?.role_id === "admin" &&
    user.permissions.includes("quotations.view") && user.permissions.includes("incentives.manage"));
}

const message = (error: unknown) => error instanceof Error ? error.message : "Please try again.";
const dateTime = (value: unknown) => {
  const date = typeof value === "string" && value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
};
const roleLabel = (role: string) => role === "manager_sales_admin" ? "Manager / Sales Admin" : role.replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
const amount = (value: string | undefined, currency: string) => value === undefined ? "—" : exactMoney(value, currency);
const rateList = (lines: AllocationPreview["recipients"][number]["lines"]) => [...new Set(lines.map((line) => `${categories[line.category as Category] ?? line.category}: ${line.rate}%`))].join(" · ");

function confirmation(title: string, detail: string): Promise<boolean> {
  return new Promise((resolve) => {
    const content = document.createElement("div");
    content.innerHTML = `<p>${h(detail)}</p><div class="quote-allocation-actions"><button type="button" class="button button-secondary" data-dismiss>Cancel</button><button type="button" class="button button-primary" data-accept>${h(title)}</button></div>`;
    const dialog = openModal(title, content);
    let accepted = false;
    dialog.addEventListener("close", () => resolve(accepted), { once: true });
    content.querySelector("[data-dismiss]")?.addEventListener("click", () => dialog.close());
    content.querySelector("[data-accept]")?.addEventListener("click", () => { accepted = true; dialog.close(); });
  });
}

export function installQuoteAllocationTab(grid: HTMLElement, quote: Quotation, communications: Record<string, unknown>[], actor: User, kind: "Quotation" | "Order" = "Quotation") {
  if (!canManageQuoteAllocations(actor)) return;
  const header = grid.querySelector(".document-summary-card");
  if (!header) return;
  const details = Array.from(grid.children).filter((element): element is HTMLElement => element instanceof HTMLElement && element !== header);
  const nav = document.createElement("div");
  nav.className = "quote-allocation-tabs";
  nav.setAttribute("role", "tablist");
  nav.setAttribute("aria-label", `${kind} sections`);
  nav.innerHTML = '<button id="quote-details-tab" type="button" role="tab" aria-controls="quote-details-panel" aria-selected="true">Details</button><button id="quote-allocation-tab" type="button" role="tab" aria-controls="quote-allocation-panel" aria-selected="false" tabindex="-1">Incentive Allocation</button>';
  header.after(nav);
  const detailPanel = document.createElement("div");
  detailPanel.id = "quote-details-panel";
  detailPanel.className = "quote-details-tab-panel";
  detailPanel.setAttribute("role", "tabpanel");
  detailPanel.setAttribute("aria-labelledby", "quote-details-tab");
  detailPanel.append(...details);
  nav.after(detailPanel);
  const panel = document.createElement("section");
  panel.id = "quote-allocation-panel";
  panel.className = "quote-allocation-tab-panel";
  panel.setAttribute("role", "tabpanel");
  panel.setAttribute("aria-labelledby", "quote-allocation-tab");
  panel.hidden = true;
  detailPanel.after(panel);
  const tabs = [...nav.querySelectorAll<HTMLButtonElement>("button")];
  let opened = false;
  const select = (index: number) => {
    tabs.forEach((button, i) => { button.tabIndex = i === index ? 0 : -1; button.setAttribute("aria-selected", String(i === index)); });
    detailPanel.hidden = index === 1;
    panel.hidden = index === 0;
    if (index === 1 && !opened) {
      opened = true;
      mountAllocation(panel, quote, communications, actor, kind);
    }
  };
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => select(index));
    tab.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
      select(next); tabs[next].focus();
    });
  });
}

function mountAllocation(panel: HTMLElement, quote: Quotation, communications: Record<string, unknown>[], actor: User, kind: "Quotation" | "Order" = "Quotation") {
  const api = quoteAllocationApi(quote._id);
  const people = new Map<string, { name: string; role: string }>();
  people.set(actor._id, { name: actor.name, role: actor.role_display_name || roleLabel(actor.role_id) });
  if (quote.created_by_user_id && quote.creator_snapshot?.name) people.set(quote.created_by_user_id,
    { name: quote.creator_snapshot.name, role: roleLabel(String((quote as Quotation & { created_by_role?: string }).created_by_role ?? "")) });
  const name = (id: string | undefined) => id ? people.get(id)?.name || id : "—";
  let state: AllocationStatus;
  let customerCommission: CustomerCommission | undefined;
  const canViewCustomerCommission = actor.role_id === "superadmin";

  function customerCommissionCard() {
    if (!canViewCustomerCommission) return "";
    const commission = customerCommission;
    const recipient = commission?.recipient;
    const recorded = commission?.state === "recorded";
    const manage = commission?.customer_id ? `<a class="button button-secondary" href="/customers/${encodeURIComponent(commission.customer_id)}" data-route="/customers/${encodeURIComponent(commission.customer_id)}">Manage customer incentive</a>` : "";
    const status = recorded ? recipient?.status || "Recorded" : "Projected / awaiting OC finalization";
    const rows = recipient?.categories?.length ? recipient.categories : recipient ? [{
      category: recorded ? "Historical flat rate" : "Whole document",
      base: recipient.base, rate: recipient.rate, amount: recipient.amount,
    }] : [];
    const euro = (value: string | number | null | undefined) => h(amount(value == null ? undefined : String(value), "EUR"));
    const detail = recipient ? `<div class="customer-commission-recipient"><div><strong>${h(recipient.company || recipient.customer_id || "Customer")}</strong>${recipient.bearer ? `<small>Named bearer: ${h(recipient.bearer)}${recipient.designation ? ` (${h(recipient.designation)})` : ""}</small>` : ""}</div><span class="quote-allocation-badge">${h(status)}</span></div><div class="quote-allocation-table customer-commission-table" tabindex="0" aria-label="Customer commission"><table><thead><tr><th>Item category</th><th>Eligible value</th><th>Rate</th><th>${recorded ? "Recorded commission" : "Estimated commission"}</th></tr></thead><tbody>${rows.map(row => `<tr><th scope="row">${h(row.category)}</th><td>${euro(row.base)}</td><td>${row.rate == null ? "Not configured" : h(Number(row.rate).toFixed(2)) + "%"}</td><td>${euro(row.amount)}</td></tr>`).join("")}</tbody><tfoot><tr><th colspan="3">Total customer commission</th><td><strong>${euro(recipient.amount)}</strong></td></tr></tfoot></table></div>` :
      `<p class="quote-allocation-empty">${!commission || commission.state === "unavailable" ? "Customer commission could not be calculated or loaded." : commission.state === "not_recorded" ? "No customer commission was recorded at finalization." : commission.state === "closed" ? "This document is closed." : "No customer incentive is configured."}</p>`;
    return `<section class="panel quote-allocation-card"><div class="quote-allocation-heading"><h2>Company / Contact Commission</h2>${manage}</div>${detail}<p class="form-hint">The customer account has one incentive with one named bearer. Customer payout is blocked pending verified beneficiary mapping.</p></section>`;
  }

  function syncCustomerProjection() {
    const output = panel.querySelector("[data-combined-projection]");
    if (!output) return;
    const employee = employees?.combined_hypothetical_total;
    const customer = customerCommission?.state === "projected" ? String(customerCommission.recipient?.amount ?? "") :
      customerCommission?.state === "unconfigured" ? "0.00" : "";
    if (employee != null && /^\d+\.\d{2}$/.test(employee) && /^\d+\.\d{2}$/.test(customer)) {
      const sum = String(BigInt(employee.replace(".", "")) + BigInt(customer.replace(".", ""))).padStart(3, "0");
      output.textContent = amount(`${sum.slice(0, -2)}.${sum.slice(-2)}`, "EUR");
    } else output.textContent = "\u2014";
  }
  let current: AllocationRevision | null;
  let history: AllocationHistory;
  let order: Record<string, unknown> | undefined;
  let draft: AllocationRecipient[] = [];
  let calculation: AllocationPreview | undefined;
  let defaultPreview: AllocationPreview | undefined;
  let employeeSearch = "";
  let employeePage = 1;
  let employees: AllocationEmployees | undefined;
  let employeeError = "";
  let employeeController: AbortController | undefined;
  let employeeTimer: number | undefined;
  let rateRevision = 0;
  let resetAll = false;
  let rateSaving = false;
  let rateSaved = false;
  const rateEdits = new Map<string, Record<string, string> | null>();
  let rateCalculating = false;
  let rateError = "";
  let rateRequestId: string | undefined;
  let ratePreviewController: AbortController | undefined;
  let ratePreviewTimer: number | undefined;
  let feedback = "";
  let feedbackError = false;
  let previewError = "";
  let stale = false;
  let busy = false;
  let calculating = false;
  let historyBusy = false;
  let requestId: string | undefined;
  let previewController: AbortController | undefined;
  let previewTimer: number | undefined;
  const editable = () => state.status === "EDITABLE" && !stale;
  const showRates = () => !(state.final_oc_id || quote.converted_oc_id || order?.finalized);
  const rateTitle = `Configured / ${kind} Rates (This ${kind})`;
  const ratePending = () => resetAll || rateEdits.size > 0;
  const allocationDraftChanged = () => JSON.stringify(draft) !== JSON.stringify(current?.recipients ?? []);
  const dirty = () => !current || JSON.stringify(draft) !== JSON.stringify(current.recipients);
  const activeRates = (employee: NonNullable<typeof employees>["items"][number]) => {
    const edit = rateEdits.get(employee._id);
    return edit === null || resetAll ? employee.configured_rates : { ...employee.order_rates, ...(edit ?? {}) };
  };

  function recipientName(id: string, revision?: AllocationRevision | null) {
    return revision?.lines?.find((line) => line.recipient_user_id === id)?.recipient_snapshot?.name || name(id);
  }

  function updateEmployeePicker() {
    const picker = panel.querySelector<HTMLSelectElement>("[data-employee]");
    if (!picker) return;
    const configured = panel.querySelector<HTMLElement>("[data-configured-rates]");
    const pageProjection = panel.querySelector<HTMLElement>("[data-page-projection]");
    if (pageProjection) pageProjection.textContent = amount(employees?.combined_hypothetical_total ?? undefined, "EUR");
    syncCustomerProjection();
    if (configured) {
      configured.innerHTML = employeeError ? `<p class="form-hint">${h(employeeError)}</p>` : !employees ?
        '<p class="form-hint">Loading configured rates…</p>' : employees.items.length ?
        `<div class="quote-configured-actions"><button type="button" class="button button-secondary button-small" data-reset-order-all>Reset All to Configured Rates</button><button type="button" class="button button-secondary button-small" data-save-order-rates ${!ratePending() || rateSaving || allocationDraftChanged() || rateCalculating || rateError ? "disabled" : ""}>Save ${kind} Rates</button><span class="form-hint" data-order-rate-status role="status">${h(rateError || (rateCalculating ? "Calculating…" : ratePending() ? "Unsaved rates" : rateSaved ? `${kind} rates saved` : ""))}</span></div><div class="quote-allocation-table" tabindex="0" aria-label="Configured employee incentive projections"><table class="quote-configured-table"><thead><tr><th>Employee</th><th>Category</th><th>Eligible value</th><th>Rate (This ${kind})</th><th>Estimated incentive</th></tr></thead><tbody>${employees.items.filter((employee) => employee.eligible).map((employee) =>
          (Object.keys(categories) as Category[]).map((category, index) => {
            const projection = employee.projection.categories[category];
            const projectedAmount = projection?.status === "NO_QUOTATION_VALUE" ? amount("0.00", "EUR") : projection?.status === "UNAVAILABLE" ? "Unable to calculate" : projection?.amount == null ? "Not configured" : amount(projection.amount, "EUR");
            const currentRate = activeRates(employee)[category];
            return `<tr data-projection-user="${h(employee._id)}" data-projection-category="${category}">${index === 0 ? `<th rowspan="4" scope="rowgroup"><strong>${h(employee.name)}</strong><small>${h(roleLabel(employee.role_id))} · ${h(employee._id)}</small><small>${employee.overridden || rateEdits.has(employee._id) ? `${kind} override` : "Configured default"}</small><small class="quote-configured-status">INACTIVE — ${kind.toUpperCase()} STAGE</small><small>Individual projection: ${h(amount(employee.projection.total ?? undefined, "EUR"))}</small><button type="button" class="button button-quiet button-small" data-reset-order-user="${h(employee._id)}">Reset Employee</button></th>` : ""}<td>${categories[category]}</td><td>${h(amount(projection?.eligible_value ?? "0.00", "EUR"))}</td><td><span class="quote-order-rate-control"><input class="quote-order-rate" ${resetAll || rateSaving || allocationDraftChanged() ? "disabled" : ""} type="number" min="0" max="100" step="0.5" aria-label="${h(employee.name)} ${categories[category]} rate this ${kind.toLowerCase()}" data-order-rate-user="${h(employee._id)}" data-order-rate-category="${category}" value="${h(currentRate == null ? "" : Number(currentRate).toFixed(2))}" placeholder="-"><span aria-hidden="true">%</span></span></td><td>${h(projectedAmount)}</td></tr>`;
          }).join("") + `<tr class="quote-employee-total"><td colspan="3">Total (${h(employee.name)})</td><td><strong>${h(amount(employee.projection.total ?? undefined, "EUR"))}</strong></td></tr>`).join("")}</tbody></table></div><div class="quote-projection-summary"><div><strong>Quotation Summary (Indicative)</strong><small>These amounts are not accrued or payable until the order incentive lifecycle requirements are satisfied.</small></div><div>Quotation value<strong data-projection-quote-value>${h(amount(employees.quote_value_eur ?? undefined, "EUR"))}</strong></div><div>Hypothetical total for ${employees.items.length} displayed employees<strong data-hypothetical-total>${h(amount(employees.combined_hypothetical_total ?? undefined, "EUR"))}</strong></div></div>` :
        '<p class="form-hint">No eligible employees match this search.</p>';
      configured.querySelectorAll<HTMLInputElement>("[data-order-rate-user]").forEach((input) => input.addEventListener("change", () => {
        const employee = employees?.items.find((row) => row._id === input.dataset.orderRateUser);
        if (!employee || !editable() || !input.value || input.validity.badInput ||
            !/^\d+(?:\.\d+)?$/.test(input.value) || Number(input.value) > 100 || !Number.isInteger(Number(input.value) * 2)) {
          rateError = "Enter 0% to 100% in 0.5% steps."; updateEmployeePicker(); return;
        }
        rateError = "";
        const rates = { ...activeRates(employee), [input.dataset.orderRateCategory!]: String(Number(input.value)) };
        rateEdits.set(employee._id, Object.fromEntries(Object.entries(rates).filter(([, value]) => value !== null)) as Record<string, string>);
        rateRequestId = undefined;
        previewOrderRates();
      }));
      configured.querySelectorAll<HTMLButtonElement>("[data-reset-order-user]").forEach((button) => button.addEventListener("click", async () => {
        if (!editable() || rateSaving || resetAll || allocationDraftChanged()) return;
        if (rateEdits.has(button.dataset.resetOrderUser!) && !await confirmation("Reset Employee", "Discard this employee's unsaved rate edits'")) return;
        rateEdits.set(button.dataset.resetOrderUser!, null); rateRequestId = undefined; previewOrderRates();
      }));
      configured.querySelector("[data-reset-order-all]")?.addEventListener("click", async () => {
        if (!editable() || rateSaving || allocationDraftChanged()) return;
        if (rateEdits.size && !await confirmation("Reset All to Configured Rates", "Discard unsaved rate edits and reset this document?")) return;
        rateEdits.clear();
        resetAll = true;
        rateRequestId = undefined; previewOrderRates();
      });
      configured.querySelector("[data-save-order-rates]")?.addEventListener("click", () => void saveOrderRates());
    }
    const options = employees?.items.filter((employee) => employee.eligible && !draft.some((r) => r.user_id === employee._id)) ?? [];
    picker.innerHTML = '<option value="">Select employee</option>' + options.map((employee) =>
      `<option value="${h(employee._id)}">${h(employee.name)} (${h(roleLabel(employee.role_id))})</option>`).join("");
    syncPreview();
    picker.disabled = ratePending() || rateSaving || !options.length || busy || draft.length >= 25;
    const searchInput = panel.querySelector<HTMLInputElement>("[data-employee-search]");
    if (searchInput) searchInput.disabled = ratePending() || rateSaving;
    panel.querySelector<HTMLButtonElement>("[data-add]")!.disabled = true;
    const total = employees?.total ?? 0;
    const pageCount = employees ? Math.ceil(total / employees.page_size) : 0;
    panel.querySelector<HTMLButtonElement>("[data-employee-prev]")!.disabled = ratePending() || rateSaving || !employees || employeePage <= 1;
    panel.querySelector<HTMLButtonElement>("[data-employee-next]")!.disabled = ratePending() || rateSaving || !employees || employeePage >= pageCount;
    panel.querySelector<HTMLButtonElement>("[data-employee-retry]")!.hidden = !employeeError;
    panel.querySelector("[data-employee-status]")!.textContent = employeeError ||
      (!employees ? "Searching eligible employees…" : total ?
        `Page ${employeePage} of ${pageCount} · ${total} eligible employees${options.length ? "" : " · No additional recipients on this page"}` :
        "No eligible employees found.");
  }

  function previewOrderRates() {
    ratePreviewController?.abort(); window.clearTimeout(ratePreviewTimer);
    if (!employees?.items.length) return;
    const controller = new AbortController();
    ratePreviewController = controller;
    rateCalculating = true; rateError = "";
    updateEmployeePicker();
    ratePreviewTimer = window.setTimeout(async () => {
      try {
        const changes = employees!.items.map((employee) => ({
          user_id: employee._id,
          rates: Object.fromEntries(Object.entries(activeRates(employee)).filter(([, value]) => value !== null)) as Record<string, string>,
        }));
        const result = await api.previewOrderRates(changes, controller.signal);
        if (controller.signal.aborted || !employees) return;
        const byId = new Map(result.items.map((item) => [item.user_id, item]));
        employees.items.forEach((employee) => {
          const projection = byId.get(employee._id);
          if (projection) employee.projection = projection;
        });
        employees.combined_hypothetical_total = result.combined_hypothetical_total;
      } catch (error) {
        if (!controller.signal.aborted) rateError = message(error);
      } finally {
        if (!controller.signal.aborted) { rateCalculating = false; updateEmployeePicker(); }
      }
    }, 200);
  }

  async function saveOrderRates() {
    if (!editable() || rateSaving || allocationDraftChanged() || rateCalculating || rateError || !ratePending()) return;
    rateSaving = true;
    render();
    try {
      const changes = Array.from(rateEdits, ([user_id, rates]) => ({ user_id, rates }));
      const result = await api.saveOrderRates(rateRevision, rateRequestId ??= crypto.randomUUID(), resetAll ? null : changes);
      rateRevision = result.revision;
      rateEdits.clear(); resetAll = false; rateSaved = true; rateRequestId = undefined; rateError = "";
      try {
        const [allocation, status, latestHistory] = await Promise.all([api.current(), api.status(), api.history()]);
        state = status; current = allocation.current; history = latestHistory;
        draft = structuredClone(current?.recipients ?? []); calculation = current?.preview;
        feedback = `${kind} rates saved`; feedbackError = false;
        render();
        lookupEmployees(employeePage);
      } catch {
        stale = true;
        rateError = "Rates were saved, but the allocation could not be refreshed. Reload the page.";
        updateEmployeePicker();
      }
    } catch (error) {
      rateError = message(error);
      if (error instanceof ApiError && (error.status === 409 || error.status === 423)) stale = true;
    } finally {
      rateSaving = false;
      updateEmployeePicker();
    }
  }

  function lookupEmployees(page: number, delay = 0) {
    employeeController?.abort();
    window.clearTimeout(employeeTimer);
    employeePage = page;
    employees = undefined;
    employeeError = "";
    updateEmployeePicker();
    const controller = new AbortController();
    employeeController = controller;
    employeeTimer = window.setTimeout(async () => {
      try {
        const result = await api.employees(employeeSearch, page, controller.signal);
        if (controller.signal.aborted) return;
        const lastPage = Math.max(1, Math.ceil(result.total / result.page_size));
        if (page > lastPage) {
          lookupEmployees(lastPage);
          return;
        }
        employees = result;
      } catch (error) {
        if (!controller.signal.aborted) employeeError = message(error);
      } finally {
        if (!controller.signal.aborted) updateEmployeePicker();
      }
    }, delay);
  }

  async function load() {
    previewController?.abort(); window.clearTimeout(previewTimer);
    employeeController?.abort(); window.clearTimeout(employeeTimer);
    employees = undefined; employeeError = "";
    panel.innerHTML = `<div role="status" aria-label="Loading incentive allocation">${skeleton(5)}</div>`;
    stale = false; busy = false; calculating = false; previewError = ""; requestId = undefined;
    try {
      const [allocation, status, firstPage, orderRates, commission] = await Promise.all([
        api.current(), api.status(), api.history(), api.orderRates(),
        canViewCustomerCommission ? api.customerCommission().catch(() => undefined) : undefined,
      ]);
      customerCommission = commission;
      if (allocation.revision !== status.revision || allocation.status !== status.status || firstPage.status !== status.status)
        throw new Error("The allocation changed while loading. Reload to see the current revision.");
      state = status; current = allocation.current; history = firstPage;
      rateRevision = orderRates.revision; rateEdits.clear(); resetAll = false; rateError = "";
      order = undefined; defaultPreview = undefined;
      draft = structuredClone(current?.recipients ?? []); calculation = current?.preview;
      const orderId = status.source_order_id ?? quote.converted_order_id ?? status.final_oc_id ?? quote.converted_oc_id;
      const linkedOrder = await Promise.allSettled([orderId ? orderApi.get(orderId) : Promise.resolve(undefined)]);
      if (linkedOrder[0].status === "fulfilled") order = linkedOrder[0].value;
      render();
      if (editable()) lookupEmployees(employeePage);
    } catch (error) {
      panel.innerHTML = `<div class="panel quote-allocation-card"><div class="notice error" role="alert">${h(message(error))}</div><button type="button" class="button button-secondary" data-retry>Reload allocation</button></div>`;
      panel.querySelector("[data-retry]")?.addEventListener("click", () => void load());
    }
  }

  function applicableCategories(recipient: AllocationRecipient): Category[] {
    const orderLines = Array.isArray(order?.lines) ? order.lines : [];
    const ids = new Set([...Object.keys(recipient.rates), ...quote.lines.map((line) => (line as { category_id?: string }).category_id ?? ""),
      ...orderLines.map((line) => String(line?.category_id ?? "")),
      ...(calculation?.recipients ?? []).flatMap((r) => r.lines.map((line) => line.category))]);
    const result = (Object.keys(categories) as Category[]).filter((key) => ids.has(key));
    return result.length ? result : Object.keys(categories) as Category[];
  }

  function recipientRows() {
    return draft.map((recipient) => {
      const line = current?.lines?.find((item) => item.recipient_user_id === recipient.user_id);
      const person = people.get(recipient.user_id);
      const role = line?.recipient_snapshot?.role_id || line?.recipient_role;
      const controls = applicableCategories(recipient).map((category) => `<label class="quote-rate"><span>${categories[category]}</span><span class="quote-rate-input"><input aria-label="${h(recipientName(recipient.user_id, current))} ${categories[category]} percentage" type="number" min="0" max="100" step="0.5" placeholder="Default" value="${h(recipient.rates[category] ?? "")}" data-rate="${category}" ${!editable() || busy ? "disabled" : ""}><span aria-hidden="true">%</span></span></label>`).join("");
      return `<tr data-recipient="${h(recipient.user_id)}"><td><strong>${h(recipientName(recipient.user_id, current))}</strong>${recipient.user_id === quote.created_by_user_id ? `<small>Creator</small>` : ""}</td><td>${h((role ? roleLabel(role) : person?.role) || "—")}</td><td><div class="quote-rate-fields">${editable() ? controls : '<span data-rate-summary>—</span>'}</div></td><td class="quote-allocation-amount"><strong data-recipient-amount>—</strong><small data-recipient-breakdown></small></td>${editable() ? `<td><button type="button" class="button button-quiet button-small" data-remove aria-label="Remove ${h(recipientName(recipient.user_id, current))}" ${busy ? "disabled" : ""}>Remove</button></td>` : ""}</tr>`;
    }).join("");
  }

  function revisionRecipients(revision?: AllocationRevision) {
    const calculated = new Map(revision?.preview.recipients.map((recipient) => [recipient.user_id, recipient]));
    return new Map(revision?.recipients.map(({ user_id }) => [user_id, calculated.get(user_id)]));
  }

  function historyRows() {
    return history.items.map((revision, index) => {
      const previous = history.items[index + 1];
      const prior = revisionRecipients(previous);
      const changes = Array.from(revisionRecipients(revision), ([id, result]) => {
        const before = prior.get(id);
        const added = previous && !prior.has(id);
        prior.delete(id);
        const rates = result ? rateList(result.lines) : "No calculated lines";
        const oldRates = before && rateList(before.lines);
        return `<li>${h(recipientName(id, revision))}${added ? " (added)" : ""} <small>${h(oldRates && oldRates !== rates ? `${oldRates} → ${rates}` : rates)}</small><small>${h(amount(result?.amount, revision.preview.currency))}</small></li>`;
      });
      for (const [id, before] of prior) changes.push(`<li>${h(recipientName(id, previous))} (removed)<small>${h(before ? rateList(before.lines) : "No calculated lines")}</small></li>`);
      const confirmed = history.confirmations.find((event) => event.revision === revision.revision);
      const active = revision.revision === state.revision;
      const status = active ? state.status === "LOCKED" ? "Locked" : state.status === "VOIDED" ? "Voided" : "Current" : "Earlier revision";
      return `<tr><td>${h(dateTime(revision.created_at) || "—")}</td><td>${h(name(revision.actor_id))}</td><td>R${h(revision.revision)}</td><td>${changes.length ? `<ul>${changes.join("")}</ul>` : "No recipients"}</td><td>${h(amount(revision.preview.total, revision.preview.currency))}</td><td><span class="quote-allocation-badge" data-status="${active ? state.status : "HISTORICAL"}">${h(status)}</span>${confirmed ? `<small>Confirmed by ${h(name(confirmed.actor_id))}${dateTime(confirmed.at) ? ` · ${h(dateTime(confirmed.at))}` : ""}</small>` : ""}</td></tr>`;
    }).join("");
  }

  function progress() {
    const sent = communications.find((event) => String(event.status).toLowerCase() === "sent" && event.message_type !== "order_confirmation");
    const receipt = state.ledger?.entries.find((entry) => entry.evidence?.payment_id)?.evidence;
    const payment = state.lock_receipt_id || receipt?.payment_id;
    const hasOc = state.final_oc_id || quote.converted_oc_id;
    const orderPayment = String(order?.payment_status ?? "").replaceAll("_", " ");
    const milestones = [
      { title: "Quote Created", done: true, detail: dateTime(quote.created_at) || "Created" },
      { title: "Sent to Client", done: !!sent || quote.status.toLowerCase() === "sent", detail: sent ? dateTime(sent.created_at) || "Sent" : quote.status.toLowerCase() === "sent" ? "Sent" : "Send not recorded" },
      { title: "Incentive Allocation", done: !!state.revision, detail: state.revision ? `Revision ${state.revision} · ${labels[state.status]}` : "No saved revision" },
      { title: "Payment Confirmation", done: !!payment, detail: payment ? dateTime(receipt?.confirmed_at) || "Verified receipt recorded" : orderPayment ? `Order payment: ${orderPayment}. Verified receipt not reported.` : "Verified receipt not reported" },
      { title: "Order Confirmation", done: !!state.first_send_id, detail: state.first_send_id ? dateTime(state.first_sent_at) || "Successful client send recorded" : hasOc ? "Created · successful client send not reported" : "OC not recorded" },
    ];
    return `<ol class="quote-allocation-progress">${milestones.map(({ title, done, detail }) => `<li><i data-lucide="${done ? "circle-check" : "circle"}"></i><div><strong>${title}</strong><small>${h(detail)}</small></div></li>`).join("")}</ol>`;
  }

  function render() {
    const notice = state.status === "LOCKED" ? `Locked${dateTime(state.locked_at) ? ` on ${dateTime(state.locked_at)}` : ""}. The verified receipt and successful client OC send are recorded.` :
      state.status === "VOIDED" ? [state.void_reason || "Allocation voided", dateTime(state.voided_at), state.voided_by && `By ${name(state.voided_by)}`].filter(Boolean).join(" · ") :
      state.status === "HISTORICAL" ? "This finalized quotation has no managed allocation revision." : "Both a verified receipt and a successful client OC send are required to lock this allocation.";
    panel.innerHTML = `<div class="quote-allocation-grid"><div class="quote-allocation-main"><section class="panel quote-allocation-card"><div class="quote-allocation-heading"><h2>Incentive Allocation</h2><span class="quote-allocation-badge" data-status="${h(state.status)}">${h(labels[state.status])}</span></div><p class="muted">Select who will receive incentive for this quotation and set the percentage for each recipient. Allocation can be edited until payment is confirmed and the Order Confirmation is sent. The latest saved allocation will be captured.</p><p class="quote-allocation-note">${h(notice)}</p>${state.confirmed_revision === state.revision && state.revision ? '<p class="form-hint">Current revision confirmed by an administrator.</p>' : ""}
      ${draft.length ? `<div class="quote-allocation-table" tabindex="0" aria-label="Incentive recipients"><table><thead><tr><th>Recipient</th><th>Role</th><th>Incentive %</th><th>Calculated amount</th>${editable() ? '<th><span class="sr-only">Actions</span></th>' : ""}</tr></thead><tbody>${recipientRows()}</tbody></table></div>` : '<p class="quote-allocation-empty">No recipients in this allocation.</p>'}
      ${editable() ? `<div class="quote-allocation-add"><label><span>Search employees</span><input type="search" data-employee-search maxlength="100" value="${h(employeeSearch)}"></label><label><span>Eligible employee</span><select data-employee></select></label><button type="button" class="button button-secondary" data-add disabled>Add recipient</button></div>
      <div class="quote-allocation-add"><button type="button" class="button button-secondary button-small" data-employee-prev>Previous employees</button><button type="button" class="button button-secondary button-small" data-employee-next>Next employees</button><button type="button" class="button button-secondary button-small" data-employee-retry hidden>Retry employee lookup</button></div><p class="form-hint" data-employee-status role="status"></p>${showRates() ? `<section class="quote-configured-section" aria-label="${rateTitle}"><h3>${rateTitle}</h3><p class="form-hint">Save ${kind} Rates stores overrides for this document. Save Changes stores only selected recipients and their allocation rates.</p><div data-configured-rates></div></section>` : ""}<p class="form-hint">Use 0.5% steps. Leave a category blank to use its configured default. Remove a recipient to exclude them.</p><div class="quote-allocation-actions quote-allocation-footer"><button type="button" class="button button-secondary" data-reset>Restore Default Recipients</button><button type="button" class="button button-secondary" data-save>Save Changes</button><button type="button" class="button button-primary" data-confirm>Confirm Allocation</button></div>` : ""}
      <p data-preview-status class="form-hint" aria-live="polite"></p>${feedback ? `<div class="notice${feedbackError ? " error" : ""}" role="${feedbackError ? "alert" : "status"}">${h(feedback)}</div>` : ""}${stale ? '<button type="button" class="button button-secondary" data-reload>Reload latest allocation</button>' : ""}</section>
      ${customerCommissionCard()}</div><aside class="quote-allocation-side"><section class="panel quote-allocation-card"><h2>Allocation summary</h2><dl class="quote-allocation-summary"><div><dt>Quotation value</dt><dd data-quote-value>—</dd></div><div><dt>Selected recipients</dt><dd>${draft.length}</dd></div><div><dt>Total incentive (saved)</dt><dd>${h(amount(current?.preview.total, current?.preview.currency || "EUR"))}</dd></div><div><dt>Selected allocation projection</dt><dd data-incentive-value>—</dd></div><div><dt>Projected incentive (displayed employees)</dt><dd data-page-projection>—</dd></div>${canViewCustomerCommission ? `<div><dt>${customerCommission?.state === "recorded" ? "Recorded customer commission" : "Customer commission projection"}</dt><dd>${h(amount(customerCommission?.recipient?.amount == null ? undefined : String(customerCommission.recipient.amount), "EUR"))}</dd></div><div><dt>Combined projection (displayed employees and customer)</dt><dd data-combined-projection>&mdash;</dd></div>` : ""}<div><dt>Currency</dt><dd data-allocation-currency>—</dd></div></dl>${(state.source_order_id || quote.converted_order_id) && editable() ? '<p class="form-hint">Preview uses quotation values. The saved result uses the linked order or OC.</p>' : ""}${state.ledger && !state.ledger.reconciled ? '<p class="notice error">Ledger reconciliation requires review.</p>' : ""}</section><section class="panel quote-allocation-card"><h2>Quote Progress</h2>${progress()}</section></aside>
      <section class="panel quote-allocation-card quote-allocation-history"><div class="quote-allocation-heading"><h2>Allocation History</h2><span class="muted">${h(history.total)} saved</span></div>${history.items.length ? `<div class="quote-allocation-table" tabindex="0" aria-label="Allocation history"><table><thead><tr><th>Date and time</th><th>Updated by</th><th>Revision</th><th>Recipients and rates</th><th>Amount</th><th>Status</th></tr></thead><tbody>${historyRows()}</tbody></table></div>` : '<p class="quote-allocation-empty">No revisions saved yet.</p>'}${history.total > 25 ? `<div class="quote-allocation-actions"><button class="button button-secondary" type="button" data-history="${history.page - 1}" ${history.page <= 1 || historyBusy ? "disabled" : ""}>Newer</button><button class="button button-secondary" type="button" data-history="${history.page + 1}" ${history.page * 25 >= history.total || historyBusy ? "disabled" : ""}>Older</button></div>` : ""}</section></div>`;
    syncPreview(); refreshIcons(panel);
    panel.querySelector("[data-reload]")?.addEventListener("click", () => void load());
    updateEmployeePicker();
    const search = panel.querySelector<HTMLInputElement>("[data-employee-search]");
    search?.addEventListener("input", () => {
      employeeSearch = search.value;
      lookupEmployees(1, 200);
    });
    panel.querySelector("[data-employee-prev]")?.addEventListener("click", () => lookupEmployees(employeePage - 1));
    panel.querySelector("[data-employee-next]")?.addEventListener("click", () => lookupEmployees(employeePage + 1));
    panel.querySelector("[data-employee-retry]")?.addEventListener("click", () => lookupEmployees(employeePage));
    const picker = panel.querySelector<HTMLSelectElement>("[data-employee]");
    const add = panel.querySelector<HTMLButtonElement>("[data-add]");
    picker?.addEventListener("change", () => { if (add) add.disabled = busy || !picker.value || draft.length >= 25; });
    add?.addEventListener("click", () => {
      const employee = employees?.items.find((item) => item._id === picker?.value && item.eligible);
      if (editable() && !busy && !ratePending() && !rateSaving && employee && !draft.some((r) => r.user_id === employee._id) && draft.length < 25) {
        people.set(employee._id, { name: employee.name, role: roleLabel(employee.role_id) });
        const rates: Record<string, string> = {};
        for (const [category, value] of Object.entries(activeRates(employee))) {
          if (value !== null) rates[category] = value;
        }
        draft.push({ user_id: employee._id, rates }); changed(true);
      }
    });
    for (const row of panel.querySelectorAll<HTMLElement>("[data-recipient]")) {
      const recipient = draft.find((r) => r.user_id === row.dataset.recipient)!;
      row.querySelector("[data-remove]")?.addEventListener("click", () => { if (!busy && !ratePending() && !rateSaving && editable()) { draft = draft.filter((r) => r !== recipient); changed(true); } });
      row.querySelectorAll<HTMLInputElement>("[data-rate]").forEach((input) => input.addEventListener("input", () => {
        if (busy || ratePending() || rateSaving || !editable()) return;
        const key = input.dataset.rate!;
        if (!input.value && !input.validity.badInput) delete recipient.rates[key];
        else recipient.rates[key] = input.validity.badInput ? "invalid" : input.value;
        changed(false);
      }));
    }
    panel.querySelector("[data-reset]")?.addEventListener("click", async () => {
      if (busy || ratePending() || rateSaving || !editable()) return;
      if (allocationDraftChanged() && !await confirmation("Restore Default Recipients", "Discard unsaved recipient changes?")) return;
      busy = true;
      render();
      try {
        defaultPreview = await api.defaults();
        const { overrides } = await api.orderRates();
        draft = defaultPreview.recipients.map((r) => ({ user_id: r.user_id, rates: overrides[r.user_id] ?? {} }));
        busy = false;
        changed(true);
      } catch (error) {
        feedback = message(error); feedbackError = true; busy = false; render();
      }
    });
    panel.querySelector("[data-save]")?.addEventListener("click", () => void submit("save"));
    panel.querySelector("[data-confirm]")?.addEventListener("click", () => void submit("confirm"));
    panel.querySelectorAll<HTMLButtonElement>("[data-history]").forEach((button) => button.addEventListener("click", async () => {
      if (historyBusy || busy) return;
      historyBusy = true; render();
      try { history = await api.history(Number(button.dataset.history)); }
      catch (error) { feedback = message(error); feedbackError = true; }
      finally { historyBusy = false; render(); }
    }));
  }

  function valid() {
    return draft.length <= 25 && new Set(draft.map((r) => r.user_id)).size === draft.length && draft.every((r) =>
      Object.values(r.rates).every((value) => /^\d+(?:\.\d+)?$/.test(value) && Number(value) <= 100 && Number.isInteger(Number(value) * 2)));
  }

  function syncPreview() {
    const currency = calculation?.currency || "EUR";
    const displayed = !calculating && !previewError ? calculation : undefined;
    const quoteValue = calculation ? amount(calculation.quote_value, currency) : formatMoney(quote.totals.grand_total, quote.currency);
    for (const [selector, value] of [["[data-quote-value]", quoteValue], ["[data-incentive-value]", amount(displayed?.total, currency)], ["[data-allocation-currency]", calculation?.currency || quote.currency]]) {
      const node = panel.querySelector(selector); if (node) node.textContent = value;
    }
    for (const row of panel.querySelectorAll<HTMLElement>("[data-recipient]")) {
      const result = displayed?.recipients.find((r) => r.user_id === row.dataset.recipient);
      row.querySelector("[data-recipient-amount]")!.textContent = amount(result?.amount, currency);
      const breakdown = row.querySelector("[data-recipient-breakdown]")!;
      breakdown.textContent = result ? result.lines.map((line) => `${line.product} · ${line.rate}% · ${amount(line.amount, currency)}`).join(" / ") : "";
      const summary = row.querySelector("[data-rate-summary]");
      if (summary) summary.textContent = result ? rateList(result.lines) : "—";
    }
    const note = panel.querySelector("[data-preview-status]");
    if (note) note.textContent = calculating ? "Calculating preview…" : previewError;
    const save = panel.querySelector<HTMLButtonElement>("[data-save]");
    if (save) save.disabled = rateSaving || ratePending() || !editable() || busy || calculating || !!previewError || !displayed || !dirty();
    const confirm = panel.querySelector<HTMLButtonElement>("[data-confirm]");
    if (confirm) confirm.disabled = rateSaving || ratePending() || !editable() || busy || dirty() || !current || state.confirmed_revision === current.revision;
    const reset = panel.querySelector<HTMLButtonElement>("[data-reset]");
    if (reset) reset.disabled = busy || ratePending() || rateSaving;
    panel.querySelectorAll<HTMLInputElement | HTMLButtonElement>("[data-rate], [data-remove]").forEach((control) => {
      control.disabled = busy || ratePending() || rateSaving;
    });
    panel.querySelectorAll<HTMLInputElement>("[data-order-rate-user]").forEach((input) => {
      input.disabled = resetAll || rateSaving || allocationDraftChanged();
    });
  }

  function changed(redraw: boolean) {
    previewController?.abort(); window.clearTimeout(previewTimer);
    requestId = undefined; feedback = "";
    previewError = valid() ? "" : "Enter percentages from 0% to 100% in steps of 0.5%.";
    calculating = !previewError;
    if (redraw) render(); else syncPreview();
    if (previewError) return;
    const controller = new AbortController();
    previewController = controller;
    previewTimer = window.setTimeout(async () => {
      try {
        const result = await api.preview(draft, controller.signal);
        if (!controller.signal.aborted) calculation = result;
      } catch (error) {
        if (!controller.signal.aborted) previewError = message(error);
      } finally {
        if (!controller.signal.aborted) { calculating = false; syncPreview(); }
      }
    }, 250);
  }

  async function submit(action: "save" | "confirm") {
    if (busy || rateSaving || ratePending() || !editable() || (action === "save" ? !dirty() || !valid() || calculating || !!previewError || !calculation : !current || dirty() || state.confirmed_revision === state.revision)) return;
    busy = true; syncPreview();
    const save = action === "save";
    try {
      if (!await confirmation(save ? "Save Changes" : "Confirm Allocation", save ? "Save these recipient choices as a new revision?" : "Confirm the current saved revision? It stays editable until both financial lock events occur.")) return;
      if (save) await api.save(state.revision, requestId ??= crypto.randomUUID(), draft);
      else await api.confirm(state.revision);
      feedback = save ? "Allocation revision saved." : "Allocation confirmed.";
      feedbackError = false; toast(feedback);
      await load();
    } catch (error) {
      stale = error instanceof ApiError && (error.status === 409 || error.status === 423);
      feedback = stale ? `${message(error)} Reload the latest allocation before submitting again.` : message(error);
      feedbackError = true;
      render();
    } finally {
      busy = false; syncPreview();
    }
  }

  void load();
}
