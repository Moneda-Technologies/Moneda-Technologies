import { api, jsonBody } from "./client";

export type FinancialRow = Record<string, unknown> & {
  accrual_entry_id: string; recipient_id: string; recipient_category: string; currency: string;
  state: string; reasons: string[]; available_decimal: string; accrued_decimal: string;
  recipient_name: string; order_id: string; order_number: string; customer_name: string;
  product_name: string; can_approve: boolean; can_reverse: boolean;
};
export type SettlementRow = Record<string, unknown> & { _id: string; recipient_name: string; currency: string; amount_decimal: string; status: string; can_record: boolean; can_cancel?: boolean };
export interface CommissionReport {
  entries: FinancialRow[]; total: number; page: number; limit: number; totals: Record<string, unknown>[];
  accounts: Record<string, unknown>[]; settlements: SettlementRow[]; settlement_total: number; historical_records: Record<string, unknown>[]; historical_total: number;
  movements: Record<string, unknown>[]; reversals: Record<string, unknown>[];
  balance_token: string | null; review_required: boolean; generated_at: string;
  can_manage_rules: boolean; can_settle: boolean;
}
export const commissionApi = {
  report: (query = "") => api<CommissionReport>(`/commission-settlements/balances?view=workspace&${query}`),
  settlement: (id: string) => api<SettlementRow & { state_token: string }>(`/commission-settlements/${encodeURIComponent(id)}`),
  authorize: (action: string, request: unknown, settlement_id?: string) => api<{ authorization_token: string; facts: Record<string, unknown> }>("/commission-settlements/authorize-action", jsonBody({ action, request, settlement_id })),
  approve: (body: unknown) => api<SettlementRow>("/commission-settlements/approve", jsonBody(body)),
  finish: (id: string, body: unknown, cancel = false) => api<SettlementRow>(`/commission-settlements/${encodeURIComponent(id)}/${cancel ? "cancel" : "record-payment"}`, jsonBody(body)),
  reverse: (body: unknown) => api<Record<string, unknown>>("/commission-reversals", jsonBody(body)),
};
