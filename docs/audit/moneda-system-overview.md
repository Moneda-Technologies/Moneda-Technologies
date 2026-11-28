# Moneda system overview

Assessment date: 28 November 2026 (Asia/Calcutta). Checkout: `cbda3ebf8614c495ac7753d396cd0a2bdcd24c7d`, branch `main`. Assessment only; implementation requires a subsequent instruction.

## Reading guide and evidence limits

| Document | Purpose |
|---|---|
| [UI/UX](moneda-ui-ux-audit.md) | All routed page families, design standards, ten priority screens |
| [Architecture](moneda-architecture-audit.md) | Code, data model, integrations and business transitions |
| [Security](moneda-security-audit.md) | Confirmed flaw, incident implications, restricted deployment and recovery |
| [Performance](moneda-performance-audit.md) | Bottleneck hypotheses, reliability and measurement plan |
| [Roadmap](moneda-improvement-roadmap.md) | Recommendation register with impact, risk, dependencies and acceptance gates |
| [Feature/test matrix](moneda-feature-test-matrix.md) | Existing evidence, missing coverage and executable acceptance criteria |

Evidence labels throughout this package:

- **V — verified locally:** source/inventory/static check or isolated reproduction performed in this audit. Runtime tests are explicitly identified.
- **C — code observation:** behavior inferred from a named code path; not proof of deployed behavior.
- **D — dated evidence:** existing 27 November incident/data assessments, read locally. Production was not revisited in this audit.
- **P — potential issue:** hypothesis requiring a targeted test or operational measurement.
- **U — unverified:** browser rendering, live provider acceptance, current Atlas contents/settings, host state or performance not established here.
- **Proposal:** a future design or acceptance target, not current functionality.

No production connection, deployment, credential rotation, source-code change or database mutation was made. Isolated tests use synthetic/in-memory data. Existing `docs/security/` and `output/production-data-dependencies-20261127/`, `output/security-assessment-20261127/`, `output/security-audit-20261127/` were already untracked and are preserved. No `.env`, cookie file, private key or raw customer records were copied into this package.

**Coverage boundary:** complete static route and major-module inventory; source-based assessment of all routed page families. This is not a completed browser usability study, penetration test, live database integrity scan, load test or forensic acquisition. Those validation gates remain explicit in the roadmap. Older code is retained as potentially relevant compatibility behavior; age or test scarcity is not evidence of disuse.

## Executive assessment

Moneda is a substantial commercial platform, not merely a calculator. Its strongest foundations are server-side decimal pricing, saved commercial snapshots, customer/team authorization helpers, versioned PDFs, device policy, and mocked-provider tests. Retain these business rules. A modular Flask application and TypeScript frontend are appropriate; a wholesale rewrite or immediate microservice split would add migration risk without addressing the main problems.

The highest-priority application finding is **locally reproduced Admin-to-Superadmin promotion of another user** through the user-update API. The largest operational concern is the dated, confirmed ability of the deployment account to exercise host-root authority through Docker. The old host is not a trustworthy recovery baseline. Atlas independence protects against losing the database merely by replacing the VPS, but does not protect credentials or prevent unauthorized database access. The dated principal was `atlasAdmin`.

Startup also performs catalogue reconciliation, index changes, assignment backfills, payment repair and quotation repair. `AUTO_SEED=false` does not make startup read-only. This complicates safe cutover, replicas, rollback and least-privilege application credentials. Architecture work should isolate these mutations before broad UI or performance changes.

## Repository map

| Area | Purpose and dependencies |
|---|---|
| `frontend/src/main.ts`, `router.ts`, `state/` | Vite TypeScript SPA bootstrap, History API routes, shared state/customer context; consumes cookie-authenticated `/api/v1` |
| `frontend/src/pages/` | Eighteen page modules; several export multiple routed experiences and legacy factories |
| `frontend/src/components/`, `layouts/shell.ts` | Dialogs, PDF viewer, icons, toasts, passwords, avatars, viewport menus, sidebar/header and notifications |
| `frontend/src/styles/` | Existing tokens, base controls, shell and large page-specific stylesheet |
| `backend/app/__init__.py`, `config.py`, `extensions.py` | Flask factory, configuration, CORS, limiter, store/provider wiring, startup mutations and dual API registration |
| `backend/app/*/routes.py` | Domain blueprints; 226 route declarations, generally registered at legacy and `/api/v1` prefixes |
| `backend/app/repositories/store.py` | MemoryStore/MongoStore protocol, CRUD, counters, index setup and embedded index/data migrations |
| `backend/app/models/schemas.py`, `auth/schemas.py` | Partial Pydantic contracts; routes also contain manual parsing and validation |
| `backend/app/services/` | Seed/catalogue reconciliation, commercial rules, audit, data paths, signatures, WorkDrive and archive orchestration |
| `backend/tests/`, `frontend/tests/` | Pytest suite and Node location-consent tests; no checked-in general browser E2E runner found |
| `data/` | Canonical/bootstrap catalogues, commercial datasets and reference assets; not a production backup |
| `templates/quotation/`, `backend/app/quotations/pdf.py` | HTML quotation asset plus active ReportLab renderer; inspect callers before retiring either |
| `generated/`, `uploads/` | Runtime files; persisted version PDFs also live in MongoDB, not solely here |
| `scripts/`, `backend/manage.py`, repair scripts | Operational import/audit/reset/render/repair utilities; classify destructive scripts separately |
| `docker/`, `docker-compose.yml`, `deploy.sh`, `.github/workflows/deploy.yml` | Images, frontend proxy, loopback ports, named volumes and push-to-main SSH deployment |
| `backups/`, `output/`, `docs/security/` | Local historic artifacts and recent incident evidence; provenance and completeness vary |

## Current architecture

```mermaid
flowchart LR
  Browser[TypeScript SPA / browser GPS + fingerprint]
  Host[Host Nginx / TLS]
  Static[Frontend Nginx / SPA + API proxy]
  API[Flask / Gunicorn: 2 workers x 4 threads]
  Store[Store abstraction]
  Atlas[(Independent MongoDB Atlas)]
  Redis[(Redis rate limiter)]
  Files[(Uploads + generated PDF volumes)]
  Mail[Zoho Mail OAuth API]
  WD[Zoho WorkDrive]
  FX[Frankfurter / ECB reference rates]
  Browser --> Host --> Static --> API
  API --> Store --> Atlas
  API --> Redis
  API --> Files
  API --> Mail
  API --> WD
  API --> FX
  API --> Worker[Per-process login email worker]
  Worker --> Atlas
  Worker --> Mail
  ComposeMongo[(Compose Mongo volume: not dated active production DB)]
  CI[Push main / GitHub Actions] --> SSH[Deployment SSH account]
  SSH --> Docker[Rootful Docker + checkout deploy.sh]
  Docker --> API
  Docker --> Static
```

The host/Atlas runtime topology is **D**, corroborated by checked-in Compose/code where applicable. Current local processes were not used as evidence of production behavior.

## Feature/module inventory

