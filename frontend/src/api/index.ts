import { api, apiEndpoint, jsonBody, patchBody } from "./client";
import type { AddressRecord, CartItem, CatalogOption, Category, Currency, Customer, DashboardData, PageResult, PriceHistoryEntry, PriceListDefinition, PricingResource, Product, Quotation, SessionPayload } from "../types/domain";
import type { CountryMeta } from "../config/customer-metadata";
import type { LoginLocationReport } from "../auth/login-location";

export const authApi = {
  me: () => api<SessionPayload>("/me"),
  bootstrapSession: () => api<SessionPayload>("/me", {}, { on401: "anonymous" }),
  deviceAccess: () => api<NonNullable<SessionPayload["device_access"]>>("/me/device-access"),
  login: (identifier: string, password: string, report: LoginLocationReport) => api<{ next_step: string; otp_required?: boolean; otp_email?: string; device_status?: string; application_access?: boolean }>("/auth/login", jsonBody({ identifier, password, ...report })),
  demo: (report: LoginLocationReport) => api<{ next_step: string }>("/auth/demo", jsonBody(report)),
  requestOtp: (email: string, purpose: "login" | "signup" | "reset" = "login") => api<{ next_step?: string } | null>("/auth/request-otp", jsonBody({ email, purpose })),
  verifyOtp: (email: string, code: string, purpose: "login" | "signup" | "reset" = "login", report?: LoginLocationReport) => api<{ next_step: string; device_status?: string; application_access?: boolean }>("/auth/verify-otp", jsonBody({ email, code, purpose, ...report })),
  signupStart: (value: { name: string; username: string; email: string; previous_pending_signup_id?: string }) => api<{ pending_signup_id: string; masked_email: string; otp_sent: boolean }>("/auth/signup/start", jsonBody(value)),
  signupVerifyEmail: (pending_signup_id: string, otp: string) => api<{ pending_signup_id: string; email_verified: boolean }>("/auth/signup/verify-email", jsonBody({ pending_signup_id, otp })),
  signupComplete: (value: { pending_signup_id: string; password: string; confirm_password: string } & LoginLocationReport) => api<{ next_step: string; selection_context?: string; authenticated: boolean; user_id: string }>("/auth/signup/complete", jsonBody(value)),
  register: (value: { name: string; phone: string; password: string }) => api<{ next_step: string }>("/auth/register", jsonBody(value)),
  resetPassword: (password: string) => api<null>("/auth/reset-password", jsonBody({ password })),
  changePassword: (current_password: string, new_password: string) => api<null>("/auth/change-password", jsonBody({ current_password, new_password })),
  logout: () => api<null>("/auth/logout", jsonBody({})),
};
export const profileApi = {
  update: (value: unknown) => api<SessionPayload["user"]>("/me", patchBody(value)),
  signature: () => api<{ configured: boolean; metadata: { filename: string; mime_type: string; size: number; width: number; height: number; updated_at?: string | null } | null; url?: string | null; workdrive_sync_status?: string }>("/profile/signature"),
  uploadSignature: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return api<{ configured: boolean; metadata: { filename: string; mime_type: string; size: number; width: number; height: number; updated_at?: string | null } | null; url?: string | null; workdrive_sync_status?: string }>("/profile/signature", { method: "POST", body });
  },
  removeSignature: () => api<{ configured: boolean; metadata: null; url?: string | null }>("/profile/signature", { method: "DELETE" }),
  photo: () => api<{ configured: boolean; metadata: { filename: string; mime_type: string; size: number; width: number; height: number; updated_at?: string | null } | null; url?: string | null; workdrive_sync_status?: string }>("/profile/photo"),
  uploadPhoto: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return api<{ configured: boolean; metadata: { filename: string; mime_type: string; size: number; width: number; height: number; updated_at?: string | null } | null; url?: string | null; workdrive_sync_status?: string }>("/profile/photo", { method: "POST", body });
  },
  removePhoto: () => api<{ configured: boolean; metadata: null; url?: string | null }>("/profile/photo", { method: "DELETE" }),
  requestEmailChange: (email: string) => api<{ pending_email: string; expires_at: string }>("/profile/email-change/request", jsonBody({ email })),
  resendEmailChange: () => api<{ pending_email: string; expires_at: string }>("/profile/email-change/resend", jsonBody({})),
  verifyEmailChange: (code: string) => api<SessionPayload["user"]>("/profile/email-change/verify", jsonBody({ code })),
  cancelEmailChange: () => api<SessionPayload["user"]>("/profile/email-change/cancel", jsonBody({})),
  notifications: () => api<{ items: Record<string, unknown>[]; unread: number; total: number }>("/notifications"),
  markNotificationRead: (id: string) => api<null>(`/notifications/${encodeURIComponent(id)}`, patchBody({ read: true })),
  deleteNotification: (id: string) => api<null>(`/notifications/${encodeURIComponent(id)}`, { method: "DELETE" }),
  deleteNotifications: () => api<{ removed: number }>("/notifications", { method: "DELETE" }),
};

