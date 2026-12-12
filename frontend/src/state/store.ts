import { catalogPage } from "../pages/catalog";
import { companySelectionPage } from "../pages/company-selection";
import { crmPage, remindersWorkspacePage } from "../pages/crm";
import { customersPage } from "../pages/customers";
import { dashboardPage } from "../pages/dashboard";
import { bankingPage, paymentsPage, creditNotesPage, customerCreditsPage } from "../pages/finance";
import { companiesPage, usersPage, adminPage, settingsPage, profilePage, myBankDetailsPage } from "../pages/management";
import { ordersPage } from "../pages/orders";
import { cartPage, quotationPreparationPage, quotationPreviewPage, quotationsPage } from "../pages/quotations";
import { reportsPage, reportDetailPage } from "../pages/reports";
import { accountPriceListsPage } from "../pages/account-price-lists";
import { activityPage, customerAssignmentsPage, rolesPermissionsPage } from "../pages/access-management";
import { PageFactory } from "../router";
import { devicesWorkspace } from "../pages/devices";
import { commissionWorkspace } from "../pages/commission-workspace";
import type { Company, Currency, Customer, User } from "../types/domain";

export interface AppState {
  brandName: string;
  brandLogoPath: string;
  user: User | null;
  customers: Customer[];
  customer: Customer | null;
  activeCustomerId: string | null;
  customerCompanies: Company[];
  customerCompany: Company | null;
  /** @deprecated compatibility aliases; these always mirror customer context. */
  companies: Company[];
  company: Company | null;
  currency: Currency;
  fxRates: Record<string, number> | null;
  cartCount: number;
  notificationCount: number;
  watermarkEnabled: boolean;
  customerIncentiveVisible: boolean;
}

type Listener = (state: AppState) => void;

const initial: AppState = {
  brandName: "Moneda Technologies",
  brandLogoPath: "/brand/image.png",
  user: null,
  customers: [],
  customer: null,
  activeCustomerId: null,
  customerCompanies: [],
  customerCompany: null,
  companies: [],
  company: null,
  currency: "EUR",
  fxRates: null,
  cartCount: 0,
  notificationCount: 0,
  watermarkEnabled: true,
  customerIncentiveVisible: false,
};

class Store {
  private value: AppState = initial;
  private listeners = new Set<Listener>();

  get state(): AppState { return this.value; }

  set(patch: Partial<AppState>): void {
    this.value = { ...this.value, ...patch };
    this.listeners.forEach((listener) => listener(this.value));
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  can(permission: string): boolean {
    const user = this.value.user;
    if (!user) return false;
    // The canonical Superadmin role is the recovery authority. Existing
    // installations can carry a stale role-permission snapshot until the
    // startup migration is applied, but that must not hide legitimate
    // Superadmin controls in the UI. The API still authorizes every action.
    if (user.role_id === "superadmin") return true;
    if (user.permissions.includes(permission)) return true;
    // These modules are part of every authenticated sales role's read scope.
    // Keep this UI fallback for older sessions whose role document predates
    // the finance-navigation migration; the backend remains authoritative for
    // every request and still enforces customer/ownership scope.
    const financeReadPermissions = new Set(["payments.view", "incentives.view", "credit_notes.view"]);
    return financeReadPermissions.has(permission) && ["superadmin", "admin", "manager_sales_admin", "user"].includes(user.role_id);
  }
}

export const appStore = new Store();
export const routes: Record<string, PageFactory> = {
  "/customer-selection": companySelectionPage,
  "/company-selection": companySelectionPage,
  "/calculator": () => companySelectionPage({ preserveCurrent: true, nextPath: "/products" }),
  "/products": () => catalogPage("", new URLSearchParams(location.search).get("order_id") ?? undefined),
  "/products/blankets": () => catalogPage("blankets", new URLSearchParams(location.search).get("order_id") ?? undefined),
  "/products/mpacks": () => catalogPage("mpacks", new URLSearchParams(location.search).get("order_id") ?? undefined),
  "/products/chemicals": () => catalogPage("chemicals", new URLSearchParams(location.search).get("order_id") ?? undefined),
  "/cart": cartPage,
  "/quotation": quotationPreparationPage,
  "/quotation/create": quotationPreparationPage,
  "/quotations/create": quotationPreparationPage,
  "/quotation-preview": quotationPreviewPage,
  "/dashboard": dashboardPage,
  "/catalog": catalogPage,
  "/customers": customersPage,
  "/quotations": quotationsPage,
  "/orders": () => ordersPage("working"),
  "/order-confirmations": () => ordersPage("final"),
  "/banking": bankingPage,
  "/payments": paymentsPage,
  "/incentives": () => commissionWorkspace("overview"),
  "/incentives/overview": () => commissionWorkspace("overview"),
  "/incentives/rules": () => commissionWorkspace("rules"),
  "/incentives/user": () => commissionWorkspace("allocations"),
  "/incentives/allocations": () => commissionWorkspace("allocations"),
  "/incentives/settlements": () => commissionWorkspace("settlements"),
  "/incentives/payouts": () => commissionWorkspace("settlements"),
  "/incentives/customer": () => commissionWorkspace("allocations"),
  "/credit-notes": creditNotesPage,
  "/customer-credits": customerCreditsPage,
  "/crm": crmPage,
  "/reminders": remindersWorkspacePage,
  "/reports": reportsPage,
  "/reports/sales-performance": () => reportDetailPage("sales-performance"),
  "/reports/quotation-analysis": () => reportDetailPage("quotation-analysis"),
  "/reports/customer-growth": () => reportDetailPage("customer-growth"),
  "/reports/product-demand": () => reportDetailPage("product-demand"),
  "/reports/tax-summary": () => reportDetailPage("tax-summary"),
  "/reports/currency-exposure": () => reportDetailPage("currency-exposure"),
  "/companies": companiesPage,
  "/users": usersPage,
  "/roles-permissions": rolesPermissionsPage,
  "/customer-assignments": customerAssignmentsPage,
  "/activity": activityPage,
  "/login-devices": devicesWorkspace,
  "/my-devices": devicesWorkspace,
  "/admin": adminPage,
  "/price-lists": adminPage,
  "/settings": settingsPage,
  "/settings/currencies": () => settingsPage("currencies"),
  "/settings/communication": () => settingsPage("communication"),
  "/settings/workdrive": () => settingsPage("workdrive"),
  "/settings/security": () => settingsPage("security"),
  "/profile": profilePage,
  "/my-bank-details": myBankDetailsPage,
  "/account/price-lists": accountPriceListsPage,
};
