import { openCustomerEditor } from "../src/pages/customers";
import { orderDetailPage } from "../src/pages/orders";
import "../src/styles/main.css";
import { quotationDetailPage } from "../src/pages/quotations";
import { appStore } from "../src/state/store";
import type { AllocationRecipient, AllocationRevision } from "../src/api/quote-allocation";

const w = window as any;
const created_at = "2026-12-12T09:00:00Z";
const quote = { _id: "q1", quotation_number: "MT-FIXTURE", status: "Sent", currency: "EUR", created_at,
  created_by_user_id: "employee", creator_snapshot: { name: "Demo Employee" }, customer_snapshot: { name: "Test Client" },
  totals: { grand_total: 100 }, lines: [{ category_id: "blankets", product_name: "Synthetic Blanket", quantity: 1, unit_price: 80, line_total: 80,
    description: "Commercial sheet-fed blanket for conventional inks and high-speed production presses.",
    configuration: { machine: "Heidelberg Speedmaster XL long configuration for commercial sheet-fed production", length: 1054, width: 860, thickness_mm: 1.96, format_type: "bar_format" } },
    { category_id: "mpacks", product_name: "Synthetic Mpack", quantity: 2, unit_price: 10, line_total: 20 }] };
const initial = [{ user_id: "employee", rates: { blankets: "2" } }];
const defaults = [{ user_id: "employee", rates: {} }];
const employees = [
  { _id: "employee", name: "Demo Employee", role_id: "user", eligible: true, configured_rates: { blankets: "2", mpacks: "2", chemicals: "0" } },
  { _id: "manager", name: "Demo Manager", role_id: "manager_sales_admin", eligible: true, configured_rates: { blankets: "1", mpacks: "1.5", chemicals: "0" } },
  ...Array.from({ length: 105 }, (_, index) => ({
    _id: `person-${index}`, name: `Employee ${index}`, role_id: "user", eligible: true,
    configured_rates: { blankets: String(index % 5), mpacks: "2", chemicals: "0" },
  })),
].map((employee) => ({ ...employee, projection: {
  user_id: employee._id,
  total: (Number(employee.configured_rates.blankets) || 0).toFixed(2),
  categories: Object.fromEntries(["blankets", "mpacks", "chemicals"].map((category) => [category, {
    eligible_value: category === "blankets" ? "100.00" : "0.00",
    rate: employee.configured_rates[category as keyof typeof employee.configured_rates],
    amount: category === "blankets" ? (Number(employee.configured_rates.blankets) || 0).toFixed(2) : "0.00",
    status: category === "blankets" ? "ESTIMATED" : "NO_QUOTATION_VALUE",
  }])),
}}));
function preview(selection: AllocationRecipient[]) {
  const recipients = selection.filter(({ user_id }) => user_id !== "former-no-lines").map(({ user_id, rates }) => {
    const rate = rates.blankets ?? (user_id === "employee" ? "2" : "1");
    return { user_id, amount: Number(rate).toFixed(2), lines: [{ category: "blankets", product: "Synthetic Blanket", rate, amount: Number(rate).toFixed(2) }] };
  });
  return { currency: "EUR", quote_value: "100.00", total: recipients.reduce((total, r) => total + Number(r.amount), 0).toFixed(2), recipients };
}