export const catalogApi = {
  categories: () => api<Category[]>("/categories"),
  families: () => api<CatalogOption[]>("/catalog/families"),
  blanketCategories: () => api<CatalogOption[]>("/catalog/blankets/categories"),
  blanketBars: () => api<{ items: Array<{ _id: string; article_no?: string; name: string; sku?: string; material?: string; pricing?: { price?: number | null; unit?: string }; pricing_status?: string }>; total: number }>("/catalog/blankets/bars"),
  blanketProducts: (category = "") => api<{ items: Product[]; total: number }>(`/catalog/blankets/products${category ? `?category=${encodeURIComponent(category)}` : ""}`),
  blanketProduct: (id: string) => api<Product>(`/catalog/blankets/products/${encodeURIComponent(id)}`),
  products: (query = "") => api<PageResult<Product>>(`/products?limit=100&${query}`),
  product: (id: string) => api<Product>(`/products/${encodeURIComponent(id)}`),
  preview: (id: string, value: unknown) => api<{ line: import("../types/domain").PriceLine; rate: { base: string; provider: string; provider_source?: string; source?: string; fetched_at: string; expires_at?: string; stale: boolean; warning?: string } }>(`/products/${encodeURIComponent(id)}/price-preview`, jsonBody(value)),
  updatePricing: (id: string, value: unknown) => api<Product>(`/products/${encodeURIComponent(id)}/pricing`, patchBody(value)),
};

export const machineApi = {
  list: () => api<{ items: Array<{ _id: string; name: string; manufacturer?: string; machine_model?: string }>; total: number }>("/machines"),
  create: (manufacturer: string, machineModel: string) => api<{ _id: string; name: string; manufacturer: string; machine_model: string }>("/machines", jsonBody({ manufacturer, machine_model: machineModel })),
};

export const customerCompanyApi = {
  list: () => api<{ items: Customer[]; total: number }>("/customers?limit=500"),
  search: (term: string) => api<{ items: Customer[]; total: number }>(`/customers?search=${encodeURIComponent(term)}&limit=500`),
  select: (customerId: string, signal?: AbortSignal) => api<{ customer_id: string }>("/companies/select-customer", { ...jsonBody({ customer_id: customerId }), ...(signal ? { signal } : {}) }),
  clearSelection: (signal?: AbortSignal) => api<{ customer_id: null }>("/companies/clear-customer", { ...jsonBody({}), ...(signal ? { signal } : {}) }),
};
/** @deprecated compatibility alias for integrations that still import companyApi. */
export const companyApi = customerCompanyApi;

