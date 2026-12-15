export interface CustomerCommission {
  state: "projected" | "recorded" | "unconfigured" | "not_recorded" | "unavailable" | "closed";
  customer_id?: string;
  basis?: "quotation" | "order";
  recipient: {
    customer_id?: string;
    company?: string;
    bearer?: string;
    designation?: string;
    base?: string | number;
    rate?: string | number;
    amount?: string | number;
    status?: string;
    categories?: { category_id: string; category: string; base: string; rate: string | null; amount: string | null }[];
  } | null;
}

import { api, jsonBody } from "./client";

export interface AllocationRecipient { user_id: string; rates: Record<string, string> }
export interface EmployeeProjectionCategory { eligible_value: string; rate: string | null; amount: string | null; status: string; reason?: string }
export interface AllocationEmployee { _id: string; name: string; role_id: string; eligible: boolean; configured_rates: Record<string, string | null>; order_rates: Record<string, string | null>; overridden: boolean; projection: { user_id: string; total: string | null; categories: Record<string, EmployeeProjectionCategory> } }
export interface AllocationEmployees { items: AllocationEmployee[]; page: number; page_size: number; total: number; quote_value_eur: string | null; combined_hypothetical_total: string | null }
export interface OrderRateState { revision: number; overrides: Record<string, Record<string, string>> }
export interface OrderRateChange { user_id: string; rates: Record<string, string> | null }
export interface AllocationLine { category: string; product: string; rate: string; amount: string }
export interface AllocationPreview {
  currency: string;
  quote_value: string;
  total: string;
  recipients: Array<{ user_id: string; amount: string; lines: AllocationLine[] }>;
}
export interface AllocationRevision {
  _id: string;
  revision: number;
  actor_id: string;
  created_at: string;
  recipients: AllocationRecipient[];
  preview: AllocationPreview;
  lines?: Array<{ recipient_user_id: string; recipient_role: string; recipient_snapshot?: { name?: string; role_id?: string } }>;
}
export interface AllocationState {
  revision: number;
  status: "EDITABLE" | "LOCKED" | "VOIDED" | "HISTORICAL";
  confirmed_revision?: number | null;
  confirmed_at?: string | null;
  confirmed_by?: string | null;
  locked_revision?: number;
  locked_at?: string;
  lock_receipt_id?: string;
  first_send_id?: string;
  first_sent_at?: string;
  voided_at?: string;
  voided_by?: string;
  void_reason?: string;
  source_order_id?: string | null;
  final_oc_id?: string | null;
}
export interface AllocationStatus extends AllocationState {
  ledger: { reconciled: boolean; entries: Array<{ evidence?: { payment_id?: string; confirmed_at?: string } }> } | null;
}
export interface AllocationHistory {
  items: AllocationRevision[];
  confirmations: Array<{ revision: number; actor_id: string; at: string }>;
  page: number;
  total: number;
  status: AllocationState["status"];
}

export function quoteAllocationApi(id: string) {
  const path = `/quotations/${encodeURIComponent(id)}/incentive-allocation`;
  return {
    customerCommission: () => api<CustomerCommission>(`${path}/customer-commission`),
    current: () => api<AllocationState & { current: AllocationRevision | null }>(path),
    status: () => api<AllocationStatus>(`${path}/status`),
    history: (page = 1) => api<AllocationHistory>(`${path}/history?page=${page}`),
    employees: (search: string, page: number, signal: AbortSignal) =>
      api<AllocationEmployees>(`${path}/employees?${new URLSearchParams({ q: search, page: String(page) })}`, { signal }),
    orderRates: () => api<OrderRateState>(`${path}/order-rates`),
    saveOrderRates: (revision: number, request_id: string, changes: OrderRateChange[] | null) =>
      api<OrderRateState>(`${path}/order-rates`, jsonBody({ revision, request_id, changes })),
    previewOrderRates: (changes: OrderRateChange[], signal: AbortSignal) =>
      api<{ items: AllocationEmployee["projection"][]; combined_hypothetical_total: string | null }>(
        `${path}/order-rates/preview`, { ...jsonBody({ changes }), signal }),
    defaults: () => api<AllocationPreview>(`${path}/preview`),
    preview: (recipients: AllocationRecipient[], signal: AbortSignal) =>
      api<AllocationPreview>(`${path}/preview`, { ...jsonBody({ recipients }), signal }),
    save: (revision: number, request_id: string, recipients: AllocationRecipient[]) =>
      api<AllocationRevision>(path, jsonBody({ revision, request_id, recipients })),
    confirm: (revision: number) => api<AllocationState>(`${path}/confirm`, jsonBody({ revision })),
  };
}