| Feature | Primary modules | Inputs, output and dependencies |
|---|---|---|
| Password, OTP, signup/reset, emergency access | `auth/routes.py`, `service.py`, `schemas.py`, `policy.py`; `pages/login.ts`, `auth.ts` | User/role records; hashed passwords/OTP challenges; email domain policy; sessions and location/device establishment |
| HTTPS, IP and GPS evidence | `middleware/client_ip.py`, `auth/login_location.py`, `diagnostics.py`; `auth/login-location.ts`, utilities | Explicit trusted peers/hops, browser consent/freshness/accuracy/fingerprint; login events and retention TTL |
| Device authorization/approval | `devices/routes.py`, `service.py`, `geolocation.py`; pending/access-management/users UI | Hashed device tokens, approval links, administrator status changes, notification and mail; Admin/Superadmin exemptions are intentional policy |
| Roles and scope | `middleware/access.py`, `services/business_logic.py`, `admin/routes.py`; state/shell/access UI | Global capabilities plus team/customer relationships; compatibility role/session aliases |
| Users and irreversible account deletion | `admin/routes.py`, `admin/user_deletion.py` | Superadmin invitation/password/deletion controls; transaction-backed deletion preserves business history; file cleanup requires separate review |
| Account/profile/bank details | `api/system.py`, `account/*`, `finance/bank_details.py`; management/finance UI | Photo/signature/email change; local files, optional WorkDrive; sensitive bank records |
| Customer businesses and selection | `customers/*`, `companies/routes.py`; customers/company-selection UI | Assignment/creator scope, country/region, client/account types, currency, addresses and commercial defaults |
| Customer logos/cards/files | `customers/assets.py`, `routes.py`; customers UI | Image/PDF validation, thumbnails, filesystem metadata and WorkDrive sync |
| Catalogue families | `catalog/*`, `services/seed.py`; `pages/catalog.ts` | Blankets, MPacks/underpacking, chemicals, machine/options/bar data; pending/on-request price states |
| Pricing engine | `pricing/engine.py`, `tax.py`, `price_lists.py`, `routes.py` | Dimensions/units, pack/sheet rounding, EUR master, discount caps, account/customer/shipping selection; server-calculated preview/snapshot |
| Administrative pricing/import | `admin/routes.py`; `pricing-management.ts`, `management.ts` | Master EUR and MPack matrices, price history, CSV/JSON import validation/commit; `.xlsx` parser behavior needs verification |
| Official account price-list documents | `price_lists/routes.py`; `account-price-lists.ts` | Definition records, private document retrieval and explicitly requested email sends |
| Currency reference/display | `exchange_rates/*`; shell/dashboard | EUR to USD/INR, six-hour default cache, stored fallback and provider metadata; conversion snapshot is explicit |
| Customer-scoped cart | `pricing/routes.py`; quotations/catalog UI | Unique user+customer cart; item edits and server pricing; selection change must not delete other carts |
| Quotation creation/preview/send | `quotations/service.py`, `routes.py`; quotations UI | Saved EUR cart state, chosen billing/shipping, transport/payment/validity, converted final currency, PDF and recipient routing |
| Quotation history/archive/restore | `quotations/routes.py`, `integrity.py`, `services/document_archive.py` | Revision snapshots and binary PDFs, diffs, signatures, restore/archive semantics, scoped history retrieval |
| Working orders | `orders/routes.py`; orders/document-editor/catalog UI | Quotation conversion, unique linkage, item edits, payment/material readiness, historical snapshots and resend/status emails |
| Final order confirmations | `orders/routes.py` | Superadmin finalization, Advance paid gate vs non-Advance materials gate, locked final snapshot, canonical PDF, incentives and archives |
| Payments/banking | `finance/routes.py`, `service.py`; finance UI | Awaiting/confirmed/rejected/void/deleted records, proof, Superadmin confirmation, rollup, outstanding/customer credit and locks |
| Incentives and commissions | `services/business_logic.py`, `finance/*`, admin configuration; configurator/finance UI | Category/configuration precedence, creator/manager/customer allocation snapshots, ceilings, payouts, cancellation and immutable history |
| Credit notes/customer credits | `finance/routes.py`, `service.py` | Order-linked immutable adjustments, incentive adjustments, void/reversal rules and overpayment rollups; not simply a second payment screen |
| CRM and reminders | `crm/routes.py`; `pages/crm.ts` | Scoped leads, ownership/stages/values, quotations/orders links, recurring follow-up completion |
| Dashboard/reports/search/export | `reports/routes.py`; dashboard/reports/shell | Six report detail slugs, metrics/charts, CSV and search; visibility and dataset caps require care |
| Mail and OAuth administration | `communication/email.py`, `zoho.py`, `integrations/routes.py` | Purpose-to-sender aliases, To/CC/BCC/Reply-To, regional OAuth/account identity, PKCE/state, diagnostic logs |
| Durable security notifications | `communication/security_outbox.py` | Mongo jobs with TTL, attempts/lease/claim, daemon-thread delivery; OTP/approval remain synchronous |
| WorkDrive/profile and document archive | `services/workdrive.py`, `document_archive.py`, account sync | Encrypted grant, local/remote mapping, user+company destinations, retry/repair tools and failure statuses |
| WhatsApp | `communication/whatsapp.py`, quotation route | Mock provider in tests/demo; disabled provider in normal runtime. Preserve compatibility, do not advertise live delivery |
| Administration/system | `admin/routes.py`, `api/system.py` | Settings, public config/health/OpenAPI, imports, audit pagination, notifications, diagnostics and resync |

## Business lifecycle and invariants

```mermaid
flowchart TD
  C[Authorized customer + shipping/account context] --> P[Configure / server price in EUR]
  P --> Cart[User + customer cart snapshots]
  Cart --> Q[Quotation / version + signature + PDF]
  Q --> Send[Explicit send / approved identity + routing]
  Q --> W[Working Order / editable snapshot]
  W --> A{Payment terms}
  A -->|Advance| Paid[Confirmed receipts cover required total]
  A -->|Other terms| Ready[Materials ready]
  Paid --> F[Superadmin finalizes locked confirmation]
  Ready --> F
  F --> I[Incentive allocation snapshots]
  F --> Doc[Saved documents / WorkDrive archive state]
  F --> CN[Credit notes / financial adjustments]
  I --> Pay[Payout / confirmation / reports]
```

Preserve: fixed Moneda issuer; canonical customer ownership; authoritative server pricing; EUR master; current tax-free active calculation behavior; precise MPack sheet/box rounding; blanket limits; historical prices, FX, addresses, signatures and incentive rules as snapshots. Do not reprice saved documents on view, turn pending prices into zero, count pending payments as confirmed, or cancel paid incentives during cleanup. Any business-rule change needs separate approval.

## Recommended overall architecture

Retain a **modular monolith**: thin Flask controllers → application services → domain calculation/state-transition functions → typed repositories/unit-of-work. Keep external-provider adapters behind interfaces. Move migration execution out of web startup. Introduce one separately managed worker for document/archive/communication jobs, with durable claims, idempotency and reconciliation. Keep Atlas independent; isolate staging with synthetic data and its own keys/buckets/grants. Continue Vite/TypeScript while extracting shared UI primitives and per-feature controllers, lazy-loaded from a single route manifest.

Run the application on a clean dedicated host with a restricted release mechanism, immutable CI-built artifacts, application-only data access, private uploads, and independent backup/restore evidence. Coding agents must have no general production SSH, sudo, Docker socket, host-path or deployment-wrapper edit authority. Details and migration gates are in the security audit.


## Appendix A ? Complete static frontend route manifest

53 explicit route keys in `state/store.ts`. Authentication entries are dispatched in `main.ts`.

| Route | Factory / delegate |
|---|---|
| `/customer-selection` | `companySelectionPage` |
| `/company-selection` | `companySelectionPage` |
| `/calculator` | `() => companySelectionPage({ preserveCurrent: true, nextPath: "/products" })` |
| `/products` | `() => catalogPage("", new URLSearchParams(location.search).get("order_id") ?? undefined)` |
| `/products/blankets` | `() => catalogPage("blankets", new URLSearchParams(location.search).get("order_id") ?? undefined)` |
| `/products/mpacks` | `() => catalogPage("mpacks", new URLSearchParams(location.search).get("order_id") ?? undefined)` |
| `/products/chemicals` | `() => catalogPage("chemicals", new URLSearchParams(location.search).get("order_id") ?? undefined)` |
| `/cart` | `cartPage` |
| `/quotation` | `quotationPreparationPage` |
| `/quotation/create` | `quotationPreparationPage` |
| `/quotations/create` | `quotationPreparationPage` |
| `/quotation-preview` | `quotationPreviewPage` |
| `/dashboard` | `dashboardPage` |
| `/catalog` | `catalogPage` |
| `/customers` | `customersPage` |
| `/quotations` | `quotationsPage` |
| `/orders` | `() => ordersPage("working")` |
| `/order-confirmations` | `() => ordersPage("final")` |
| `/banking` | `bankingPage` |
| `/payments` | `paymentsPage` |
| `/incentives` | `incentivesPage` |
| `/incentives/overview` | `incentivesPage` |
| `/incentives/rules` | `incentivesPage` |
| `/incentives/user` | `incentivesPage` |
| `/incentives/payouts` | `incentivesPage` |
| `/incentives/customer` | `customerIncentivesPage` |
| `/credit-notes` | `creditNotesPage` |
| `/customer-credits` | `customerCreditsPage` |
| `/crm` | `crmPage` |
| `/reminders` | `remindersWorkspacePage` |
| `/reports` | `reportsPage` |
| `/reports/sales-performance` | `() => reportDetailPage("sales-performance")` |
| `/reports/quotation-analysis` | `() => reportDetailPage("quotation-analysis")` |
| `/reports/customer-growth` | `() => reportDetailPage("customer-growth")` |
| `/reports/product-demand` | `() => reportDetailPage("product-demand")` |
| `/reports/tax-summary` | `() => reportDetailPage("tax-summary")` |
| `/reports/currency-exposure` | `() => reportDetailPage("currency-exposure")` |
| `/companies` | `companiesPage` |
| `/users` | `usersPage` |
| `/roles-permissions` | `rolesPermissionsPage` |
| `/customer-assignments` | `customerAssignmentsPage` |
| `/activity` | `activityPage` |
| `/login-devices` | `loginDevicesPage` |
| `/admin` | `adminPage` |
| `/price-lists` | `adminPage` |
| `/settings` | `settingsPage` |
| `/settings/currencies` | `() => settingsPage("currencies")` |
| `/settings/communication` | `() => settingsPage("communication")` |
| `/settings/workdrive` | `() => settingsPage("workdrive")` |
| `/settings/security` | `() => settingsPage("security")` |
| `/profile` | `profilePage` |
| `/my-bank-details` | `myBankDetailsPage` |
| `/account/price-lists` | `accountPriceListsPage` |

Dynamic patterns: `/customers/:id`, `/quotation/:id`, `/quotations/:id`, `/orders/:id`, `/order-confirmations/:id`, `/quotations/:id/edit`, `/orders/:id/edit`; query parameters drive report/pricing/incentive/customer filters. `/`, `/login`, `/home` resolve according to authentication state. Public `/signup`, `/forgot-password`, `/reset-password` are bootstrapped outside the workspace router.

## Appendix B ? Backend route declarations and visible decorators

226 blueprint route declarations. Paths below are the legacy blueprint prefixes parsed statically. The same declarations are also registered at the matching `/api/v1` prefix by `create_app`; root `/health` is separate. The decorator column is evidence of visible guards, not a complete authorization verdict: handlers/global hooks may apply further scope, callback-state or role checks. Inspect named handler before changing protection.

