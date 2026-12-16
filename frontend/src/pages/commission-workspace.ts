import { commissionApi, type CommissionReport, type FinancialRow, type SettlementRow } from "../api/commission";
import { pageScaffold } from "../components/page";
import { openModal } from "../components/modal";
import { toast } from "../components/toast";
import { refreshIcons } from "../components/icons";
import { emptyState, escapeHtml as esc, formatDate, skeleton } from "../utils/dom";
import { exactMoney, financialLabel, reasonLabel } from "../utils/commission-display";
import { appStore } from "../state/store";
import { renderIncentiveConfigurator } from "./incentive-configurator";

import { renderEmployeeCommission } from "./employee-commission";

type View = "overview" | "rules" | "allocations" | "settlements";
const categories = ["EMPLOYEE_COMMISSION", "MANAGER_COMMISSION", "CUSTOMER_INCENTIVE"];
const states = ["ACCRUED", "ELIGIBLE_FOR_SETTLEMENT", "PENDING_SETTLEMENT", "PARTIALLY_SETTLED", "SETTLED", "REVERSED"];
const buckets = ["accrued", "eligible", "pending", "settled", "reversed", "recovery", "available"];
const money = (value: unknown, currency: unknown) => esc(exactMoney(value, currency));
const label = (value: unknown) => esc(financialLabel(value));
const badge = (state: unknown) => `<span class="commission-state">${label(state)}</span>`;