let revisions: AllocationRevision[];
let confirmed: number | undefined;
let mode = "EDITABLE";
let orderRateRevision = 0;
let orderRateOverrides: Record<string, Record<string, string>> = {};
const orderRatesByQuote = new Map<string, { revision: number; overrides: Record<string, Record<string, string>> }>();
let requests: Array<{ path: string; method: string; data: any }>;
function makeRevision(revision: number, recipients: AllocationRecipient[]): AllocationRevision {
  return { _id: `q1:${revision}`, revision, created_at, actor_id: "super", recipients,
    preview: preview(recipients), lines: recipients.filter((r) => r.user_id !== "former-no-lines").map((r) => ({
      recipient_user_id: r.user_id, recipient_role: "user",
      recipient_snapshot: { name: employees.find((employee) => employee._id === r.user_id)?.name ?? "Former Employee" },
    })) };
}
function state() {
  return { revision: revisions[0]?.revision ?? 0, status: mode, confirmed_revision: confirmed,
    ...(mode === "LOCKED" ? { locked_at: created_at, lock_receipt_id: "receipt", first_send_id: "send", first_sent_at: created_at } : {}),
    ...(mode === "VOIDED" ? { void_reason: "Order Cancelled", voided_at: created_at, voided_by: "super" } : {}) };
}
function reply(data: unknown, status = 200) {
  return new Response(JSON.stringify(status < 400 ? { success: true, data } : { success: false, message: data }), { status, headers: { "Content-Type": "application/json" } });
}
window.fetch = async (input, init) => {
  const url = new URL(String(input), location.origin);
  const method = init?.method ?? "GET";
  const data = init?.body ? JSON.parse(String(init.body)) : undefined;
  requests.push({ path: url.pathname, method, data });
  const path = url.pathname.replace("/api/v1", "");
  if (path === `/quotations/${quote._id}`) return reply(quote);
  if (path === `/quotations/${quote._id}/communications`) return reply({ items: [{ status: "sent", created_at }] });
  if (path === `/quotations/${quote._id}/history`) return reply({ current_version: 1, items: [{ _id: "ver1", version: 1, created_at, reason: "Fixture" }] });
  if (path === "/orders/fixture-working") return reply({ _id: "fixture-working", status: "Working",
    order_number: "MT-ORD-FIXTURE", quotation_id: quote._id, currency: "EUR", totals: quote.totals, lines: quote.lines });
  if (path === "/orders/fixture-working/history") return reply({ items: [] });
  if (path === "/countries") return reply({ countries: [{ code: "IN", name: "India", region: "Asia" }], total: 1 });
  const end = path.split("/incentive-allocation")[1];
  if (end === "/customer-commission") return reply({
    state: "projected", basis: quote._id === "q-order" ? "order" : "quotation", customer_id: "company-demo",
    recipient: { customer_id: "company-demo", company: "Synthetic Press Company", bearer: "Synthetic Named Bearer",
      designation: "Procurement", base: "100.00", amount: "2.00", categories: [
        {category_id: "blankets", category: "Blanket", base: "60.00", rate: "1", amount: "0.60"},
        {category_id: "mpacks", category: "Underpacking", base: "40.00", rate: "3.5", amount: "1.40"},
        {category_id: "chemicals", category: "Chemical", base: "0.00", rate: "0", amount: "0.00"},
      ] },
  });
  if (end === "/employees") {
    const search = (url.searchParams.get("q") ?? "").toLowerCase();
    const page = Number(url.searchParams.get("page"));
    const page_size = 25;
    const matches = employees.filter((employee) => employee.name.toLowerCase().includes(search));
    const items = matches.slice((page - 1) * page_size, page * page_size).map((employee) => {
      const order_rates = { ...employee.configured_rates, ...(orderRateOverrides[employee._id] ?? {}) };
      const blanket = Number(order_rates.blankets ?? 0).toFixed(2);
      return { ...employee, order_rates, overridden: employee._id in orderRateOverrides,
        projection: { ...employee.projection, total: blanket, categories: {
          ...employee.projection.categories, blankets: { ...employee.projection.categories.blankets,
            rate: order_rates.blankets, amount: blanket },
        } } };
    });
    return reply({ items, total: matches.length, page, page_size, quote_value_eur: "100.00",
      combined_hypothetical_total: items.reduce((sum, employee) => sum + Number(employee.projection.total), 0).toFixed(2) });
  }
  if (end === "/order-rates") {
    if (method === "GET") return reply({ revision: orderRateRevision, overrides: orderRateOverrides });
    if (data.revision !== orderRateRevision) return reply("Quotation rates changed", 409);
    const changes = data.changes ?? Object.keys(orderRateOverrides).map((user_id) => ({ user_id, rates: null }));
    for (const change of changes) {
      if (change.rates === null) delete orderRateOverrides[change.user_id];
      else orderRateOverrides[change.user_id] = change.rates;
    }
    if (revisions.length) {
      const selected = structuredClone(revisions[0].recipients);
      let changed = false;
      for (const recipient of selected) {
        const change = changes.find((row: { user_id: string }) => row.user_id === recipient.user_id);
        if (change) { recipient.rates = change.rates ?? {}; changed = true; }
      }
      if (changed) revisions.unshift(makeRevision(revisions.length + 1, selected));
    }
    orderRateRevision += 1;
    return reply({ revision: orderRateRevision, overrides: orderRateOverrides });
  }
  if (end === "/order-rates/preview") {
    const items = data.changes.map(({ user_id, rates }) => {
      const employee = employees.find((row) => row._id === user_id)!;
      const blanket = Number(rates.blankets ?? 0).toFixed(2);
      return { ...employee.projection, total: blanket, categories: {
        ...employee.projection.categories, blankets: { ...employee.projection.categories.blankets,
          rate: rates.blankets ?? null, amount: blanket },
      } };
    });
    return reply({ items, combined_hypothetical_total: items.reduce((sum, item) => sum + Number(item.total), 0).toFixed(2) });
  }
  if (end === "/status") return w.failLoad ? reply("Allocation service unavailable", 503) : reply({ ...state(), ledger: null });
  if (end === "/history") return reply({ items: revisions, total: revisions.length, page: 1, status: mode,
    confirmations: confirmed ? [{ revision: confirmed, actor_id: "super", at: created_at }] : [] });
  if (end === "/preview") {
    if (method === "GET") return reply(preview(defaults));
    if (w.failPreview) return reply("Preview unavailable", 503);
    if (w.slowPreview && data.recipients[0]?.rates.blankets === "3") await new Promise((resolve) => setTimeout(resolve, 800));
    return reply(preview(data.recipients));
  }
  if (end === "/confirm") { confirmed = data.revision; return reply(state()); }
  if (end === "" && method === "GET") return reply({ ...state(), current: revisions[0] ?? null });
  if (end === "") {
    if (w.failSave) return reply("Allocation changed", 409);
    await new Promise((resolve) => setTimeout(resolve, 150));
    const revision = makeRevision(revisions.length + 1, data.recipients);
    revisions.unshift(revision); confirmed = undefined;
    return reply(revision, 201);
  }
  return reply(`Fixture does not support ${path}`, 404);
};

