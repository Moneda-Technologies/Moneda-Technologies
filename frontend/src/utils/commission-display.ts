/** Format exact decimal strings without binary float conversion or arithmetic. */
export function exactMoney(value: unknown, currency: unknown = "EUR"): string {
  if (typeof value !== "string" || !/^-?\d+(?:\.\d+)?$/.test(value)) return "Unverified precision";
  const [whole, fraction = ""] = value.split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${String(currency)} ${grouped}.${fraction.padEnd(2, "0")}`;
}
export const financialLabel = (value: unknown): string => String(value ?? "Unknown").toLowerCase().replaceAll("_", " ").replace(/^\w/, s => s.toUpperCase());
export function reasonLabel(reason: string): string {
  const labels: Record<string, string> = {
    CUSTOMER_BENEFICIARY_UNVERIFIED: "Customer payout is blocked until the beneficiary mapping is verified.",
    CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED: "Customer settlement eligibility still requires approval.",
    NOT_DUE: "The existing 30-day due date has not been reached.",
    VERIFIED_RECEIPT_EVIDENCE_MISSING: "A matching positive confirmed receipt and activation evidence are required.",
    FINANCIAL_RECONCILIATION_REQUIRED: "Financial records require reconciliation before settlement.",
    UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY: "Historical payments or adjustments require explicit review.",
  };
  return labels[reason] ?? financialLabel(reason);
}

/** Unknown evidence must never be formatted as a zero or fallback invoice. */
export function reviewMoney(value: unknown, currency: unknown = "EUR", requiresReview = false): string {
  if (requiresReview || value === null || value === undefined || typeof value === "boolean") return "Review required";
  const exact = exactMoney(typeof value === "number" ? String(value) : value, currency);
  return exact === "Unverified precision" ? "Review required" : exact;
}