export const customerApi = {
  countries: () => api<{ countries: CountryMeta[]; total: number }>("/countries"),
  list: (customerId?: string, status?: string, clientType?: string) => api<PageResult<Customer>>(`/customers?${customerId ? `customer_id=${encodeURIComponent(customerId)}&` : ""}${status ? `status=${encodeURIComponent(status)}&` : ""}${clientType ? `account_type=${encodeURIComponent(clientType)}&` : ""}limit=100`),
  get: (id: string) => api<Customer & { related?: Record<string, unknown[]> }>(`/customers/${encodeURIComponent(id)}`),
  create: (value: unknown) => api<Customer>("/customers", jsonBody(value)),
  update: (id: string, value: unknown) => api<Customer>(`/customers/${encodeURIComponent(id)}`, patchBody(value)),
  remove: (id: string, reason: string, permanent = false) => api<null>(`/customers/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ reason, permanent }), headers: { "Content-Type": "application/json" } }),
  restore: (id: string) => api<Customer>(`/customers/${encodeURIComponent(id)}/restore`, jsonBody({})),
  shippingAddresses: (id: string) => api<{ items: AddressRecord[]; total: number }>(`/customers/${encodeURIComponent(id)}/shipping-addresses`),
  createShippingAddress: (id: string, value: unknown) => api<AddressRecord>(`/customers/${encodeURIComponent(id)}/shipping-addresses`, jsonBody(value)),
  updateShippingAddress: (id: string, addressId: string, value: unknown) => api<AddressRecord>(`/customers/${encodeURIComponent(id)}/shipping-addresses/${encodeURIComponent(addressId)}`, patchBody(value)),
  deactivateShippingAddress: (id: string, addressId: string) => api<null>(`/customers/${encodeURIComponent(id)}/shipping-addresses/${encodeURIComponent(addressId)}`, { method: "DELETE" }),
  updatePricing: (id: string, value: unknown) => api<Customer>(`/customers/${encodeURIComponent(id)}/pricing`, patchBody(value)),
  assets: (id: string) => api<{ items: Record<string, unknown>[]; total: number }>(`/customers/${encodeURIComponent(id)}/assets`),
  uploadAsset: (id: string, category: "logo" | "visiting_card" | "document", file: File, metadata: { cardholderName?: string } = {}) => { const body = new FormData(); body.append("category", category); body.append("file", file); if (metadata.cardholderName) body.append("cardholder_name", metadata.cardholderName); return api<Record<string, unknown>>(`/customers/${encodeURIComponent(id)}/assets`, { method: "POST", body }); },
  removeAsset: (id: string, assetId: string) => api<null>(`/customers/${encodeURIComponent(id)}/assets/${encodeURIComponent(assetId)}`, { method: "DELETE" }),
  assetUrl: (id: string, assetId: string) => apiEndpoint(`/customers/${encodeURIComponent(id)}/assets/${encodeURIComponent(assetId)}/file`),
};

export const priceListApi = {
  list: (query = "") => api<{ items: PriceListDefinition[]; total: number }>(`/price-lists${query ? `?${query}` : ""}`),
  update: (id: string, value: unknown) => api<PriceListDefinition>(`/price-lists/${encodeURIComponent(id)}`, patchBody(value)),
  documentUrl: (id: string, download = false) => apiEndpoint(`/price-lists/${encodeURIComponent(id)}/document${download ? "?download=1" : ""}`),
  send: (id: string, value: unknown) => api<{ sent: boolean; status?: string; diagnostic_id?: string; attachments?: string[]; cc?: string[]; bcc?: string[] }>(`/price-lists/${encodeURIComponent(id)}/send`, jsonBody(value)),
};

export const quotationApi = {
  list: (params: string | URLSearchParams = "") => {
    const query = typeof params === "string"
      ? (params.includes("=") || !params ? params : `customer_id=${encodeURIComponent(params)}`)
      : params.toString();
    return api<PageResult<Quotation>>(`/quotations${query ? `?${query}` : ""}`);
  },
  get: (id: string) => api<Quotation>(`/quotations/${encodeURIComponent(id)}`),
  update: (id: string, value: unknown) => api<Quotation>(`/quotations/${encodeURIComponent(id)}`, patchBody(value)),
  communications: (id: string) => api<{ items: Record<string, unknown>[]; total: number }>(`/quotations/${encodeURIComponent(id)}/communications`),
  create: (value: unknown) => api<Quotation>("/quotations", jsonBody(value)),
  preview: (value: unknown) => api<Quotation>("/quotations/preview", jsonBody(value)),
  send: (id: string, value: { to?: string; subject?: string; message?: string } = {}) => api<Quotation>(`/quotations/${encodeURIComponent(id)}/send`, jsonBody(value)),
  whatsapp: (id: string) => api<{ delivery: { status: string }; log_id: string }>(`/quotations/${encodeURIComponent(id)}/whatsapp`, jsonBody({})),
  convert: (id: string, idempotencyKey = crypto.randomUUID()) => api<unknown>(`/quotations/${encodeURIComponent(id)}/convert-to-order`, { ...jsonBody({}), headers: { "Idempotency-Key": idempotencyKey } }),
  remove: (id: string, reason: string, permanent = true) => api<null>(`/quotations/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ reason, permanent }), headers: { "Content-Type": "application/json" } }),
  restore: (id: string) => api<Quotation>(`/quotations/${encodeURIComponent(id)}/restore`, jsonBody({})),
  history: (id: string) => api<{ quotation_id: string; quotation_number?: string; current_version: number; items: Record<string, unknown>[] }>(`/quotations/${encodeURIComponent(id)}/history`),
  historyPdfUrl: (id: string, versionId: string) => apiEndpoint(`/quotations/${encodeURIComponent(id)}/history/${encodeURIComponent(versionId)}/pdf`),
};