w.showQuote = async (role = "superadmin", nextMode = "EDITABLE", failLoad = false, empty = false, quoteId = "q1", onOrder = false) => {
  orderRatesByQuote.set(quote._id, { revision: orderRateRevision, overrides: structuredClone(orderRateOverrides) });
  quote._id = quoteId;
  const recipients = nextMode === "EDITABLE" ? initial : [
    ...initial, { user_id: "former", rates: { blankets: "1" } }, { user_id: "former-no-lines", rates: {} },
  ];
  revisions = empty ? [] : [makeRevision(1, recipients)];
  const stored = orderRatesByQuote.get(quoteId);
  orderRateRevision = stored?.revision ?? 0; orderRateOverrides = structuredClone(stored?.overrides ?? {});
  confirmed = undefined; mode = nextMode; requests = []; w.requests = requests;
  w.failLoad = failLoad; w.failPreview = false; w.failSave = false; w.slowPreview = false;
  appStore.set({ user: { _id: role === "user" ? "employee" : "super", name: "Demo Admin", role_id: role,
    permissions: ["quotations.view", "incentives.manage"] } as any });
  document.querySelector("#fixture")!.replaceChildren(await (onOrder
    ? orderDetailPage("fixture-working") : quotationDetailPage(quote._id)));
};
w.showCustomerEditor = () => openCustomerEditor({
  _id: "company-demo", company_name: "Synthetic Press Company", have_to_give_incentive: true,
  incentive_bearer_name: "Synthetic Named Bearer", incentive_designation: "Procurement",
  customer_incentive_rates: { blankets: 1, mpacks: 3.5, chemicals: 0 },
} as Parameters<typeof openCustomerEditor>[0], () => {});
w.fixtureReady = true;