| Method | Declared legacy path | Source / handler | Visible decorators |
|---|---|---|---|
| `POST` | `/api/products` | [backend/app/admin/routes.py:344](../../backend/app/admin/routes.py#L344) `create_product` | `permission_required("products.create")` |
| `POST` | `/api/categories` | [backend/app/admin/routes.py:375](../../backend/app/admin/routes.py#L375) `create_category` | `permission_required("products.create")` |
| `PATCH` | `/api/categories/<category_id>` | [backend/app/admin/routes.py:390](../../backend/app/admin/routes.py#L390) `update_category` | `permission_required("products.update")` |
| `PATCH` | `/api/products/<product_id>/pricing` | [backend/app/admin/routes.py:403](../../backend/app/admin/routes.py#L403) `update_pricing` | `permission_required("pricing.edit")` |
| `GET` | `/api/products/<product_id>/price-history` | [backend/app/admin/routes.py:478](../../backend/app/admin/routes.py#L478) `price_history` | `permission_required("pricing.view")` |
| `GET` | `/api/admin/pricing/products` | [backend/app/admin/routes.py:550](../../backend/app/admin/routes.py#L550) `list_pricing_products` | `permission_required("pricing.history")` |
| `GET` | `/api/admin/price-lists` | [backend/app/admin/routes.py:580](../../backend/app/admin/routes.py#L580) `price_lists` | `permission_required("pricing.history")` |
| `PATCH` | `/api/admin/price-lists/mpack` | [backend/app/admin/routes.py:748](../../backend/app/admin/routes.py#L748) `update_mpack_price_list` | `superadmin_required` |
| `GET` | `/api/admin/pricing/products/<resource_id>` | [backend/app/admin/routes.py:818](../../backend/app/admin/routes.py#L818) `pricing_product_detail` | `permission_required("pricing.history")` |
| `PATCH` | `/api/admin/pricing/products/<resource_id>` | [backend/app/admin/routes.py:834](../../backend/app/admin/routes.py#L834) `edit_master_price` | `superadmin_required` |
| `GET` | `/api/admin/pricing/history/<resource_id>` | [backend/app/admin/routes.py:894](../../backend/app/admin/routes.py#L894) `master_price_history` | `permission_required("pricing.history")` |
| `PATCH` | `/api/products/<product_id>` | [backend/app/admin/routes.py:906](../../backend/app/admin/routes.py#L906) `update_product` | `permission_required("products.update")` |
| `GET` | `/api/admin/users` | [backend/app/admin/routes.py:918](../../backend/app/admin/routes.py#L918) `list_users` | `permission_required("users.view")` |
| `GET` | `/api/admin/users/<user_id>/profile/photo/file` | [backend/app/admin/routes.py:981](../../backend/app/admin/routes.py#L981) `admin_user_profile_photo_file` | `permission_required("users.view")` |
| `GET` | `/api/admin/device-ip-diagnostics` | [backend/app/admin/routes.py:997](../../backend/app/admin/routes.py#L997) `device_ip_diagnostics` | `superadmin_required` |
| `GET` | `/api/admin/users/<user_id>/devices` | [backend/app/admin/routes.py:1006](../../backend/app/admin/routes.py#L1006) `list_user_devices` | `permission_required("users.view")` |
| `GET` | `/api/admin/users/<user_id>/relationships` | [backend/app/admin/routes.py:1024](../../backend/app/admin/routes.py#L1024) `user_relationships` | `permission_required("users.view")` |
| `POST` | `/api/admin/users/<user_id>/devices/<device_id>/approve` | [backend/app/admin/routes.py:1112](../../backend/app/admin/routes.py#L1112) `approve_device` | `permission_required("users.update")` |
| `POST` | `/api/admin/users/<user_id>/devices/<device_id>/reject` | [backend/app/admin/routes.py:1118](../../backend/app/admin/routes.py#L1118) `reject_device` | `permission_required("users.update")` |
| `POST` | `/api/admin/users/<user_id>/devices/<device_id>/reinstate` | [backend/app/admin/routes.py:1125](../../backend/app/admin/routes.py#L1125) `reinstate_device` | `permission_required("users.update")` |
| `POST` | `/api/admin/users/<user_id>/devices/<device_id>/revoke` | [backend/app/admin/routes.py:1132](../../backend/app/admin/routes.py#L1132) `revoke_device` | `permission_required("users.update")` |
| `POST` | `/api/admin/users/<user_id>/devices/revoke-all` | [backend/app/admin/routes.py:1139](../../backend/app/admin/routes.py#L1139) `revoke_all_devices` | `permission_required("users.update")` |
| `DELETE` | `/api/admin/users/<user_id>/devices/<device_id>` | [backend/app/admin/routes.py:1159](../../backend/app/admin/routes.py#L1159) `delete_denied_device` | `permission_required("users.update")` |
| `POST` | `/api/admin/users` | [backend/app/admin/routes.py:1188](../../backend/app/admin/routes.py#L1188) `create_user` | `permission_required("users.create")` |
| `DELETE` | `/api/admin/users/<user_id>` | [backend/app/admin/routes.py:1367](../../backend/app/admin/routes.py#L1367) `permanently_delete_user` | `superadmin_required` |
| `PATCH` | `/api/admin/users/<user_id>` | [backend/app/admin/routes.py:1383](../../backend/app/admin/routes.py#L1383) `update_user` | `permission_required("users.update")` |
| `GET` | `/api/admin/users/<user_id>/incentive-configuration` | [backend/app/admin/routes.py:1540](../../backend/app/admin/routes.py#L1540) `get_user_incentive_configuration` | `permission_required("incentives.manage")` |
| `PUT` | `/api/admin/users/<user_id>/incentive-configuration` | [backend/app/admin/routes.py:1598](../../backend/app/admin/routes.py#L1598) `update_user_incentive_configuration` | `permission_required("incentives.manage")` |
| `POST` | `/api/admin/users/<user_id>/password` | [backend/app/admin/routes.py:1735](../../backend/app/admin/routes.py#L1735) `set_user_password` | `superadmin_required` |
| `GET` | `/api/admin/roles` | [backend/app/admin/routes.py:1762](../../backend/app/admin/routes.py#L1762) `list_roles` | `superadmin_required` |
| `POST` | `/api/admin/roles` | [backend/app/admin/routes.py:1772](../../backend/app/admin/routes.py#L1772) `create_role` | `superadmin_required` |
| `GET` | `/api/admin/user-role-options` | [backend/app/admin/routes.py:1794](../../backend/app/admin/routes.py#L1794) `user_role_options` | `permission_required("users.view")` |
| `GET` | `/api/admin/incentive-rules` | [backend/app/admin/routes.py:1806](../../backend/app/admin/routes.py#L1806) `list_incentive_rules` | `permission_required("incentives.manage")` |
| `GET` | `/api/admin/incentive-configurator` | [backend/app/admin/routes.py:1813](../../backend/app/admin/routes.py#L1813) `incentive_configurator` | `permission_required("incentives.manage")` |
| `POST` | `/api/admin/incentive-rules/configure-products` | [backend/app/admin/routes.py:2041](../../backend/app/admin/routes.py#L2041) `configure_product_incentive_rules` | `permission_required("incentives.manage")` |
| `POST` | `/api/admin/incentive-rules` | [backend/app/admin/routes.py:2116](../../backend/app/admin/routes.py#L2116) `create_incentive_rule` | `permission_required("incentives.manage")` |
| `PATCH` | `/api/admin/incentive-rules/<rule_id>` | [backend/app/admin/routes.py:2183](../../backend/app/admin/routes.py#L2183) `update_incentive_rule` | `permission_required("incentives.manage")` |
| `GET` | `/api/admin/pricing/client-types` | [backend/app/admin/routes.py:2214](../../backend/app/admin/routes.py#L2214) `client_type_pricing` | `permission_required("pricing.history")` |
| `PATCH` | `/api/admin/roles/<role_id>` | [backend/app/admin/routes.py:2221](../../backend/app/admin/routes.py#L2221) `update_role` | `superadmin_required` |
| `DELETE` | `/api/admin/roles/<role_id>` | [backend/app/admin/routes.py:2248](../../backend/app/admin/routes.py#L2248) `delete_role` | `superadmin_required` |
| `GET` | `/api/admin/audit-logs` | [backend/app/admin/routes.py:2266](../../backend/app/admin/routes.py#L2266) `audit_logs` | `permission_required("audit_logs.view")` |
| `GET` | `/api/settings` | [backend/app/admin/routes.py:2315](../../backend/app/admin/routes.py#L2315) `get_settings` | `permission_required("settings.view")` |
| `GET` | `/api/admin/customer-incentive-visibility` | [backend/app/admin/routes.py:2326](../../backend/app/admin/routes.py#L2326) `customer_incentive_visibility` | `superadmin_required` |
| `PATCH` | `/api/admin/customer-incentive-visibility` | [backend/app/admin/routes.py:2338](../../backend/app/admin/routes.py#L2338) `update_customer_incentive_visibility` | `superadmin_required` |
| `GET` | `/api/admin/email/health` | [backend/app/admin/routes.py:2354](../../backend/app/admin/routes.py#L2354) `email_health` | `permission_required("settings.manage")` |
| `PATCH` | `/api/settings` | [backend/app/admin/routes.py:2380](../../backend/app/admin/routes.py#L2380) `update_settings` | `permission_required("settings.manage")` |
| `POST` | `/api/admin/import/products/validate` | [backend/app/admin/routes.py:2414](../../backend/app/admin/routes.py#L2414) `validate_product_import` | `permission_required("products.create")` |
| `POST` | `/api/admin/import/products` | [backend/app/admin/routes.py:2496](../../backend/app/admin/routes.py#L2496) `commit_product_import` | `permission_required("products.create")` |
| `POST` | `/api/admin/users/<user_id>/profile/<asset>` | [backend/app/admin/routes.py:2522](../../backend/app/admin/routes.py#L2522) `admin_upload_profile_asset` | `superadmin_required` |
| `GET` | `/api/admin/workdrive/status` | [backend/app/admin/routes.py:2556](../../backend/app/admin/routes.py#L2556) `workdrive_status` | `permission_required("settings.view")` |
| `POST` | `/api/admin/workdrive/test` | [backend/app/admin/routes.py:2611](../../backend/app/admin/routes.py#L2611) `workdrive_test` | `permission_required("settings.manage")` |
| `GET` | `/api/admin/workdrive/diagnostic` | [backend/app/admin/routes.py:2670](../../backend/app/admin/routes.py#L2670) `workdrive_diagnostic` | `permission_required("settings.manage")` |
| `GET` | `/api/admin/workdrive/quotation-archive-diagnostic/<quotation_id>/<version_id>` | [backend/app/admin/routes.py:2690](../../backend/app/admin/routes.py#L2690) `workdrive_quotation_archive_diagnostic` | `permission_required("settings.manage")` |
| `POST` | `/api/admin/workdrive/quotation-archive-mapping-repair/<quotation_id>/<version_id>` | [backend/app/admin/routes.py:2750](../../backend/app/admin/routes.py#L2750) `repair_quotation_archive_mappings` | `permission_required("settings.manage")` |
| `POST` | `/api/admin/workdrive/resync-user/<user_id>` | [backend/app/admin/routes.py:2827](../../backend/app/admin/routes.py#L2827) `resync_workdrive_user` | `superadmin_required` |
| `POST` | `/api/admin/workdrive/resync-all` | [backend/app/admin/routes.py:2848](../../backend/app/admin/routes.py#L2848) `resync_workdrive_all` | `superadmin_required` |
| `POST` | `/api/admin/workdrive/resync-failed` | [backend/app/admin/routes.py:2880](../../backend/app/admin/routes.py#L2880) `resync_workdrive_failed` | `permission_required("settings.manage")` |
| `GET` | `/api/health` | [backend/app/api/system.py:27](../../backend/app/api/system.py#L27) `health` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/config` | [backend/app/api/system.py:48](../../backend/app/api/system.py#L48) `public_config` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/me` | [backend/app/api/system.py:74](../../backend/app/api/system.py#L74) `me` | `login_required(allow_pending=True)` |
| `GET` | `/api/me/device-access` | [backend/app/api/system.py:134](../../backend/app/api/system.py#L134) `device_access` | `login_required(allow_pending=True)` |
| `PATCH` | `/api/me` | [backend/app/api/system.py:140](../../backend/app/api/system.py#L140) `update_profile` | `login_required` |
| `GET` | `/api/profile/signature` | [backend/app/api/system.py:158](../../backend/app/api/system.py#L158) `get_profile_signature` | `login_required` |
| `GET` | `/api/profile/signature/file` | [backend/app/api/system.py:178](../../backend/app/api/system.py#L178) `get_profile_signature_file` | `login_required` |
| `POST` | `/api/profile/signature` | [backend/app/api/system.py:191](../../backend/app/api/system.py#L191) `upload_profile_signature` | `login_required` |
| `DELETE` | `/api/profile/signature` | [backend/app/api/system.py:214](../../backend/app/api/system.py#L214) `delete_profile_signature` | `login_required` |
| `GET` | `/api/profile/photo` | [backend/app/api/system.py:233](../../backend/app/api/system.py#L233) `get_profile_photo` | `login_required` |
| `GET` | `/api/profile/photo/file` | [backend/app/api/system.py:245](../../backend/app/api/system.py#L245) `get_profile_photo_file` | `login_required` |
| `POST` | `/api/profile/photo` | [backend/app/api/system.py:258](../../backend/app/api/system.py#L258) `upload_profile_photo` | `login_required` |
| `DELETE` | `/api/profile/photo` | [backend/app/api/system.py:282](../../backend/app/api/system.py#L282) `delete_profile_photo` | `login_required` |
| `POST` | `/api/profile/email-change/request` | [backend/app/api/system.py:380](../../backend/app/api/system.py#L380) `request_email_change` | `login_required` |
| `POST` | `/api/profile/email-change/resend` | [backend/app/api/system.py:390](../../backend/app/api/system.py#L390) `resend_email_change` | `login_required` |
| `POST` | `/api/profile/email-change/verify` | [backend/app/api/system.py:400](../../backend/app/api/system.py#L400) `verify_email_change` | `login_required` |
| `POST` | `/api/profile/email-change/cancel` | [backend/app/api/system.py:443](../../backend/app/api/system.py#L443) `cancel_email_change` | `login_required` |
| `GET` | `/api/notifications` | [backend/app/api/system.py:455](../../backend/app/api/system.py#L455) `notifications` | `login_required` |
| `PATCH` | `/api/notifications/<notification_id>` | [backend/app/api/system.py:463](../../backend/app/api/system.py#L463) `mark_notification_read` | `login_required` |
| `DELETE` | `/api/notifications/<notification_id>` | [backend/app/api/system.py:475](../../backend/app/api/system.py#L475) `delete_notification` | `login_required` |
| `DELETE` | `/api/notifications` | [backend/app/api/system.py:496](../../backend/app/api/system.py#L496) `delete_notifications` | `login_required` |
| `GET` | `/api/openapi.json` | [backend/app/api/system.py:506](../../backend/app/api/system.py#L506) `openapi` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/auth/login` | [backend/app/auth/routes.py:183](../../backend/app/auth/routes.py#L183) `password_login` | `limiter.limit("10 per 15 minutes")` |
| `POST` | `/api/auth/superadmin/emergency` | [backend/app/auth/routes.py:218](../../backend/app/auth/routes.py#L218) `superadmin_emergency_login` | `limiter.limit("5 per 15 minutes")` |
| `POST` | `/api/auth/request-otp` | [backend/app/auth/routes.py:238](../../backend/app/auth/routes.py#L238) `request_otp` | `limiter.limit("5 per 15 minutes")` |
| `POST` | `/api/auth/signup/start` | [backend/app/auth/routes.py:359](../../backend/app/auth/routes.py#L359) `signup_start` | `limiter.limit("5 per 15 minutes")` |
| `POST` | `/api/auth/signup/verify-email` | [backend/app/auth/routes.py:438](../../backend/app/auth/routes.py#L438) `signup_verify_email` | `limiter.limit("10 per 15 minutes")` |
| `POST` | `/api/auth/signup/complete` | [backend/app/auth/routes.py:463](../../backend/app/auth/routes.py#L463) `signup_complete` | `limiter.limit("5 per 15 minutes")` |
| `POST` | `/api/auth/verify-otp` | [backend/app/auth/routes.py:557](../../backend/app/auth/routes.py#L557) `verify_otp` | `limiter.limit("10 per 15 minutes")` |
| `POST` | `/api/auth/register` | [backend/app/auth/routes.py:616](../../backend/app/auth/routes.py#L616) `register` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/auth/reset-password` | [backend/app/auth/routes.py:622](../../backend/app/auth/routes.py#L622) `reset_password` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/auth/change-password` | [backend/app/auth/routes.py:646](../../backend/app/auth/routes.py#L646) `change_password` | `login_required` |
| `POST` | `/api/auth/demo` | [backend/app/auth/routes.py:666](../../backend/app/auth/routes.py#L666) `demo_login` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/auth/logout` | [backend/app/auth/routes.py:675](../../backend/app/auth/routes.py#L675) `logout` | `login_required` |
| `GET` | `/api/countries` | [backend/app/catalog/routes.py:34](../../backend/app/catalog/routes.py#L34) `countries` | `permission_required("customers.view")` |
| `GET` | `/api/categories` | [backend/app/catalog/routes.py:41](../../backend/app/catalog/routes.py#L41) `categories` | `login_required` |
| `GET` | `/api/machines` | [backend/app/catalog/routes.py:48](../../backend/app/catalog/routes.py#L48) `machines` | `permission_required("calculator.view")` |
| `POST` | `/api/machines` | [backend/app/catalog/routes.py:57](../../backend/app/catalog/routes.py#L57) `create_machine` | `permission_required("calculator.view")` |
| `GET` | `/api/catalog/families` | [backend/app/catalog/routes.py:91](../../backend/app/catalog/routes.py#L91) `catalog_families` | `permission_required("products.view")` |
| `GET` | `/api/catalog/product-types` | [backend/app/catalog/routes.py:100](../../backend/app/catalog/routes.py#L100) `product_types_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/blankets/categories` | [backend/app/catalog/routes.py:112](../../backend/app/catalog/routes.py#L112) `blanket_categories` | `permission_required("products.view")` |
| `GET` | `/api/catalog/blankets/options` | [backend/app/catalog/routes.py:121](../../backend/app/catalog/routes.py#L121) `blanket_options_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/blankets/bars` | [backend/app/catalog/routes.py:128](../../backend/app/catalog/routes.py#L128) `blanket_bars_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/blankets/products` | [backend/app/catalog/routes.py:137](../../backend/app/catalog/routes.py#L137) `blanket_products` | `permission_required("products.view")` |
| `GET` | `/api/catalog/blankets/products/<product_id>` | [backend/app/catalog/routes.py:152](../../backend/app/catalog/routes.py#L152) `blanket_product_detail` | `permission_required("products.view")` |
| `GET` | `/api/catalog/mpacks/types` | [backend/app/catalog/routes.py:175](../../backend/app/catalog/routes.py#L175) `mpack_types_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/mpacks/options` | [backend/app/catalog/routes.py:182](../../backend/app/catalog/routes.py#L182) `mpack_options_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/mpacks/products` | [backend/app/catalog/routes.py:189](../../backend/app/catalog/routes.py#L189) `mpack_products_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/chemicals/categories` | [backend/app/catalog/routes.py:195](../../backend/app/catalog/routes.py#L195) `chemical_categories_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/chemicals/options` | [backend/app/catalog/routes.py:204](../../backend/app/catalog/routes.py#L204) `chemical_options_v1` | `permission_required("products.view")` |
| `GET` | `/api/catalog/chemicals/products` | [backend/app/catalog/routes.py:211](../../backend/app/catalog/routes.py#L211) `chemical_products_v1` | `permission_required("products.view")` |
| `GET` | `/api/products` | [backend/app/catalog/routes.py:217](../../backend/app/catalog/routes.py#L217) `products` | `permission_required("products.view")` |
| `GET` | `/api/products/<product_id>` | [backend/app/catalog/routes.py:248](../../backend/app/catalog/routes.py#L248) `product_detail` | `permission_required("products.view")` |
| `POST` | `/api/products/<product_id>/price-preview` | [backend/app/catalog/routes.py:257](../../backend/app/catalog/routes.py#L257) `price_preview` | `permission_required("pricing.view")` |
| `GET` | `/api/companies` | [backend/app/companies/routes.py:44](../../backend/app/companies/routes.py#L44) `list_customer_companies` | `permission_required("companies.view")` |
| `GET` | `/api/companies/customer-companies` | [backend/app/companies/routes.py:44](../../backend/app/companies/routes.py#L44) `list_customer_companies` | `permission_required("companies.view")` |
| `GET` | `/api/companies/search` | [backend/app/companies/routes.py:52](../../backend/app/companies/routes.py#L52) `search_customer_companies` | `permission_required("companies.view")` |
| `GET` | `/api/companies/customer-companies/search` | [backend/app/companies/routes.py:52](../../backend/app/companies/routes.py#L52) `search_customer_companies` | `permission_required("companies.view")` |
| `POST` | `/api/companies/select` | [backend/app/companies/routes.py:60](../../backend/app/companies/routes.py#L60) `select_customer` | `permission_required("companies.view")` |
| `POST` | `/api/companies/select-customer` | [backend/app/companies/routes.py:60](../../backend/app/companies/routes.py#L60) `select_customer` | `permission_required("companies.view")` |
| `POST` | `/api/companies/clear-customer` | [backend/app/companies/routes.py:85](../../backend/app/companies/routes.py#L85) `clear_customer` | `permission_required("companies.view")` |
| `POST` | `/api/companies` | [backend/app/companies/routes.py:95](../../backend/app/companies/routes.py#L95) `create_customer_compat` | `permission_required("companies.create")` |
| `PATCH` | `/api/companies/<company_id>` | [backend/app/companies/routes.py:127](../../backend/app/companies/routes.py#L127) `update_customer_compat` | `permission_required("companies.update")` |
| `GET` | `/api/leads` | [backend/app/crm/routes.py:130](../../backend/app/crm/routes.py#L130) `list_leads` | `permission_required("crm.view")` |
| `POST` | `/api/leads` | [backend/app/crm/routes.py:174](../../backend/app/crm/routes.py#L174) `create_lead` | `permission_required("crm.manage")` |
| `PATCH` | `/api/leads/<lead_id>` | [backend/app/crm/routes.py:198](../../backend/app/crm/routes.py#L198) `update_lead` | `permission_required("crm.manage")` |
| `GET` | `/api/reminders` | [backend/app/crm/routes.py:224](../../backend/app/crm/routes.py#L224) `list_reminders` | `permission_required("reminders.view")` |
| `POST` | `/api/reminders` | [backend/app/crm/routes.py:235](../../backend/app/crm/routes.py#L235) `create_reminder` | `permission_required("reminders.manage")` |
| `PATCH` | `/api/reminders/<reminder_id>` | [backend/app/crm/routes.py:261](../../backend/app/crm/routes.py#L261) `update_reminder` | `permission_required("reminders.manage")` |
| `POST` | `/api/reminders/<reminder_id>/complete` | [backend/app/crm/routes.py:285](../../backend/app/crm/routes.py#L285) `complete_reminder` | `permission_required("reminders.manage")` |
| `GET` | `/api/customers/<customer_id>/assets` | [backend/app/customers/routes.py:36](../../backend/app/customers/routes.py#L36) `list_company_assets` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/customers/<customer_id>/assets` | [backend/app/customers/routes.py:63](../../backend/app/customers/routes.py#L63) `upload_company_asset` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/customers/<customer_id>/assets/<asset_id>/file` | [backend/app/customers/routes.py:106](../../backend/app/customers/routes.py#L106) `download_company_asset` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/customers/<customer_id>/assets/<asset_id>/thumbnail` | [backend/app/customers/routes.py:128](../../backend/app/customers/routes.py#L128) `download_company_asset_thumbnail` | `No function decorator; inspect global/callback guards` |
| `DELETE` | `/api/customers/<customer_id>/assets/<asset_id>` | [backend/app/customers/routes.py:146](../../backend/app/customers/routes.py#L146) `delete_company_asset` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/customers` | [backend/app/customers/routes.py:329](../../backend/app/customers/routes.py#L329) `list_customers` | `permission_required("customers.view")` |
| `POST` | `/api/customers` | [backend/app/customers/routes.py:370](../../backend/app/customers/routes.py#L370) `create_customer` | `permission_required("customers.create")` |
| `GET` | `/api/customers/<customer_id>` | [backend/app/customers/routes.py:431](../../backend/app/customers/routes.py#L431) `get_customer` | `permission_required("customers.view")` |
| `PATCH` | `/api/customers/<customer_id>` | [backend/app/customers/routes.py:453](../../backend/app/customers/routes.py#L453) `update_customer` | `permission_required("customers.update")` |
| `GET` | `/api/customers/<customer_id>/shipping-addresses` | [backend/app/customers/routes.py:527](../../backend/app/customers/routes.py#L527) `list_shipping_addresses` | `permission_required("customer.shipping_address.view")` |
| `POST` | `/api/customers/<customer_id>/shipping-addresses` | [backend/app/customers/routes.py:539](../../backend/app/customers/routes.py#L539) `create_shipping_address` | `permission_required("customer.shipping_address.create")` |
| `PATCH` | `/api/customers/<customer_id>/shipping-addresses/<address_id>` | [backend/app/customers/routes.py:564](../../backend/app/customers/routes.py#L564) `update_shipping_address` | `permission_required("customer.shipping_address.update")` |
| `DELETE` | `/api/customers/<customer_id>/shipping-addresses/<address_id>` | [backend/app/customers/routes.py:594](../../backend/app/customers/routes.py#L594) `deactivate_shipping_address` | `permission_required("customer.shipping_address.deactivate")` |
| `PATCH` | `/api/customers/<customer_id>/pricing` | [backend/app/customers/routes.py:618](../../backend/app/customers/routes.py#L618) `update_customer_pricing` | `permission_required("customer.pricing.update")` |
| `DELETE` | `/api/customers/<customer_id>` | [backend/app/customers/routes.py:637](../../backend/app/customers/routes.py#L637) `archive_customer` | `permission_required_any("customers.archive", "customers.delete")` |
| `POST` | `/api/customers/<customer_id>/restore` | [backend/app/customers/routes.py:669](../../backend/app/customers/routes.py#L669) `restore_customer` | `permission_required_any("customers.restore", "customers.update")` |
| `ROUTE` | `/api/device-approval/<token>` | [backend/app/devices/routes.py:120](../../backend/app/devices/routes.py#L120) `device_approval` | `No function decorator; inspect global/callback guards` |
| `ROUTE` | `/api/auth/login-approval/<token>` | [backend/app/devices/routes.py:120](../../backend/app/devices/routes.py#L120) `device_approval` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/bank-details` | [backend/app/finance/routes.py:568](../../backend/app/finance/routes.py#L568) `list_bank_details` | `login_required` |
| `GET` | `/api/bank-details/<user_id>` | [backend/app/finance/routes.py:595](../../backend/app/finance/routes.py#L595) `get_bank_details` | `login_required` |
| `PATCH` | `/api/bank-details/<user_id>` | [backend/app/finance/routes.py:614](../../backend/app/finance/routes.py#L614) `update_bank_details` | `login_required` |
| `GET` | `/api/payments` | [backend/app/finance/routes.py:640](../../backend/app/finance/routes.py#L640) `list_payments` | `login_required` |
| `GET` | `/api/payments/<payment_id>/proof` | [backend/app/finance/routes.py:679](../../backend/app/finance/routes.py#L679) `payment_proof` | `login_required` |
| `POST` | `/api/payments` | [backend/app/finance/routes.py:699](../../backend/app/finance/routes.py#L699) `create_payment` | `login_required` |
| `PATCH` | `/api/payments/<payment_id>` | [backend/app/finance/routes.py:765](../../backend/app/finance/routes.py#L765) `update_payment` | `login_required` |
| `POST` | `/api/payments/<payment_id>/submit` | [backend/app/finance/routes.py:840](../../backend/app/finance/routes.py#L840) `submit_payment` | `login_required` |
| `POST` | `/api/payments/<payment_id>/confirm` | [backend/app/finance/routes.py:864](../../backend/app/finance/routes.py#L864) `confirm_payment` | `login_required` |
| `POST` | `/api/payments/<payment_id>/reject` | [backend/app/finance/routes.py:904](../../backend/app/finance/routes.py#L904) `reject_payment` | `login_required` |
| `POST` | `/api/payments/<payment_id>/void` | [backend/app/finance/routes.py:926](../../backend/app/finance/routes.py#L926) `void_payment` | `login_required` |
| `DELETE` | `/api/payments/<payment_id>` | [backend/app/finance/routes.py:960](../../backend/app/finance/routes.py#L960) `delete_payment` | `login_required` |
| `GET` | `/api/incentives` | [backend/app/finance/routes.py:991](../../backend/app/finance/routes.py#L991) `list_incentives` | `login_required` |
| `GET` | `/api/customer-incentives` | [backend/app/finance/routes.py:1135](../../backend/app/finance/routes.py#L1135) `list_customer_incentives` | `login_required` |
| `GET` | `/api/customer-incentive-visibility` | [backend/app/finance/routes.py:1169](../../backend/app/finance/routes.py#L1169) `customer_incentive_visibility_for_actor` | `login_required` |
| `GET` | `/api/customer-incentives/<incentive_id>` | [backend/app/finance/routes.py:1184](../../backend/app/finance/routes.py#L1184) `get_customer_incentive` | `login_required` |
| `GET` | `/api/incentives/<incentive_id>` | [backend/app/finance/routes.py:1205](../../backend/app/finance/routes.py#L1205) `get_incentive` | `login_required` |
| `DELETE` | `/api/incentives/<incentive_id>` | [backend/app/finance/routes.py:1267](../../backend/app/finance/routes.py#L1267) `cancel_incentive` | `permission_required("incentives.delete")` |
| `POST` | `/api/incentives/<incentive_id>/pay` | [backend/app/finance/routes.py:1330](../../backend/app/finance/routes.py#L1330) `pay_incentive` | `login_required` |
| `POST` | `/api/incentives/<incentive_id>/confirm-payment` | [backend/app/finance/routes.py:1348](../../backend/app/finance/routes.py#L1348) `confirm_incentive_payment` | `login_required` |
| `GET` | `/api/credit-notes` | [backend/app/finance/routes.py:1386](../../backend/app/finance/routes.py#L1386) `list_credit_notes` | `permission_required_any("credit_notes.view", "credit_notes.manage")` |
| `POST` | `/api/credit-notes` | [backend/app/finance/routes.py:1409](../../backend/app/finance/routes.py#L1409) `create_credit_note` | `permission_required_any("credit_notes.create", "credit_notes.manage")` |
| `POST` | `/api/credit-notes/<credit_note_id>/void` | [backend/app/finance/routes.py:1496](../../backend/app/finance/routes.py#L1496) `void_credit_note` | `login_required` |
| `GET` | `/api/integrations/zoho/status` | [backend/app/integrations/routes.py:86](../../backend/app/integrations/routes.py#L86) `zoho_status` | `permission_required("settings.manage")` |
| `GET` | `/api/integrations/zoho/routing` | [backend/app/integrations/routes.py:103](../../backend/app/integrations/routes.py#L103) `zoho_routing` | `permission_required("settings.view")` |
| `POST` | `/api/integrations/zoho/routing` | [backend/app/integrations/routes.py:109](../../backend/app/integrations/routes.py#L109) `add_zoho_routing_recipient` | `permission_required("settings.manage")` |
| `PATCH` | `/api/integrations/zoho/routing` | [backend/app/integrations/routes.py:137](../../backend/app/integrations/routes.py#L137) `update_zoho_routing_recipient` | `permission_required("settings.manage")` |
| `DELETE` | `/api/integrations/zoho/routing` | [backend/app/integrations/routes.py:167](../../backend/app/integrations/routes.py#L167) `delete_zoho_routing_recipient` | `permission_required("settings.manage")` |
| `GET` | `/api/integrations/zoho/connect` | [backend/app/integrations/routes.py:185](../../backend/app/integrations/routes.py#L185) `zoho_connect` | `permission_required("settings.manage")` |
| `GET` | `/api/integrations/zoho/callback` | [backend/app/integrations/routes.py:237](../../backend/app/integrations/routes.py#L237) `zoho_callback` | `No function decorator; inspect global/callback guards` |
| `GET` | `/api/integrations/workdrive/connect` | [backend/app/integrations/routes.py:321](../../backend/app/integrations/routes.py#L321) `workdrive_connect` | `permission_required("settings.manage")` |
| `GET` | `/api/integrations` | [backend/app/integrations/routes.py:342](../../backend/app/integrations/routes.py#L342) `workdrive_callback` | `No function decorator; inspect global/callback guards` |
| `POST` | `/api/integrations/zoho/test` | [backend/app/integrations/routes.py:394](../../backend/app/integrations/routes.py#L394) `zoho_test` | `permission_required("settings.manage")` |
| `POST` | `/api/integrations/zoho/disconnect` | [backend/app/integrations/routes.py:424](../../backend/app/integrations/routes.py#L424) `zoho_disconnect` | `permission_required("settings.manage")` |
| `GET` | `/api/orders` | [backend/app/orders/routes.py:719](../../backend/app/orders/routes.py#L719) `list_orders` | `permission_required("orders.view")` |
| `GET` | `/api/order-confirmations` | [backend/app/orders/routes.py:748](../../backend/app/orders/routes.py#L748) `list_order_confirmations` | `permission_required("orders.view")` |
| `GET` | `/api/orders/<order_id>` | [backend/app/orders/routes.py:776](../../backend/app/orders/routes.py#L776) `get_order` | `permission_required("orders.view")` |
| `DELETE` | `/api/orders/<order_id>` | [backend/app/orders/routes.py:831](../../backend/app/orders/routes.py#L831) `delete_order` | `superadmin_required` |
| `POST` | `/api/orders/<order_id>/send-confirmation` | [backend/app/orders/routes.py:948](../../backend/app/orders/routes.py#L948) `send_order_confirmation` | `permission_required("orders.update")` |
| `GET` | `/api/orders/<order_id>/pdf` | [backend/app/orders/routes.py:980](../../backend/app/orders/routes.py#L980) `order_confirmation_pdf` | `permission_required("orders.view")` |
| `POST` | `/api/orders/<order_id>/resend-confirmation` | [backend/app/orders/routes.py:1002](../../backend/app/orders/routes.py#L1002) `resend_order_confirmation` | `permission_required("orders.update")` |
| `POST` | `/api/orders/<order_id>/send-status` | [backend/app/orders/routes.py:1034](../../backend/app/orders/routes.py#L1034) `send_order_status` | `permission_required("orders.update")` |
| `GET` | `/api/quotations/<quotation_id>/order-configuration` | [backend/app/orders/routes.py:1057](../../backend/app/orders/routes.py#L1057) `order_configuration` | `login_required` |
| `POST` | `/api/quotations/<quotation_id>/convert-to-order` | [backend/app/orders/routes.py:1073](../../backend/app/orders/routes.py#L1073) `convert_quotation` | `login_required` |
| `POST` | `/api/orders/<order_id>/materials-ready` | [backend/app/orders/routes.py:1256](../../backend/app/orders/routes.py#L1256) `mark_materials_ready` | `superadmin_required` |
| `POST` | `/api/orders/<order_id>/finalize` | [backend/app/orders/routes.py:1282](../../backend/app/orders/routes.py#L1282) `finalize_order` | `superadmin_required` |
| `PATCH` | `/api/orders/<order_id>` | [backend/app/orders/routes.py:1394](../../backend/app/orders/routes.py#L1394) `update_order` | `permission_required("orders.update")` |
| `GET` | `/api/orders/<order_id>/history` | [backend/app/orders/routes.py:1564](../../backend/app/orders/routes.py#L1564) `order_history` | `permission_required("orders.view")` |
| `GET` | `/api/orders/<order_id>/history/<version_id>/pdf` | [backend/app/orders/routes.py:1581](../../backend/app/orders/routes.py#L1581) `order_history_pdf` | `permission_required("orders.view")` |
| `POST` | `/api/orders/<order_id>/items` | [backend/app/orders/routes.py:1594](../../backend/app/orders/routes.py#L1594) `add_order_item` | `permission_required("orders.update")` |
| `PATCH` | `/api/orders/<order_id>/items/<item_id>` | [backend/app/orders/routes.py:1620](../../backend/app/orders/routes.py#L1620) `update_order_item` | `permission_required("orders.update")` |
| `DELETE` | `/api/orders/<order_id>/items/<item_id>` | [backend/app/orders/routes.py:1649](../../backend/app/orders/routes.py#L1649) `delete_order_item` | `permission_required("orders.update")` |
| `GET` | `/api/price-lists` | [backend/app/price_lists/routes.py:89](../../backend/app/price_lists/routes.py#L89) `get_price_lists` | `permission_required("price_list.view")` |
| `GET` | `/api/price-lists/<price_list_id>/document` | [backend/app/price_lists/routes.py:103](../../backend/app/price_lists/routes.py#L103) `price_list_document` | `permission_required("price_list.view")` |
| `PATCH` | `/api/price-lists/<price_list_id>` | [backend/app/price_lists/routes.py:117](../../backend/app/price_lists/routes.py#L117) `update_price_list` | `permission_required("price_list.manage")` |
| `POST` | `/api/price-lists/<price_list_id>/send` | [backend/app/price_lists/routes.py:134](../../backend/app/price_lists/routes.py#L134) `send_price_list` | `permission_required("price_list.send")` |
| `GET` | `/api/exchange-rates` | [backend/app/pricing/routes.py:78](../../backend/app/pricing/routes.py#L78) `exchange_rates` | `permission_required("pricing.view")` |
| `GET` | `/api/cart` | [backend/app/pricing/routes.py:91](../../backend/app/pricing/routes.py#L91) `get_cart` | `permission_required("cart.view")` |
| `POST` | `/api/cart/items` | [backend/app/pricing/routes.py:195](../../backend/app/pricing/routes.py#L195) `add_cart_item` | `permission_required("cart.manage")` |
| `PATCH` | `/api/cart/items/<item_id>` | [backend/app/pricing/routes.py:258](../../backend/app/pricing/routes.py#L258) `update_cart_item` | `permission_required("cart.manage")` |
| `DELETE` | `/api/cart/items/<item_id>` | [backend/app/pricing/routes.py:307](../../backend/app/pricing/routes.py#L307) `remove_cart_item` | `permission_required("cart.manage")` |
| `DELETE` | `/api/cart` | [backend/app/pricing/routes.py:321](../../backend/app/pricing/routes.py#L321) `clear_cart` | `permission_required("cart.manage")` |
| `GET` | `/api/quotations` | [backend/app/quotations/routes.py:164](../../backend/app/quotations/routes.py#L164) `list_quotations` | `permission_required("quotations.view")` |
| `POST` | `/api/quotations` | [backend/app/quotations/routes.py:254](../../backend/app/quotations/routes.py#L254) `create_quotation` | `permission_required("quotations.create")` |
| `POST` | `/api/quotations/preview` | [backend/app/quotations/routes.py:304](../../backend/app/quotations/routes.py#L304) `preview_quotation` | `permission_required("quotations.create")` |
| `GET` | `/api/quotations/<quotation_id>` | [backend/app/quotations/routes.py:331](../../backend/app/quotations/routes.py#L331) `get_quotation` | `permission_required("quotations.view")` |
| `PATCH` | `/api/quotations/<quotation_id>` | [backend/app/quotations/routes.py:344](../../backend/app/quotations/routes.py#L344) `update_quotation` | `permission_required("quotations.edit")` |
| `POST` | `/api/quotations/<quotation_id>/versions/<version_id>/workdrive/retry` | [backend/app/quotations/routes.py:392](../../backend/app/quotations/routes.py#L392) `retry_quotation_version_workdrive_archive` | `permission_required("quotations.edit")` |
| `GET` | `/api/quotations/<quotation_id>/history` | [backend/app/quotations/routes.py:428](../../backend/app/quotations/routes.py#L428) `quotation_history` | `permission_required("quotations.view")` |
| `GET` | `/api/quotations/<quotation_id>/history/<version_id>/pdf` | [backend/app/quotations/routes.py:445](../../backend/app/quotations/routes.py#L445) `quotation_history_pdf` | `permission_required("quotations.download")` |
| `GET` | `/api/quotations/<quotation_id>/pdf` | [backend/app/quotations/routes.py:459](../../backend/app/quotations/routes.py#L459) `quotation_pdf` | `permission_required("quotations.download")` |
| `POST` | `/api/quotations/<quotation_id>/send` | [backend/app/quotations/routes.py:481](../../backend/app/quotations/routes.py#L481) `send_quotation` | `permission_required("quotations.send")` |
| `GET` | `/api/quotations/<quotation_id>/communications` | [backend/app/quotations/routes.py:587](../../backend/app/quotations/routes.py#L587) `quotation_communications` | `permission_required("quotations.view")` |
| `DELETE` | `/api/quotations/<quotation_id>` | [backend/app/quotations/routes.py:604](../../backend/app/quotations/routes.py#L604) `delete_or_archive_quotation` | `permission_required_any("quotations.archive", "quotations.delete")` |
| `POST` | `/api/quotations/<quotation_id>/restore` | [backend/app/quotations/routes.py:644](../../backend/app/quotations/routes.py#L644) `restore_quotation` | `permission_required_any("quotations.restore", "quotations.edit")` |
| `POST` | `/api/quotations/<quotation_id>/whatsapp` | [backend/app/quotations/routes.py:660](../../backend/app/quotations/routes.py#L660) `send_quotation_whatsapp` | `permission_required("quotations.send")` |
| `GET` | `/api/dashboard` | [backend/app/reports/routes.py:129](../../backend/app/reports/routes.py#L129) `dashboard` | `permission_required("dashboard.view")` |
| `GET` | `/api/reports/summary` | [backend/app/reports/routes.py:169](../../backend/app/reports/routes.py#L169) `report_summary` | `permission_required("reports.view")` |
| `GET` | `/api/reports/quotations.csv` | [backend/app/reports/routes.py:190](../../backend/app/reports/routes.py#L190) `quotations_csv` | `permission_required("reports.view")` |
| `GET` | `/api/reports/detail/<report_name>` | [backend/app/reports/routes.py:207](../../backend/app/reports/routes.py#L207) `report_detail` | `permission_required("reports.view")` |
| `GET` | `/api/search` | [backend/app/reports/routes.py:332](../../backend/app/reports/routes.py#L332) `global_search` | `permission_required("dashboard.view")` |

## Appendix C ? Backend source dependency inventory

Physical lines include blanks/comments and differ from nonblank complexity measurements. Imports list direct internal dependencies, not an asserted acyclic call graph. Domain responsibilities are described in the inventory above.

| Module | Physical lines | Direct internal imports |
|---|---|---|
| [backend/app/__init__.py](../../backend/app/__init__.py) | 332 | `app.admin.routes`, `app.api.responses`, `app.api.system`, `app.auth.routes`, `app.auth.service`, `app.catalog.routes`, `app.communication.email`, `app.communication.security_outbox`, `app.communication.whatsapp`, `app.communication.zoho`, `app.companies.routes`, `app.config`, `app.crm.routes`, `app.customers.routes`, `app.devices.routes`, `app.devices.service`, `app.exchange_rates.provider`, `app.exchange_rates.service`, `app.extensions`, `app.finance.routes`, `app.finance.service`, `app.integrations.routes`, `app.middleware.access`, `app.middleware.client_ip`, `app.orders.routes`, `app.price_lists.routes`, `app.pricing.routes`, `app.quotations.integrity`, `app.quotations.routes`, `app.quotations.service`, `app.reports.routes`, `app.repositories.store`, `app.services.seed`, `app.services.workdrive` |
| [backend/app/account/__init__.py](../../backend/app/account/__init__.py) | 1 | No direct app import |
| [backend/app/account/photo.py](../../backend/app/account/photo.py) | 92 | `app.account.signature` |
| [backend/app/account/profile_sync.py](../../backend/app/account/profile_sync.py) | 83 | `app.account.photo`, `app.account.signature`, `app.repositories.store`, `app.services.workdrive` |
| [backend/app/account/signature.py](../../backend/app/account/signature.py) | 190 | No direct app import |
| [backend/app/admin/routes.py](../../backend/app/admin/routes.py) | 2910 | `app.account.photo`, `app.account.profile_sync`, `app.account.signature`, `app.admin.user_deletion`, `app.api.responses`, `app.auth.policy`, `app.catalog.service`, `app.communication.email`, `app.devices.service`, `app.finance.service`, `app.middleware.access`, `app.middleware.client_ip`, `app.repositories.store`, `app.services.audit`, `app.services.business_logic`, `app.services.workdrive` |
| [backend/app/admin/user_deletion.py](../../backend/app/admin/user_deletion.py) | 62 | `app.repositories.store` |
| [backend/app/api/responses.py](../../backend/app/api/responses.py) | 19 | `app.utils.serializers` |
| [backend/app/api/system.py](../../backend/app/api/system.py) | 536 | `app.account.photo`, `app.account.profile_sync`, `app.account.signature`, `app.api.responses`, `app.auth.policy`, `app.auth.schemas`, `app.auth.service`, `app.communication.email`, `app.customers.metadata`, `app.devices.service`, `app.middleware.access`, `app.repositories.store`, `app.services.audit` |
| [backend/app/auth/diagnostics.py](../../backend/app/auth/diagnostics.py) | 51 | No direct app import |
| [backend/app/auth/login_location.py](../../backend/app/auth/login_location.py) | 218 | `app.auth.diagnostics`, `app.middleware.client_ip`, `app.repositories.store` |
| [backend/app/auth/policy.py](../../backend/app/auth/policy.py) | 45 | No direct app import |
| [backend/app/auth/routes.py](../../backend/app/auth/routes.py) | 680 | `app.api.responses`, `app.auth.diagnostics`, `app.auth.login_location`, `app.auth.policy`, `app.auth.schemas`, `app.auth.service`, `app.communication.email`, `app.devices.service`, `app.extensions`, `app.middleware.access`, `app.middleware.client_ip`, `app.repositories.store`, `app.services.audit` |
| [backend/app/auth/schemas.py](../../backend/app/auth/schemas.py) | 58 | No direct app import |
| [backend/app/auth/service.py](../../backend/app/auth/service.py) | 182 | `app.auth.diagnostics`, `app.communication.email`, `app.repositories.store` |
| [backend/app/catalog/routes.py](../../backend/app/catalog/routes.py) | 337 | `app.api.responses`, `app.catalog.service`, `app.customers.countries`, `app.customers.metadata`, `app.middleware.access`, `app.pricing.engine`, `app.services.business_logic` |
| [backend/app/catalog/service.py](../../backend/app/catalog/service.py) | 49 | No direct app import |
| [backend/app/communication/email.py](../../backend/app/communication/email.py) | 404 | No direct app import |
| [backend/app/communication/security_outbox.py](../../backend/app/communication/security_outbox.py) | 93 | `app.repositories.store` |
| [backend/app/communication/whatsapp.py](../../backend/app/communication/whatsapp.py) | 39 | No direct app import |
| [backend/app/communication/zoho.py](../../backend/app/communication/zoho.py) | 1131 | `app.communication.email` |
| [backend/app/companies/routes.py](../../backend/app/companies/routes.py) | 145 | `app.api.responses`, `app.customers.codes`, `app.customers.metadata`, `app.middleware.access`, `app.services.audit` |
| [backend/app/config.py](../../backend/app/config.py) | 189 | No direct app import |
| [backend/app/crm/routes.py](../../backend/app/crm/routes.py) | 313 | `app.api.responses`, `app.middleware.access`, `app.repositories.store`, `app.services.audit` |
| [backend/app/customers/addresses.py](../../backend/app/customers/addresses.py) | 91 | No direct app import |
| [backend/app/customers/assets.py](../../backend/app/customers/assets.py) | 107 | `app.account.signature` |
| [backend/app/customers/codes.py](../../backend/app/customers/codes.py) | 29 | No direct app import |
| [backend/app/customers/countries.py](../../backend/app/customers/countries.py) | 54 | `app.services.data_paths` |
| [backend/app/customers/metadata.py](../../backend/app/customers/metadata.py) | 205 | `app.customers.countries`, `app.services.business_logic` |
| [backend/app/customers/routes.py](../../backend/app/customers/routes.py) | 680 | `app.api.responses`, `app.customers.addresses`, `app.customers.assets`, `app.customers.codes`, `app.customers.metadata`, `app.middleware.access`, `app.services.audit`, `app.services.business_logic`, `app.services.workdrive` |
| [backend/app/devices/__init__.py](../../backend/app/devices/__init__.py) | 1 | No direct app import |
| [backend/app/devices/geolocation.py](../../backend/app/devices/geolocation.py) | 86 | `app.middleware.client_ip` |
| [backend/app/devices/routes.py](../../backend/app/devices/routes.py) | 146 | `app.api.responses`, `app.devices.service`, `app.middleware.access`, `app.repositories.store`, `app.services.audit` |
| [backend/app/devices/service.py](../../backend/app/devices/service.py) | 684 | `app.api.responses`, `app.auth.login_location`, `app.communication.security_outbox`, `app.devices.geolocation`, `app.middleware.client_ip`, `app.repositories.store`, `app.services.audit` |
| [backend/app/exchange_rates/provider.py](../../backend/app/exchange_rates/provider.py) | 56 | No direct app import |
| [backend/app/exchange_rates/service.py](../../backend/app/exchange_rates/service.py) | 160 | `app.exchange_rates.provider`, `app.repositories.store` |
| [backend/app/extensions.py](../../backend/app/extensions.py) | 8 | No direct app import |
| [backend/app/finance/__init__.py](../../backend/app/finance/__init__.py) | 1 | No direct app import |
| [backend/app/finance/bank_details.py](../../backend/app/finance/bank_details.py) | 89 | `app.services.business_logic` |
| [backend/app/finance/routes.py](../../backend/app/finance/routes.py) | 1518 | `app.api.responses`, `app.finance.bank_details`, `app.finance.service`, `app.middleware.access`, `app.repositories.store`, `app.services.audit`, `app.services.business_logic` |
| [backend/app/finance/service.py](../../backend/app/finance/service.py) | 787 | `app.repositories.store`, `app.services.business_logic` |
| [backend/app/integrations/__init__.py](../../backend/app/integrations/__init__.py) | 1 | No direct app import |
| [backend/app/integrations/routes.py](../../backend/app/integrations/routes.py) | 427 | `app.api.responses`, `app.communication.email`, `app.communication.zoho`, `app.middleware.access`, `app.services.audit` |
| [backend/app/middleware/access.py](../../backend/app/middleware/access.py) | 354 | `app.api.responses`, `app.devices.service`, `app.services.business_logic` |
| [backend/app/middleware/client_ip.py](../../backend/app/middleware/client_ip.py) | 201 | No direct app import |
| [backend/app/models/schemas.py](../../backend/app/models/schemas.py) | 58 | No direct app import |
| [backend/app/orders/routes.py](../../backend/app/orders/routes.py) | 1662 | `app.api.responses`, `app.communication.email`, `app.customers.codes`, `app.finance.service`, `app.middleware.access`, `app.pricing.engine`, `app.pricing.routes`, `app.quotations.pdf`, `app.repositories.store`, `app.services.audit`, `app.services.business_logic`, `app.services.document_archive`, `app.services.version_signature` |
| [backend/app/price_lists/__init__.py](../../backend/app/price_lists/__init__.py) | 2 | No direct app import |
| [backend/app/price_lists/routes.py](../../backend/app/price_lists/routes.py) | 226 | `app.account.signature`, `app.api.responses`, `app.config`, `app.middleware.access`, `app.pricing.price_lists`, `app.repositories.store`, `app.services.audit` |
| [backend/app/pricing/engine.py](../../backend/app/pricing/engine.py) | 595 | `app.pricing.tax`, `app.services.business_logic` |
| [backend/app/pricing/price_lists.py](../../backend/app/pricing/price_lists.py) | 104 | `app.services.business_logic` |
| [backend/app/pricing/routes.py](../../backend/app/pricing/routes.py) | 331 | `app.api.responses`, `app.catalog.service`, `app.customers.addresses`, `app.customers.metadata`, `app.exchange_rates.service`, `app.middleware.access`, `app.pricing.engine`, `app.pricing.price_lists`, `app.services.audit`, `app.services.business_logic` |
| [backend/app/pricing/tax.py](../../backend/app/pricing/tax.py) | 41 | No direct app import |
| [backend/app/quotations/integrity.py](../../backend/app/quotations/integrity.py) | 210 | `app.repositories.store` |
| [backend/app/quotations/pdf.py](../../backend/app/quotations/pdf.py) | 417 | No direct app import |
| [backend/app/quotations/routes.py](../../backend/app/quotations/routes.py) | 680 | `app.api.responses`, `app.communication.email`, `app.middleware.access`, `app.pricing.engine`, `app.pricing.routes`, `app.quotations.integrity`, `app.quotations.pdf`, `app.repositories.store`, `app.services.audit`, `app.services.document_archive`, `app.services.version_signature` |
| [backend/app/quotations/service.py](../../backend/app/quotations/service.py) | 293 | `app.customers.addresses`, `app.customers.codes`, `app.pricing.engine`, `app.pricing.price_lists`, `app.repositories.store`, `app.services.business_logic` |
| [backend/app/reports/routes.py](../../backend/app/reports/routes.py) | 348 | `app.api.responses`, `app.exchange_rates.service`, `app.middleware.access` |
| [backend/app/repositories/store.py](../../backend/app/repositories/store.py) | 767 | No direct app import |
| [backend/app/services/audit.py](../../backend/app/services/audit.py) | 22 | `app.middleware.client_ip`, `app.repositories.store` |
| [backend/app/services/business_logic.py](../../backend/app/services/business_logic.py) | 658 | No direct app import |
| [backend/app/services/data_paths.py](../../backend/app/services/data_paths.py) | 41 | No direct app import |
| [backend/app/services/document_archive.py](../../backend/app/services/document_archive.py) | 140 | `app.services.workdrive` |
| [backend/app/services/seed.py](../../backend/app/services/seed.py) | 1274 | `app.customers.codes`, `app.repositories.store`, `app.services.business_logic`, `app.services.data_paths` |
| [backend/app/services/version_signature.py](../../backend/app/services/version_signature.py) | 35 | `app.account.signature`, `app.repositories.store` |
| [backend/app/services/workdrive.py](../../backend/app/services/workdrive.py) | 1183 | No direct app import |
| [backend/app/utils/serializers.py](../../backend/app/utils/serializers.py) | 25 | No direct app import |