export const cartApi = {
  get: (customerId: string, currency: Currency = "EUR", signal?: AbortSignal) => api<{ customer: { id: string; name: string }; customer_id: string; customer_name: string; customer_company_id?: string; customer_company_name?: string; company_id?: string; company_name?: string; item_count: number; items: CartItem[]; master_currency?: "EUR"; display_currency?: Currency; totals: Record<string, number>; master_totals?: Record<string, number>; billing_address?: AddressRecord; billing_address_record?: AddressRecord; shipping_addresses?: AddressRecord[]; default_shipping_address_id?: string | null }>(`/cart?customer_id=${encodeURIComponent(customerId)}&currency=${currency}`, signal ? { signal } : undefined),
  add: (value: unknown) => api<CartItem>("/cart/items", jsonBody(value)),
  update: (id: string, value: unknown) => api<CartItem>(`/cart/items/${encodeURIComponent(id)}`, patchBody(value)),
  remove: (id: string) => api<null>(`/cart/items/${encodeURIComponent(id)}`, { method: "DELETE" }),
  clear: (customerId: string) => api<{ removed: number }>(`/cart?customer_id=${encodeURIComponent(customerId)}`, { method: "DELETE" }),
};

export const dashboardApi = { get: (customerId?: string) => api<DashboardData>(`/dashboard${customerId ? `?customer_id=${encodeURIComponent(customerId)}` : ""}`) };
export const rateApi = { get: (refresh = false) => api<{ base: string; rates: Record<Currency, number>; provider: string; provider_source?: string; source?: string; status?: "latest" | "stored_fallback" | "unavailable" | "live" | "cached"; rate_date?: string | null; provider_dates?: Record<string, string | null>; provider_fetched_at?: string; last_successful_refresh_at?: string; fetched_at: string; expires_at?: string; stale: boolean; warning?: string }>(`/exchange-rates${refresh ? "?refresh=true" : ""}`) };
export const crmApi = {
  leads: (query = "") => api<{ items: Record<string, unknown>[]; total: number; pagination?: { page: number; limit: number; total: number } }>(`/leads${query ? `?${query}` : ""}`),
  createLead: (value: unknown) => api<Record<string, unknown>>("/leads", jsonBody(value)),
  reminders: (customerId?: string) => api<{ items: Record<string, unknown>[]; total: number }>(`/reminders${customerId ? `?customer_id=${encodeURIComponent(customerId)}` : ""}`),
  completeReminder: (id: string) => api<{ reminder: Record<string, unknown>; next_reminder?: Record<string, unknown> | null }>(`/reminders/${encodeURIComponent(id)}/complete`, jsonBody({})),
};
export const orderApi = {
  list: (customerId?: string, limit?: number) => api<{ items: Record<string, unknown>[]; total: number }>(`/orders?${customerId ? `customer_id=${encodeURIComponent(customerId)}&` : ""}${limit ? `limit=${encodeURIComponent(String(limit))}` : ""}`.replace(/\?$/, "")),
  listConfirmations: (customerId?: string, limit?: number) => api<{ items: Record<string, unknown>[]; total: number }>(`/order-confirmations?${customerId ? `customer_id=${encodeURIComponent(customerId)}&` : ""}${limit ? `limit=${encodeURIComponent(String(limit))}` : ""}`.replace(/\?$/, "")),
  get: (id: string) => api<Record<string, unknown>>(`/orders/${encodeURIComponent(id)}`),
  update: (id: string, value: unknown) => api<Record<string, unknown>>(`/orders/${encodeURIComponent(id)}`, patchBody(value)),
  addItem: (orderId: string, value: unknown) => api<{ item: Record<string, unknown>; order: Record<string, unknown> }>(`/orders/${encodeURIComponent(orderId)}/items`, jsonBody(value)),
  updateItem: (orderId: string, itemId: string, value: unknown) => api<{ item: Record<string, unknown>; order: Record<string, unknown> }>(`/orders/${encodeURIComponent(orderId)}/items/${encodeURIComponent(itemId)}`, patchBody(value)),
  removeItem: (orderId: string, itemId: string) => api<Record<string, unknown>>(`/orders/${encodeURIComponent(orderId)}/items/${encodeURIComponent(itemId)}`, { method: "DELETE" }),
  markMaterialsReady: (id: string) => api<Record<string, unknown>>(`/orders/${encodeURIComponent(id)}/materials-ready`, jsonBody({})),
  finalize: (id: string) => api<Record<string, unknown>>(`/orders/${encodeURIComponent(id)}/finalize`, jsonBody({})),
  configuration: (id: string) => api<{ quote: Quotation; defaults: Record<string, unknown> }>(`/quotations/${encodeURIComponent(id)}/order-configuration`),
  convert: (id: string, value: unknown = {}, idempotencyKey = crypto.randomUUID()) => api<Record<string, unknown>>(
    `/quotations/${encodeURIComponent(id)}/convert-to-order`,
    { ...jsonBody(value), headers: { "Idempotency-Key": idempotencyKey } },
  ),
  sendConfirmation: (id: string) => api<{ sent: boolean; diagnostic_id?: string }>(`/orders/${encodeURIComponent(id)}/send-confirmation`, jsonBody({})),
  resendConfirmation: (id: string) => api<{ sent: boolean; diagnostic_id?: string }>(`/orders/${encodeURIComponent(id)}/resend-confirmation`, jsonBody({})),
  remove: (id: string, reason = "Deleted from Order Confirmations") => api<null>(`/orders/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ reason }), headers: { "Content-Type": "application/json" } }),
  pdfUrl: (id: string, inline = false) => apiEndpoint(`/orders/${encodeURIComponent(id)}/pdf${inline ? "?preview=true" : ""}`),
  history: (id: string) => api<{ order_id: string; order_number?: string; current_version: number; items: Record<string, unknown>[] }>(`/orders/${encodeURIComponent(id)}/history`),
  historyPdfUrl: (id: string, versionId: string) => apiEndpoint(`/orders/${encodeURIComponent(id)}/history/${encodeURIComponent(versionId)}/pdf`),
  sendStatus: (id: string) => api<{ sent: boolean; diagnostic_id?: string }>(`/orders/${encodeURIComponent(id)}/send-status`, jsonBody({})),
};
export const financeApi = {
  payments: (query = "") => api<{ items: Record<string, unknown>[]; total: number; summary: { total_payments: number; confirmed_received: number; awaiting_confirmation: number; outstanding: number; customer_credit: number; invoice_count: number; currency: "EUR" } }>(`/payments${query ? `?${query}` : ""}`),
  bankDetails: () => api<{ items: Record<string, unknown>[]; total: number }>("/bank-details"),
  bankDetail: (userId: string) => api<Record<string, unknown>>(`/bank-details/${encodeURIComponent(userId)}`),
  updateBankDetails: (userId: string, value: unknown) => api<Record<string, unknown>>(`/bank-details/${encodeURIComponent(userId)}`, patchBody(value)),
  paymentProof: (id: string) => api<{ name: string; type: string; size: number; data: string }>(`/payments/${encodeURIComponent(id)}/proof`),
  createPayment: (value: unknown) => api<Record<string, unknown>>("/payments", jsonBody(value)),
  updatePayment: (id: string, value: unknown) => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}`, patchBody(value)),
  submitPayment: (id: string) => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/submit`, jsonBody({})),
  confirmPayment: (id: string) => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/confirm`, jsonBody({})),
  rejectPayment: (id: string, reason: string) => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/reject`, jsonBody({ reason })),
  voidPayment: (id: string, reason: string) => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/void`, jsonBody({ reason })),
  deletePayment: (id: string, reason = "Deleted after payment was voided") => api<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ reason }), headers: { "Content-Type": "application/json" } }),
  incentives: (query = "") => api<{ items: Record<string, unknown>[]; total: number }>(`/incentives${query ? `?${query}` : ""}`),
  customerIncentives: (query = "") => api<{ items: Record<string, unknown>[]; total: number }>(`/customer-incentives${query ? `?${query}` : ""}`),
  customerIncentiveVisibility: () => api<{ visible: boolean; can_manage: boolean }>("/customer-incentive-visibility"),
  customerIncentive: (id: string) => api<Record<string, unknown>>(`/customer-incentives/${encodeURIComponent(id)}`),
  incentive: (id: string, recipientUserId?: string, allocationType?: string) => {
    const params = new URLSearchParams();
    if (recipientUserId) params.set("recipient_user_id", recipientUserId);
    if (allocationType) params.set("allocation_type", allocationType);
    return api<Record<string, unknown>>(`/incentives/${encodeURIComponent(id)}${params.size ? `?${params}` : ""}`);
  },
  deleteIncentive: (id: string, reason: string) => api<Record<string, unknown>>(`/incentives/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ reason }), headers: { "Content-Type": "application/json" } }),
  payIncentive: (id: string, paidAmount?: number) => api<Record<string, unknown>>(`/incentives/${encodeURIComponent(id)}/pay`, jsonBody(paidAmount === undefined ? {} : { paid_amount: paidAmount })),
  confirmIncentivePayment: (id: string, reference?: string) => api<Record<string, unknown>>(`/incentives/${encodeURIComponent(id)}/confirm-payment`, jsonBody(reference ? { payment_reference: reference } : {})),
  creditNotes: () => api<{ items: Record<string, unknown>[]; total: number }>("/credit-notes"),
  createCreditNote: (value: unknown) => api<Record<string, unknown>>("/credit-notes", jsonBody(value)),
};
export const adminApi = {
  deleteUser: (id: string) => api(`/admin/users/${encodeURIComponent(id)}`, { method: "DELETE", body: JSON.stringify({ confirmation: "DELETE" }), headers: { "Content-Type": "application/json" } }),
  users: () => api<{ items: Record<string, unknown>[]; total: number; manager_options?: Record<string, unknown>[] }>("/admin/users"),
  relationships: (id: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(id)}/relationships`),
  createUser: (value: unknown) => api<{ user: Record<string, unknown>; invitation: { email_sent: boolean; status: "sent" | "failed"; diagnostic_id: string; error_code?: string } }>("/admin/users", jsonBody(value)),
  userDevices: (userId: string) => api<{ items: Record<string, unknown>[]; total: number }>(`/admin/users/${encodeURIComponent(userId)}/devices`),
  approveDevice: (userId: string, deviceId: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/devices/${encodeURIComponent(deviceId)}/approve`, jsonBody({})),
  rejectDevice: (userId: string, deviceId: string, reason: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/devices/${encodeURIComponent(deviceId)}/reject`, jsonBody({ reason })),
  reinstateDevice: (userId: string, deviceId: string, reason: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/devices/${encodeURIComponent(deviceId)}/reinstate`, jsonBody({ reason })),
  revokeDevice: (userId: string, deviceId: string, reason: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/devices/${encodeURIComponent(deviceId)}/revoke`, jsonBody({ reason })),
  deleteDevice: (userId: string, deviceId: string, reason: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/devices/${encodeURIComponent(deviceId)}`, { method: "DELETE", body: JSON.stringify({ reason }), headers: { "Content-Type": "application/json" } }),
  updateUser: (id: string, value: unknown) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(id)}`, patchBody(value)),
  setUserPassword: (id: string, password: string, confirm_password: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(id)}/password`, jsonBody({ password, confirm_password })),
  roles: () => api<{ items: Record<string, unknown>[]; total: number }>("/admin/roles"),
  createRole: (value: unknown) => api<Record<string, unknown>>("/admin/roles", jsonBody(value)),
  deleteRole: (id: string) => api<Record<string, unknown>>(`/admin/roles/${encodeURIComponent(id)}`, { method: "DELETE" }),
  userRoleOptions: () => api<{ items: Record<string, unknown>[]; total: number }>("/admin/user-role-options"),
  updateRole: (id: string, value: unknown) => api<Record<string, unknown>>(`/admin/roles/${encodeURIComponent(id)}`, patchBody(value)),
  incentiveRules: () => api<{ items: Record<string, unknown>[]; total: number }>("/admin/incentive-rules"),
  incentiveConfigurator: () => api<{
    customer_types: string[];
    product_types: Array<{ id: string; name: string }>;
    users: Record<string, unknown>[];
    managers: Record<string, unknown>[];
    customers: Record<string, unknown>[];
    rules: Record<string, unknown>[];
    rules_total: number;
    maximum_rules?: Record<string, unknown>[];
    individual_configurations?: Record<string, unknown>[];
    resolution: Record<string, unknown>;
  }>("/admin/incentive-configurator"),
  userIncentiveConfiguration: (userId: string) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/incentive-configuration`),
  updateUserIncentiveConfiguration: (userId: string, value: unknown) => api<Record<string, unknown>>(`/admin/users/${encodeURIComponent(userId)}/incentive-configuration`, { method: "PUT", body: JSON.stringify(value), headers: { "Content-Type": "application/json" } }),
  createIncentiveRule: (value: unknown) => api<Record<string, unknown>>("/admin/incentive-rules", jsonBody(value)),
  configureProductIncentiveRules: (value: unknown) => api<{ items: Record<string, unknown>[]; rates: Record<string, number> }>("/admin/incentive-rules/configure-products", jsonBody(value)),
  updateIncentiveRule: (id: string, value: number | { rate?: number; active?: boolean }) => api<Record<string, unknown>>(`/admin/incentive-rules/${encodeURIComponent(id)}`, patchBody(typeof value === "number" ? { rate: value } : value)),
  clientPricing: () => api<Record<string, unknown>>("/admin/pricing/client-types"),
  settings: () => api<Record<string, unknown>>("/settings"),
  customerIncentiveVisibility: () => api<{ show_customer_incentives_to_manager: boolean; show_customer_incentives_to_salesperson: boolean; can_manage: boolean }>("/admin/customer-incentive-visibility"),
  updateCustomerIncentiveVisibility: (value: unknown) => api<Record<string, unknown>>("/admin/customer-incentive-visibility", patchBody(value)),
  auditLogs: (filters: Record<string, string> = {}) => {
    const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
    return api<{ items: Record<string, unknown>[]; total: number; page: number; page_size: number; pages: number; has_next: boolean }>(`/admin/audit-logs${params.size ? `?${params}` : ""}`);
  },
  updateSettings: (value: unknown) => api<Record<string, unknown>>("/settings", patchBody(value)),
  routing: () => api<{ cc: Array<Record<string, unknown>>; bcc: Array<Record<string, unknown>> }>("/integrations/zoho/routing"),
  addRouting: (value: unknown) => api<Record<string, unknown>>("/integrations/zoho/routing", jsonBody(value)),
  updateRouting: (value: unknown) => api<Record<string, unknown>>("/integrations/zoho/routing", patchBody(value)),
  removeRouting: (value: unknown) => api<Record<string, unknown>>("/integrations/zoho/routing", { method: "DELETE", body: JSON.stringify(value), headers: { "Content-Type": "application/json" } }),
  zohoStatus: () => api<{
    provider: string; status: "connected" | "not_connected" | "error"; configured: boolean;
    connected: boolean; oauth: "connected" | "not_connected"; account_email: string;
    account_id?: string | null; account_id_configured: boolean; account_id_status: "configured" | "missing";
    api_domain: string; api_domain_status: "configured" | "derived" | "missing";
    scopes: string[]; connected_at?: string; updated_at?: string;
    email_senders: Array<{ purpose: "otp" | "quotation" | "order" | "general"; from_name: string; address: string; available: boolean | null }>;
    customer_recipient_policy: { cc: Array<{ address: string; enabled: boolean }>; bcc: Array<{ address: string; enabled: boolean }> };
    sender_validation_error?: { code: string; stage: string; diagnostic_id: string; http_status?: number | null; zoho_error_code?: string | null } | null;
    last_error?: { code: string; stage: string; diagnostic_id: string; http_status?: number | null; zoho_error_code?: string | null } | null;
  }>("/integrations/zoho/status"),
  zohoTest: (to: string) => api<{ sent: boolean; diagnostic_id?: string; stage?: string; checks: Array<{ stage: string; result: string; source?: string }> }>("/integrations/zoho/test", jsonBody({ to })),
  zohoDisconnect: () => api<{ connected: boolean; revoked: boolean; diagnostic_id: string }>("/integrations/zoho/disconnect", jsonBody({})),
  workdriveStatus: () => api<{
    status: "connected" | "not_connected"; connected: boolean; enabled: boolean; configured: boolean;
    configuration_error?: string | null;
    account_email?: string | null; connected_at?: string | null; last_tested_at?: string | null;
    last_test_status?: string | null; last_test_error_code?: string | null; last_test_diagnostic_id?: string | null;
    root_folder_name?: string | null; root_folder_configured: boolean;
    sync: { photos: string; signatures: string; status: "synced" | "pending" | "failed"; last_successful_at?: string | null; pending: number; failed: number; missing_local: number; no_local_asset: number; by_asset?: Record<"photo" | "signature", Record<string, number>> };
  }>("/admin/workdrive/status"),
  workdriveTest: () => api<{ healthy: boolean; connected: boolean; root_folder?: { id: string; accessible: boolean }; root_folder_name?: string | null }>("/admin/workdrive/test", jsonBody({})),
  workdriveResyncFailed: () => api<{ assets: number; synced: number; failed: number; skipped: number }>("/admin/workdrive/resync-failed", jsonBody({})),
  workdriveResyncAll: () => api<{ users: number; assets: number; synced: number; failed: number; skipped: number; skipped_no_local_asset: number; stale_missing_local: number }>("/admin/workdrive/resync-all", jsonBody({})),
  pricingProducts: (query = "") => api<{ items: PricingResource[]; total: number }>(`/admin/pricing/products${query ? `?${query}` : ""}`),
  priceLists: (accountType = "", category = "", machine = "", manufacturer = "") => {
    const query = new URLSearchParams();
    if (accountType) query.set("account_type", accountType);
    if (category) query.set("category", category);
    if (manufacturer) query.set("manufacturer", manufacturer);
    if (machine) query.set("machine", machine);
    return api<{
    account_types?: Array<{ code: "DISTRIBUTOR" | "DEALER"; label: string; description: string }>;
    categories?: Array<{ id: string; name: string; description: string }>;
    account_type?: "DISTRIBUTOR" | "DEALER";
    category?: string;
    items: PricingResource[];
    total?: number;
    currency: "EUR";
    valid_from?: string;
    valid_until?: string;
    machines?: Array<{ id: string; manufacturer: string; machine_model: string; label: string; sizes: number }>;
    manufacturers?: Array<{ id: string; name: string; size_rows: number }>;
    manufacturer?: string | null;
    product?: string;
    machine?: { manufacturer: string; machine_model: string };
    thicknesses?: number[];
    source?: { source?: string; source_document?: string; version?: string; valid_from?: string; valid_until?: string };
    matrix?: Array<{ size: string; width_mm: number; length_mm: number; sheets_per_box: Record<string, number | null>; prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>>; box_prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>>; source_prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>>; source_box_prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>> }>;
    models?: Array<{ model: string; machine_model: string; rows: Array<{ size: string; width_mm: number; length_mm: number; sheets_per_box: Record<string, number | null>; prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>>; source_prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>> }>; matrix?: Array<{ size: string; width_mm: number; length_mm: number; sheets_per_box: Record<string, number | null>; prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>>; source_prices_eur: Record<"DISTRIBUTOR" | "DEALER", Record<string, number | null>> }>; thicknesses: number[]; source?: { source?: string; source_document?: string; version?: string; valid_from?: string; valid_until?: string } }>;
  }>(`/admin/price-lists${query.size ? `?${query.toString()}` : ""}`);
  },
  updateMpackPrice: (value: unknown) => api<unknown>("/admin/price-lists/mpack", patchBody(value)),
  pricingProduct: (id: string) => api<PricingResource & { history: PriceHistoryEntry[]; history_total: number }>(`/admin/pricing/products/${encodeURIComponent(id)}`),
  updatePrice: (id: string, value: unknown) => api<PricingResource>(`/admin/pricing/products/${encodeURIComponent(id)}`, patchBody(value)),
  priceHistory: (id: string) => api<{ items: PriceHistoryEntry[]; total: number }>(`/admin/pricing/history/${encodeURIComponent(id)}`),
  validateImport: (file: File) => { const body = new FormData(); body.append("file", file); return api<{ valid_rows: unknown[]; invalid_rows: unknown[]; warnings: unknown[]; summary: Record<string, number> }>("/admin/import/products/validate", { method: "POST", body }); },
  commitImport: (file: File) => { const body = new FormData(); body.append("file", file); body.append("confirm", "true"); return api<unknown>("/admin/import/products", { method: "POST", body }); },
};