export async function commissionWorkspace(view: View = "overview"): Promise<HTMLElement> {
  const page = pageScaffold("Commission & incentives", "Commission workspace", "Recorded earnings, clear eligibility and traceable settlement.");
  page.classList.add("commission-workspace");
  const body = page.querySelector<HTMLElement>(".page-body")!;
  body.innerHTML = `<nav class="commission-tabs" aria-label="Commission sections">${([['overview','Overview'],['rules','Commission rules'],['allocations','Allocations'],['settlements','Settlements']] as const).filter(([key]) => key !== "rules" || appStore.can("incentives.manage")).map(([key, title]) => `<a href="/incentives/${key}" data-route="/incentives/${key}" ${view === key ? 'aria-current="page"' : ''}>${title}</a>`).join("")}</nav><div data-workspace></div>`;
  const host = body.querySelector<HTMLElement>("[data-workspace]")!;
  if (view === "rules") {
    if (!appStore.can("incentives.manage")) { host.innerHTML = emptyState("lock", "Rules access restricted", "Your existing permissions do not allow commission configuration."); return page; }
    host.innerHTML = skeleton();
    const directory = () => renderEmployeeCommission(host, () => void advanced());
    async function advanced(): Promise<void> {
      host.innerHTML = '<button type="button" class="button button-secondary employee-commission-back">Back to employee commission</button><div data-advanced-workspace></div>';
      host.querySelector("button")!.addEventListener("click", () => void directory());
      const advancedHost = host.querySelector<HTMLElement>("[data-advanced-workspace]")!;
      try {
        await renderIncentiveConfigurator(page, advancedHost);
      } catch (error) {
        advancedHost.innerHTML = `<div class="notice warning" role="alert">${esc(error instanceof Error ? error.message : "Advanced rules could not be loaded")}</div>`;
      }
    }
    await directory();
    return page;
  }
  host.innerHTML = `<section class="panel commission-filter-panel"><form data-filters class="commission-filters">
    <label class="commission-search">Search<input name="search" type="search" placeholder="Order, customer, recipient or product"></label>
    <label>From<input type="date" name="date_from"></label><label>To<input type="date" name="date_to"></label>
    <label>Category<select name="recipient_category"><option value="">All categories</option>${categories.map(c => `<option value="${c}">${label(c)}</option>`).join("")}</select></label>
    <label>Financial state<select name="state"><option value="">All states</option>${states.map(s => `<option value="${s}">${label(s)}</option>`).join("")}</select></label>
    <label>Currency<input name="currency" placeholder="EUR" maxlength="3"></label>
    <details><summary>Specific references</summary><div class="commission-reference-filters"><label>Recipient ID<input name="recipient_id" placeholder="Employee or manager ID"></label><label>Order ID<input name="order_id"></label><label>Customer ID<input name="customer_id"></label></div></details>
    <div class="commission-filter-actions"><button class="button button-dark" type="submit">Apply filters</button><button class="button button-quiet" type="reset">Reset</button></div>
  </form></section><div class="commission-report-status" role="status" aria-live="polite" data-status></div><div data-results></div>`;
  const form = host.querySelector<HTMLFormElement>("[data-filters]")!;
  const results = host.querySelector<HTMLElement>("[data-results]")!;
  const status = host.querySelector<HTMLElement>("[data-status]")!;
  let pageNumber = 1, revision = 0, recordPage = 1, historyPage = 1;
  const query = () => { const q = new URLSearchParams(); new FormData(form).forEach((v,k) => { if (String(v).trim()) q.set(k, String(v).trim()); }); q.set("page", String(pageNumber)); q.set("record_page", String(recordPage)); q.set("history_page", String(historyPage)); return q.toString(); };
  async function load(): Promise<void> {
    const current = ++revision;
    results.innerHTML = skeleton(5); results.setAttribute("aria-busy", "true"); status.textContent = "Refreshing verified financial records…";
    try {
      const data = await commissionApi.report(query());
      if (current !== revision) return;
      render(data);
      status.textContent = `Updated ${new Date(data.generated_at).toLocaleString()} · Totals cover all matching accruals; records are paginated.`;
    } catch (error) {
      if (current !== revision) return;
      results.innerHTML = `<div class="notice warning" role="alert">${esc(error instanceof Error ? error.message : "Financial records could not be loaded")}. Refresh before taking any action.</div><button class="button button-dark" data-retry>Retry</button>`;
      results.querySelector("[data-retry]")?.addEventListener("click", () => void load()); status.textContent = "Current financial information is unavailable.";
    } finally { if (current === revision) results.removeAttribute("aria-busy"); }
  }
  function render(data: CommissionReport): void {
    const totals = data.totals.map(t => `<article class="panel commission-account"><div class="commission-section-head"><div><span class="eyebrow">${esc(String(t.currency))}</span><h2>${label(t.recipient_category)}</h2></div></div><dl class="commission-metrics">${buckets.map(b => `<div ${b === "available" ? 'class="commission-available"' : ''}><dt>${label(b)}</dt><dd>${money(t[b + "_decimal"], t.currency)}</dd></div>`).join("")}</dl></article>`).join("");
    results.innerHTML = `${data.review_required ? '<div class="notice warning" role="alert">Financial reconciliation is required. Available balances are quarantined; settlement may be blocked.</div>' : ''}
      ${view === "overview" ? `<div class="commission-account-grid">${totals || emptyState("badge-euro", "No matching financial records", "Try another filter or wait for an Order Confirmation to publish an accrual.")}</div>` : ''}
      <div class="commission-policy-note"><i data-lucide="shield-check"></i><p>Accrued does not mean payable. Employee and manager settlement requires a verified positive receipt and the existing 30-day due date. Customer payouts stay blocked until beneficiary mapping and eligibility are approved.</p></div>
      ${view !== "overview" && data.totals.length ? `<details class="panel commission-summary"><summary>Filtered financial report · separate category and currency totals</summary><div class="commission-account-grid">${totals}</div></details>` : ''}
      ${view === "settlements" ? `<section class="panel commission-records"><h2>Recipient balances</h2><p class="form-hint">Separate accounts; eligible includes reserved/paid economic entitlement. Available excludes both.</p><div class="commission-table"><table><thead><tr><th>Recipient</th>${buckets.map(b => `<th>${label(b)}</th>`).join("")}</tr></thead><tbody>${data.accounts.map(a => `<tr><td data-label="Recipient"><strong>${esc(String(a.recipient_name))}</strong><small>${label(a.recipient_category)} · ${esc(String(a.currency))}</small></td>${buckets.map(b => `<td data-label="${label(b)}">${money(a[b+"_decimal"],a.currency)}</td>`).join("")}</tr>`).join("") || '<tr><td colspan="8">No matching recipient balances.</td></tr>'}</tbody></table></div></section>${settlementsTable(data)}` : allocationTable(data)}
      ${data.historical_total ? `<section class="panel commission-history"><h2>Historical records · precision unverified</h2><p>${data.historical_total} authorized retained records, separate from the exact-ledger filters and totals. No historical recalculation or payout inference is performed.</p><ul>${data.historical_records.map(r => `<li><button class="button button-quiet" data-history="${esc(String(r._id))}">${esc(String(r.order_id ?? r._id))} · ${label(r.status)}</button></li>`).join("")}</ul><div class="commission-pagination"><span>Historical page ${historyPage}</span><div><button class="button button-quiet" data-history-page="-1" ${historyPage <= 1 ? 'disabled' : ''}>Previous history</button><button class="button button-quiet" data-history-page="1" ${historyPage * data.limit >= data.historical_total ? 'disabled' : ''}>Next history</button></div></div></section>` : ''}`;
    results.querySelectorAll<HTMLButtonElement>("[data-history]").forEach(button => button.addEventListener("click", () => {
      const old = data.historical_records.find(r => r._id === button.dataset.history); if (!old) return;
      const content = document.createElement("div");
      const lines = (old.observed_lines ?? []) as Record<string, unknown>[];
      content.innerHTML = `<div class="commission-detail"><div class="notice warning">${esc(String(old.explanation))} Displayed numbers below are historical observations with unverified precision. No amount is available for payout from this view.</div><h3>${esc(String(old.order_id))}</h3>${lines.map(line => `<p><strong>${esc(String(line.product_name ?? "Historical line"))}</strong><br>Recipient: ${esc(String(line.recipient_user_id ?? line.recipient_type ?? "Unknown"))}<br>Observed base: ${esc(String(line.product_amount ?? "Not recorded"))}<br>Observed rate: ${esc(String(line.incentive_rate_snapshot ?? "Not recorded"))}%<br>Observed amount: ${esc(String(line.incentive_currency_snapshot ?? "Currency unverified"))} ${esc(String(line.incentive_amount ?? "Not recorded"))} (precision unverified)</p>`).join("") || '<p>No attributable historical line snapshots are available in your scope.</p>'}</div>`;
      openModal("Historical snapshot · read only", content, "wide");
    }));
    results.querySelectorAll<HTMLButtonElement>("[data-history-page]").forEach(button => button.addEventListener("click", () => { historyPage += Number(button.dataset.historyPage); void load(); }));
    results.querySelectorAll<HTMLButtonElement>("[data-entry]").forEach(button => button.addEventListener("click", () => { const row = data.entries.find(r => r.accrual_entry_id === button.dataset.entry); if (row) void details(row); }));
    results.querySelectorAll<HTMLButtonElement>("[data-approval]").forEach(button => button.addEventListener("click", () => { const row = data.entries.find(r => r.accrual_entry_id === button.dataset.approval); if (row) action("approve", row); }));
    results.querySelectorAll<HTMLButtonElement>("[data-settlement]").forEach(button => button.addEventListener("click", () => { const row = data.settlements.find(r => r._id === button.dataset.settlement); if (row) action("payment", undefined, row); }));
    results.querySelectorAll<HTMLButtonElement>("[data-page]").forEach(button => button.addEventListener("click", () => { if (view === "settlements") recordPage += Number(button.dataset.page); else pageNumber += Number(button.dataset.page); void load(); }));
    refreshIcons(results);
  }
  function pagination(total: number, current: number, limit: number): string {
    return `<div class="commission-pagination"><span>${total} records · page ${current}</span><div><button class="button button-quiet" data-page="-1" ${current <= 1 ? "disabled" : ""}>Previous</button><button class="button button-quiet" data-page="1" ${current * limit >= total ? "disabled" : ""}>Next</button></div></div>`;
  }
  function allocationTable(data: CommissionReport): string {
    return `<section class="panel commission-records"><div class="commission-section-head"><div><span class="eyebrow">Immutable source snapshots</span><h2>Commission allocations</h2><p>Exact recorded values, with live backend eligibility and balances.</p></div></div>${data.entries.length ? `<div class="commission-table"><table><thead><tr><th>Order / customer</th><th>Recipient</th><th>Product / base / rate</th><th>Accrued</th><th>Available</th><th>State</th><th>Review</th></tr></thead><tbody>${data.entries.map(r => `<tr><td data-label="Order / customer"><strong>${esc(r.order_number)}</strong><small>${esc(r.customer_name)}</small></td><td data-label="Recipient"><strong>${esc(r.recipient_name)}</strong><small>${label(r.recipient_category)}</small></td><td data-label="Product / base / rate">${esc(r.product_name)}<small>${money(r.base_decimal, r.currency)} · ${esc(String(r.rate_decimal))}%</small></td><td data-label="Accrued" class="commission-money">${money(r.accrued_decimal, r.currency)}</td><td data-label="Available" class="commission-money">${money(r.available_decimal, r.currency)}</td><td data-label="State">${badge(r.state)}</td><td data-label="Review"><button class="button button-quiet" data-entry="${esc(r.accrual_entry_id)}">Details</button>${r.can_approve ? `<button class="button button-primary" data-approval="${esc(r.accrual_entry_id)}">Approve</button>` : ''}</td></tr>`).join("")}</tbody></table></div>${pagination(data.total, pageNumber, data.limit)}` : emptyState("files", "No matching allocations", "Adjust your filters. Only records within your authorized scope are shown.")}</section>`;
  }
  function settlementsTable(data: CommissionReport): string {
    return `<section class="panel commission-records"><div class="commission-section-head"><div><span class="eyebrow">Approval and recorded payment history</span><h2>Settlements</h2><p>Approve a specific allocation from its detail view. Payment recording confirms an internal record; it does not transfer funds.</p></div><a class="button button-dark" href="/incentives/allocations" data-route="/incentives/allocations">Review allocations</a></div>${data.settlements.length ? `<div class="commission-table"><table><thead><tr><th>Recipient / reference</th><th>Amount</th><th>State</th><th>Approved</th><th>Payment recorded</th><th>Review</th></tr></thead><tbody>${data.settlements.map(r => `<tr><td data-label="Recipient / reference"><strong>${esc(r.recipient_name)}</strong><small>${esc(String(r.payment_reference ?? r._id))}</small></td><td data-label="Amount">${money(r.amount_decimal, r.currency)}</td><td data-label="State">${badge(r.status)}</td><td data-label="Approved">${esc(String(r.approver_name ?? r.approved_by))}<small>${formatDate(r.approved_at)}</small></td><td data-label="Payment recorded">${esc(String(r.recording_name ?? "Not recorded"))}<small>${formatDate(r.payment_date)} · ${esc(String(r.payment_method ?? "—"))}</small></td><td data-label="Review"><button class="button button-quiet" data-settlement="${esc(r._id)}">${r.can_record ? "Record / cancel" : "Details"}</button></td></tr>`).join("")}</tbody></table></div>${pagination(data.settlement_total, recordPage, data.limit)}` : emptyState("wallet-cards", "No matching settlements", "Approved reservations and completed payments appear here. Accrued amounts are never automatically paid.")}</section>`;
  }
  async function details(row: FinancialRow): Promise<void> {
    const content = document.createElement("div"); content.innerHTML = skeleton();
    const dialog = openModal("Allocation detail", content, "wide");
    try {
      const fresh = await commissionApi.report(`accrual_entry_id=${encodeURIComponent(row.accrual_entry_id)}`);
      const entry = fresh.entries[0]; if (!entry) throw new Error("This allocation is no longer available in your scope.");
      content.innerHTML = `<div class="commission-detail"><h3>${esc(entry.order_number)} · ${esc(entry.recipient_name)}</h3>${badge(entry.state)}<dl class="commission-detail-list">${[["Customer",entry.customer_name],["Product",entry.product_name],["Calculation base",exactMoney(entry.base_decimal,entry.currency)],["Applied fixed rate",`${entry.rate_decimal}%`],["Recorded accrual",exactMoney(entry.accrued_decimal,entry.currency)],["Calculated",entry.calculated_at],["Created by",entry.created_by],["Publication",entry.publication_id],["Accrual entry",entry.accrual_entry_id]].map(([k,v]) => `<div><dt>${esc(String(k))}</dt><dd>${esc(String(v ?? "Not recorded"))}</dd></div>`).join("")}</dl><dl class="commission-metrics">${buckets.map(b => `<div><dt>${label(b)}</dt><dd>${money(entry[b+"_decimal"], entry.currency)}</dd></div>`).join("")}</dl>
        ${entry.reasons.length ? `<div class="notice warning"><ul>${entry.reasons.map(r => `<li>${esc(reasonLabel(r))}</li>`).join("")}</ul></div>` : '<p>Eligibility evidence is verified by the backend.</p>'}
        <h3>Financial audit trail</h3><ul class="commission-timeline">${fresh.movements.map(m => `<li><strong>${label(m.entry_type)} · ${money(m.amount_decimal,m.currency)}</strong><small>${formatDate(m.created_at)} · ${esc(String(m.created_by))}</small><code>${esc(String(m.source_operation_id))}</code></li>`).join("") || '<li>No settlement or reversal movements recorded.</li>'}</ul>
        ${fresh.reversals.map(r => `<p class="notice warning">Reversal: ${esc(String(r.reason))} · ${money(r.amount_decimal, entry.currency)}. Recovery obligation: ${money(r.recovery_decimal, entry.currency)}.</p>`).join("")}
        <div class="modal-actions">${entry.can_reverse ? '<button class="button button-quiet" data-reverse>Record reversal</button>' : ''}${entry.can_approve ? '<button class="button button-primary" data-approve>Approve settlement</button>' : ''}</div></div>`;
      content.querySelector("[data-approve]")?.addEventListener("click", () => { dialog.close(); action("approve", entry); });
      content.querySelector("[data-reverse]")?.addEventListener("click", () => { dialog.close(); action("reverse", entry); });
    } catch (error) { content.innerHTML = `<p role="alert">${esc(error instanceof Error ? error.message : "Detail unavailable")}</p>`; }
  }
  async function action(kind: "approve" | "reverse" | "payment", entry?: FinancialRow, settlement?: SettlementRow): Promise<void> {
    let changed = false;
    try {
      if (kind === "payment" && settlement) {
        const fresh = await commissionApi.settlement(settlement._id);
        changed = JSON.stringify([settlement.amount_decimal, settlement.currency, settlement.status, settlement.recipient_id]) !== JSON.stringify([fresh.amount_decimal, fresh.currency, fresh.status, fresh.recipient_id]);
        settlement = { ...settlement, ...fresh, can_record: settlement.can_record && fresh.status === "PENDING_SETTLEMENT", can_cancel: settlement.can_cancel && fresh.status === "PENDING_SETTLEMENT" };
      } else if (kind === "approve" && entry) {
        const fresh = (await commissionApi.report(`accrual_entry_id=${encodeURIComponent(entry.accrual_entry_id)}`)).entries[0];
        if (!fresh?.can_approve) throw new Error("This allocation is no longer eligible. Refresh the workspace.");
        changed = JSON.stringify(entry) !== JSON.stringify(fresh); entry = fresh;
      }
    } catch (error) { toast(error instanceof Error ? error.message : "Current facts unavailable"); return; }
    const content = document.createElement("div"); const idempotencyKey = crypto.randomUUID();
    content.innerHTML = `<form class="stack-form commission-action-form">${changed ? '<p role="alert">Facts changed since the workspace loaded. Review the current facts and confirm again.</p>' : ""}<p>${kind === "payment" ? 'Record only an already completed payment. No bank transfer will be executed.' : kind === "reverse" ? 'This appends a linked correction. Paid excess becomes a separate recovery obligation; no automatic deduction occurs.' : 'Approval reserves an exact amount. Payment recording is a separate action.'}</p>
      <strong>${esc(entry?.recipient_name ?? settlement?.recipient_name ?? "")} · ${esc(entry?.currency ?? settlement?.currency ?? "")}</strong>
      <p>Current status: ${badge(String(entry?.state ?? settlement?.status ?? "Unavailable"))} ? Beneficiary reference: ${esc(String(entry?.recipient_id ?? settlement?.recipient_id ?? "Unavailable"))}</p>
      ${kind !== "payment" ? '<label>Exact amount<input name="amount" inputmode="decimal" pattern="[0-9]+([.][0-9]{1,2})?" required placeholder="0.00"></label>' : `<p>${money(settlement?.amount_decimal, settlement?.currency)}</p><label>Action<select name="operation"><option value="payment">Record completed payment</option><option value="cancel">Cancel unpaid reservation</option></select></label><label data-payment>Payment reference<input name="payment_reference" maxlength="500" required></label><label data-payment>Payment method<input name="payment_method" maxlength="500" required></label><label data-payment>Payment date<input name="payment_date" type="date" required></label>`}
      <label data-reason ${kind === "reverse" ? '' : 'hidden'}>Reason<textarea name="reason" maxlength="500" ${kind === "reverse" ? 'required' : ''}></textarea></label>
      <label class="commission-confirm"><input type="checkbox" required> I confirm the recipient, currency and financial action above.</label>
      <p class="field-error" role="alert" data-action-error></p><div class="modal-actions"><button type="button" class="button button-quiet" data-close-action>Cancel</button><button class="button button-primary" type="submit">Confirm ${kind === "payment" ? "recording" : kind}</button></div></form>`;
    const dialog = openModal(kind === "payment" ? "Settlement review" : kind === "approve" ? "Approve settlement" : "Record linked reversal", content);
    const actionForm = content.querySelector<HTMLFormElement>("form")!;
    content.querySelector("[data-close-action]")?.addEventListener("click", () => dialog.close());
    if (kind === "payment" && !settlement?.can_record && !settlement?.can_cancel) { actionForm.innerHTML = `<p>${badge(settlement?.status)}</p><p>Payment reference: ${esc(String(settlement?.payment_reference ?? "Not recorded"))}</p><p>Approved by: ${esc(String(settlement?.approver_name ?? "—"))}</p><p>Recorded by: ${esc(String(settlement?.recording_name ?? "—"))}</p><p>${formatDate(settlement?.payment_date)}</p>`; return; }
    actionForm.querySelector("[name=operation]")?.addEventListener("change", () => {
      const cancel = (actionForm.elements.namedItem("operation") as HTMLSelectElement).value === "cancel";
      actionForm.querySelectorAll<HTMLElement>("[data-payment]").forEach(el => { el.hidden = cancel; el.querySelector("input")!.required = !cancel; });
      const reason = actionForm.querySelector<HTMLElement>("[data-reason]")!; reason.hidden = !cancel; reason.querySelector("textarea")!.required = cancel;
    });
    if (kind === "payment" && !settlement?.can_record) {
      const operation = actionForm.elements.namedItem("operation") as HTMLSelectElement;
      operation.querySelector<HTMLOptionElement>('option[value="payment"]')!.disabled = true;
      operation.value = "cancel"; operation.dispatchEvent(new Event("change"));
    }
    let busy = false;
    actionForm.addEventListener("submit", async event => {
      event.preventDefault(); if (busy) return; busy = true;
      const submit = actionForm.querySelector<HTMLButtonElement>("[type=submit]")!; submit.disabled = true;
      const values = new FormData(actionForm);
      try {
        if (kind === "payment" && settlement) {
          const current = await commissionApi.settlement(settlement._id);
          const cancel = values.get("operation") === "cancel";
          const body = { idempotency_key: idempotencyKey, state_token: current.state_token,
            ...(cancel ? { reason: values.get("reason") } : { payment_reference: values.get("payment_reference"), payment_method: values.get("payment_method"), payment_date: `${values.get("payment_date")}T00:00:00Z` }) };
          const authorization = await commissionApi.authorize(cancel ? "cancel" : "payment", body, settlement._id);
          if (!confirm(`Review current server facts (they may have changed):\n${JSON.stringify(authorization.facts, null, 2)}\nConfirm this ${cancel ? "cancellation" : "payment recording"}?`)) { busy = false; submit.disabled = false; return; }
          await commissionApi.finish(settlement._id, { ...body, authorization_token: authorization.authorization_token }, cancel);
        } else if (entry) {
          const current = await commissionApi.report(`accrual_entry_id=${encodeURIComponent(entry.accrual_entry_id)}`);
          if (kind === "approve") {
            const fresh = current.entries[0];
            if (!fresh?.can_approve) throw new Error("Allocation changed or is no longer eligible");
            const body = { idempotency_key: idempotencyKey, accrual_entry_ids: [fresh.accrual_entry_id], recipient_id: fresh.recipient_id, recipient_category: fresh.recipient_category, currency: fresh.currency, amount_decimal: values.get("amount"), balance_token: current.balance_token };
            const authorization = await commissionApi.authorize("approval", body);
            if (!confirm(`Review current server facts (they may have changed):\n${JSON.stringify(authorization.facts, null, 2)}\nConfirm this approval?`)) { busy = false; submit.disabled = false; return; }
            await commissionApi.approve({ ...body, authorization_token: authorization.authorization_token });
          }
          else await commissionApi.reverse({ idempotency_key: idempotencyKey, accrual_entry_id: entry.accrual_entry_id, amount_decimal: values.get("amount"), balance_token: current.balance_token, reason: values.get("reason") });
        }
        dialog.close(); toast("Financial record saved"); await load();
      } catch (error) {
        content.querySelector<HTMLElement>("[data-action-error]")!.textContent = `${error instanceof Error ? error.message : "Action failed"}. No success is assumed. Refresh the workspace before a changed request.`;
        // An ambiguous network outcome must never be retried as a new payout.
        submit.textContent = "Close and refresh to review"; submit.disabled = true;
        results.innerHTML = '<div class="notice warning">Financial data may have changed. Refresh before continuing.</div><button class="button button-dark" data-refresh>Refresh workspace</button>';
        results.querySelector("[data-refresh]")?.addEventListener("click", () => void load());
      }
    });
  }
  form.addEventListener("submit", e => { e.preventDefault(); pageNumber = recordPage = 1; void load(); });
  form.addEventListener("reset", () => { setTimeout(() => { pageNumber = recordPage = 1; void load(); }, 0); });
  if (location.pathname === "/incentives/customer") (form.elements.namedItem("recipient_category") as HTMLSelectElement).value = "CUSTOMER_INCENTIVE";
  await load(); return page;
}
