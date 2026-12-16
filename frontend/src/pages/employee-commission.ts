import { api, jsonBody } from "../api/client";
import { openModal } from "../components/modal";
import { toast } from "../components/toast";
import { escapeHtml as esc, skeleton } from "../utils/dom";

const endpoint = "/admin/commission-employees";
const slots = {
  creator: "Creator Incentive",
  manager: "Manager Incentive",
  second_manager: "Second Manager Incentive",
} as const;
const categories: Record<string, string> = {
  blankets: "Printing Blankets", mpacks: "Underpacking", chemicals: "Chemicals & Maintenance",
};
const statuses = { INHERIT: "Inherit default", ENABLED: "Custom rate", DISABLED: "Disabled" } as const;
type Slot = keyof typeof slots;
type Status = keyof typeof statuses;
type Person = { id: string; name: string; role: string; role_id: string };
type Employee = Person & { email: string | null; managers: Person[]; summary: string; designation?: string | null };
type Directory = { items: Employee[]; roles: Record<string, string>; page: number; pages: number; total: number };
type Category = { id: string; saved_rate: number | null; status: Status; has_setting: boolean; effective_rate: number | null; source: string; effective_status: string; maximum: number | null; issue: string | null };
type Settings = { client_type: string; segments: { id: string; label: string }[]; employee: Employee; slots: Record<Slot, { recipient: Person | null; issue: string | null; editable: boolean; categories: Category[] }> };
type Draft = { status: Status; rate: string };
const managerNames = (employee: Employee) => employee.managers.map(manager => manager.name).join(", ") || "Unassigned";
const message = (error: unknown) => error instanceof Error ? error.message : "Request failed";
const sourceLabels: Record<string, string> = {
  PERSON_CATEGORY: "Individual category setting", PERSON_CUSTOMER: "Individual customer setting",
  PERSON_PRODUCT: "Individual product setting", PERSON_CLIENT_TYPE: "Individual segment setting",
  PERSON_PERSON: "Individual setting", PERSON_DEFAULT: "Individual default",
  CUSTOMER_ROLE: "Customer rule", PRODUCT_ROLE: "Product rule", CATEGORY_ROLE: "Category rule",
  CLIENT_TYPE_ROLE: "Customer segment rule", ROLE_DEFAULT: "Role default",
};

export async function renderEmployeeCommission(host: HTMLElement, showAdvanced: () => void): Promise<void> {
  host.innerHTML = `<section class="panel employee-commission">
    <header class="employee-commission-heading"><h2>Employee commission</h2>
      <button class="button button-secondary" type="button" data-advanced>Advanced rules</button></header>
    <div class="employee-commission-filters">
      <label>Search employees<input type="search" data-search placeholder="Name, email or role"></label>
      <label>Role<select data-role><option value="">All roles</option></select></label>
    </div>
    <div data-employee-results></div>
  </section>`;
  const search = host.querySelector<HTMLInputElement>("[data-search]")!;
  const role = host.querySelector<HTMLSelectElement>("[data-role]")!;
  const results = host.querySelector<HTMLElement>("[data-employee-results]")!;
  let page = 1;
  let revision = 0;
  let timer: number | undefined;
  host.querySelector("[data-advanced]")!.addEventListener("click", showAdvanced);

  async function load(): Promise<void> {
    const request = ++revision;
    results.innerHTML = skeleton(4);
    try {
      const query = new URLSearchParams({ q: search.value.trim(), role: role.value, page: String(page) });
      const data = await api<Directory>(`${endpoint}?${query}`);
      if (request !== revision || !host.contains(results)) return;
      if (role.options.length === 1) {
        for (const [id, label] of Object.entries(data.roles)) role.add(new Option(label, id));
      }
      const rows = data.items.map(employee => `<tr>
        <th scope="row"><button type="button" class="employee-commission-name" data-settings="${esc(employee.id)}">${esc(employee.name)}</button></th>
        <td>${esc(employee.email || "—")}</td><td>${esc(employee.role)}</td><td>${esc(managerNames(employee))}</td>
        <td>${esc(employee.summary)}</td><td><button type="button" class="button button-secondary" data-settings="${esc(employee.id)}" aria-label="Manage commission for ${esc(employee.name)}">Manage</button></td>
      </tr>`).join("");
      results.innerHTML = `${rows ? `<div class="table-wrap"><table class="employee-commission-table">
        <thead><tr><th scope="col">Employee</th><th scope="col">Email</th><th scope="col">Role</th><th scope="col">Manager(s)</th><th scope="col">Commission summary</th><th scope="col">Action</th></tr></thead>
        <tbody>${rows}</tbody></table></div>` : '<p role="status">No active employees match the filters.</p>'}
        <div class="employee-commission-pagination"><span role="status">Page ${data.page} of ${data.pages} · ${data.total} employees</span>
        <button class="button button-secondary" type="button" data-previous ${page <= 1 ? "disabled" : ""}>Previous</button>
        <button class="button button-secondary" type="button" data-next ${page >= data.pages ? "disabled" : ""}>Next</button></div>`;
      results.querySelector("[data-previous]")!.addEventListener("click", () => { page -= 1; void load(); });
      results.querySelector("[data-next]")!.addEventListener("click", () => { page += 1; void load(); });
      results.querySelectorAll<HTMLButtonElement>("[data-settings]").forEach(button => {
        button.addEventListener("click", () => openEmployeeCommission(button.dataset.settings!, load));
      });
    } catch (error) {
      if (request === revision) results.innerHTML = `<p class="notice warning" role="alert">${esc(message(error))}</p><button class="button button-secondary" type="button">Retry</button>`;
      if (request === revision) results.querySelector("button")?.addEventListener("click", () => void load());
    }
  }

  search.addEventListener("input", () => {
    ++revision;
    page = 1;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => void load(), 200);
  });
  role.addEventListener("change", () => { window.clearTimeout(timer); page = 1; void load(); });
  await load();
}

function openEmployeeCommission(employeeId: string, refreshDirectory: () => Promise<void>): void {
  const url = `${endpoint}/${encodeURIComponent(employeeId)}/settings`;
  const content = document.createElement("div");
  const tabBar = document.createElement("nav");
  tabBar.className = "employee-settings-tabs";
  tabBar.setAttribute("aria-label", "Commission recipient");
  content.innerHTML = skeleton(3);
  const dialog = openModal("Employee Incentive Settings", content, "wide");
  dialog.classList.add("employee-settings-modal");
  dialog.querySelector(".modal-head")!.after(tabBar);
  const footer = document.createElement("footer");
  footer.className = "employee-settings-footer";
  footer.innerHTML = `<span class="field-error" role="alert" data-save-error></span>
    <button type="button" class="button button-secondary" data-cancel>Cancel</button>
    <button type="submit" class="button button-primary" form="employee-incentive-form" data-save disabled>Save</button>`;
  dialog.append(footer);
  const save = footer.querySelector<HTMLButtonElement>("[data-save]")!;
  const error = footer.querySelector<HTMLElement>("[data-save-error]")!;
  footer.querySelector("[data-cancel]")!.addEventListener("click", () => dialog.close());

  let data: Settings;
  let slot: Slot = "creator";
  let request = 0;
  let busy = false;
  let changed = false;
  const drafts = new Map<string, Record<string, Draft>>();
  const draftKey = () => `${data.client_type}/${slot}`;

  async function load(client?: string): Promise<void> {
    const current = ++request;
    busy = true;
    save.disabled = true;
    error.textContent = "";
    content.setAttribute("aria-busy", "true");
    content.querySelector("form")?.setAttribute("inert", "");
    const settings = await api<Settings>(client ? `${url}?${new URLSearchParams({ client_type: client })}` : url);
    if (current === request && dialog.open) { data = settings; }
  }

  function showSettings(): void {
    busy = false;
    content.removeAttribute("aria-busy");
    if (!data || !dialog.open) return;
    const employee = data.employee;
    const position = data.slots[slot];
    const key = draftKey();
    const draft = drafts.get(key) || {};
    tabBar.innerHTML = (Object.keys(slots) as Slot[]).map(value =>
      `<button type="button" class="button ${value === slot ? "button-dark" : "button-secondary"}"
        aria-pressed="${value === slot}" data-slot="${value}">${slots[value]}</button>`).join("");
    tabBar.querySelectorAll<HTMLButtonElement>("[data-slot]").forEach(button => button.addEventListener("click", () => {
      if (busy || slot === button.dataset.slot) return;
      slot = button.dataset.slot as Slot;
      error.textContent = "";
      showSettings();
      tabBar.querySelector<HTMLButtonElement>(`[data-slot="${slot}"]`)?.focus();
    }));
    content.innerHTML = `<header class="employee-settings-identity"><h3>${esc(employee.name)}</h3>
      <p>${esc(employee.email || "\u2014")} &middot; ${esc(employee.designation || employee.role)}</p>
      <p><strong>Managers</strong> ${esc(managerNames(employee))}</p></header>
      <div class="employee-settings-segment">
        <label>Rates for Customer Segment<select name="client_type">${data.segments.map(segment =>
          `<option value="${esc(segment.id)}" ${segment.id === data.client_type ? "selected" : ""}>${esc(segment.label)}</option>`).join("")}</select></label>
        <p class="muted">Rates may differ depending on the customer segment. Select the segment to view or configure its rates.</p>
      </div>
      ${position.recipient ? `<form id="employee-incentive-form">
        <p class="employee-settings-recipient"><strong>Recipient</strong> ${esc(position.recipient.name)} &middot; ${esc(position.recipient.role)}</p>
        <p class="muted">A customer or product rule can change the rate on a specific Order Confirmation.</p>
        <div class="employee-settings-columns" aria-hidden="true"><strong>Category</strong><strong>Applied Rate</strong><strong>Individual Setting</strong><strong>Maximum Allowed</strong></div>
        ${position.categories.map(row => {
          const state = draft[row.id];
          const usesExistingIndividual = !row.has_setting && row.source.startsWith("PERSON_");
          const status = state?.status ?? (usesExistingIndividual ? "" : row.status);
          const rate = state?.rate ?? String(row.saved_rate ?? "");
          const category = categories[row.id] ?? row.id;
          const applied = row.effective_status === "DISABLED" ? "Disabled" : row.effective_rate === null ?
            (row.issue ? "Unavailable" : "Not configured") : `${row.effective_rate}%`;
          return `<div class="employee-settings-row" data-category="${esc(row.id)}">
            <strong>${esc(category)}</strong>
            <div><span class="employee-settings-mobile-label">Applied Rate</span><strong>${esc(applied)}</strong>
              <small class="muted">${esc(row.issue || sourceLabels[row.source] || "")}</small></div>
            <div class="employee-settings-individual"><span class="employee-settings-mobile-label">Individual Setting</span>
              <select data-setting="status" aria-label="${esc(category)} individual setting" ${position.editable ? "" : "disabled"}>
                ${usesExistingIndividual ? `<option value="" disabled ${status ? "" : "selected"}>Keep existing setting</option>` : ""}
                ${Object.entries(statuses).map(([value, label]) => `<option value="${value}" ${status === value ? "selected" : ""}>${label}</option>`).join("")}
              </select>
              <label class="employee-settings-percent" ${status === "ENABLED" ? "" : "hidden"}>
                <input data-setting="rate" aria-label="${esc(category)} custom percentage" type="number" min="0" max="${row.maximum ?? 100}" step="0.5"
                  value="${esc(rate)}" required ${status === "ENABLED" && position.editable ? "" : "disabled"}><span>%</span>
              </label>
            </div>
            <div><span class="employee-settings-mobile-label">Maximum Allowed</span>${row.maximum === null ? "No ceiling configured" : `${row.maximum}%`}</div>
          </div>`;
        }).join("")}
        <p class="muted">Inherit default uses the applicable default. Custom rate applies to this recipient and segment. Disabled suppresses the incentive.</p>
        ${position.editable ? "" : '<p class="muted">You have read-only access to these rates.</p>'}
      </form>` : `<p class="notice" role="status">${esc(position.issue || "Recipient unavailable")}</p>`}`;
    save.hidden = !position.editable;
    save.disabled = !position.editable || !Object.keys(draft).length;
    const segment = content.querySelector<HTMLSelectElement>('[name="client_type"]')!;
    segment.addEventListener("change", async () => {
      if (busy) return;
      segment.disabled = true;
      try { await load(segment.value); } catch (failure) { error.textContent = message(failure); }
      showSettings();
      content.querySelector<HTMLSelectElement>('[name="client_type"]')?.focus();
    });
    const form = content.querySelector("form");
    if (!form || !position.editable || !position.recipient) return;
    const recipientId = position.recipient.id;
    const client = data.client_type;
    const activeSlot = slot;
    form.addEventListener("input", event => {
      const input = event.target as HTMLElement;
      const row = input.closest<HTMLElement>("[data-category]");
      if (!row || busy) return;
      const category = position.categories.find(item => item.id === row.dataset.category)!;
      const status = row.querySelector<HTMLSelectElement>("[data-setting=status]")!.value as Status;
      const rate = row.querySelector<HTMLInputElement>("[data-setting=rate]")!;
      rate.disabled = status !== "ENABLED";
      rate.parentElement!.hidden = rate.disabled;
      const replacesExistingIndividual = !category.has_setting && category.source.startsWith("PERSON_");
      if (replacesExistingIndividual || status !== category.status || (status === "ENABLED" && rate.value !== String(category.saved_rate ?? ""))) {
        draft[category.id] = { status, rate: status === "ENABLED" ? rate.value : "" };
      } else {
        delete draft[category.id];
      }
      drafts.set(key, draft);
      save.disabled = !Object.keys(draft).length;
    });
    form.addEventListener("submit", async event => {
      event.preventDefault();
      if (busy || !Object.keys(draft).length) return;
      busy = true;
      save.disabled = true;
      segment.disabled = true;
      form.setAttribute("inert", "");
      error.textContent = "";
      try {
        await api(url, { ...jsonBody({ slot: activeSlot, recipient_id: recipientId, client_type: client, categories: draft }), method: "PUT" });
        drafts.delete(key);
        changed = true;
        await load(client);
        toast("Employee commission rates saved");
      } catch (failure) {
        error.textContent = message(failure);
      }
      showSettings();
    });
  }

  dialog.addEventListener("close", () => { ++request; if (changed) void refreshDirectory(); });
  void load().then(showSettings).catch(failure => {
    content.innerHTML = `<p class="notice warning" role="alert">${esc(message(failure))}</p>`;
  });
}
