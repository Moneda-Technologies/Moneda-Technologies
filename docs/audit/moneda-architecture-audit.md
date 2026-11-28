# Moneda architecture, database and integration audit

28 November 2026. Evidence labels and checkout identity: [system overview](moneda-system-overview.md). Recommendation IDs resolve to the full impact/risk/dependency register in the [roadmap](moneda-improvement-roadmap.md).

## Architecture verdict

Keep Flask, PyMongo, Vite/TypeScript and ReportLab. The existing services, store protocol and pure pricing functions are suitable extraction seams. The problem is uneven boundaries: some services exist, but HTTP handlers still own authorization, data joins, state transitions, PDF generation, provider calls, repair logic and presentation projections. Incrementally move orchestration behind tested application-service interfaces; do not recalculate historical records during refactoring.

### Current findings

| ID | Evidence / location | Finding and proposed direction |
|---|---|---|
| B1 | **C:** `app/__init__.py:create_app`, `repositories/store.py:_indexes` | Startup writes beyond optional full seed: catalogue sync, commercial units, user/customer schema, assignments, payment states, quotation links; index setup also updates incentives and drops obsolete indexes. Run versioned, checkpointed migrations as an explicit operator job with dry-run, duplicate report and rollback plan; keep web startup to configuration/connectivity/readiness checks |
| B2 | **V/C:** `admin/routes.py`, `orders/routes.py`, `finance/routes.py` | These are the largest backend handlers (roughly 2.7k/1.5k/1.4k nonblank lines). Extract access/user/pricing/incentive admin services, order lifecycle, payment commands and document orchestration; preserve existing routes/envelopes initially |
| B3 | **C:** `orders/routes.py:finalize_order`, finance/service, quotations routes | Unique indexes and idempotency already exist. Multi-document lifecycle writes still use sequential writes, process locks and compensating deletion. Use a transaction/unit-of-work for internal state + durable outbox; external Mail/WorkDrive runs after commit. Add revision-based optimistic concurrency for edits |
| B4 | **C:** schemas vs manual route parsing | Pydantic is partial; ad-hoc `int`, `float`, `str` conversions and response extras remain. Introduce request/response models per command, finite numeric checks, bounded strings/arrays, strict enum parsing and uniform field errors. Version compatible API changes |
| B5 | **C:** state/router/main/client | Route metadata, customer-optional lists, URL aliases and UI permissions are repeated. Shared mutable state retains `company/customerCompany/customer` aliases; imports pull most pages eagerly. Introduce a route manifest, page disposal contract and typed canonical customer context; use adapters for legacy names |
| B6 | **C:** stores and route queries | Generic store API encourages arbitrary projections/queries and lacks read-field selection. Add typed repositories for business aggregates, query projections and explicit scope parameters; keep MemoryStore parity tests and Mongo integration tests |
| B7 | **C:** config/requirements/Docker/workflow | Config has a development signing-key fallback, many independently parsed flags and no broad immutable dependency lock for Python. Enforce production invariant validation, separate settings groups, reproducible constraints/images and generated secret-name documentation; no secrets in examples |
| B8 | **C:** dual registration; `/openapi.json` | All blueprints register twice for legacy compatibility. Route enumeration is not a full typed OpenAPI contract. Publish schemas/errors/permissions/idempotency contracts; measure legacy usage before deprecation |
| B9 | **C:** archive/profile/recipient services | Some apparently read-only status/configuration helpers may migrate legacy state. Example: `_stored_refresh_token` encrypts legacy plaintext; `CustomerRecipientRegistry._load_or_migrate` inserts routing rows. Move migration to explicit jobs; distinguish probe, preview, reconciliation and send APIs |
| B10 | **C:** cyclic imports and legacy exports | Router imports detail factories; page/shell helpers and API/state have cross-module dependencies. No proven runtime circular-import failure or verified dead-code list was established. Build import graph/static cycle check; trace exports/callers before removal. Type-only imports should be explicit |

### Proposed logical structure

```text
backend/app/
  http/{auth,customers,pricing,quotations,orders,finance,admin}/  # blueprint + DTO mapping
  application/                                              # commands, scope, UoW, orchestration
  domain/{pricing,orders,payments,incentives}/                 # pure rules and transition checks
  repositories/                                             # typed Mongo queries/projections
  integrations/{zoho_mail,workdrive,fx}/                       # ports/adapters, safe diagnostics
  jobs/                                                     # outbox handlers/reconciliation
  migrations/                                               # explicit versioned steps
  platform/                                                 # configuration, logging, security
```

This is a destination structure, not a mass file move. First extract a narrow service with characterization tests, keep its old imports as adapters, and move callers one command at a time. Prefer one repository transaction boundary per business command. Keep the active decimal pricing engine intact.

## Database assessment

No MongoDB connection or document scan occurred in this audit. The [27 November data assessment](../security/moneda-production-data-dependencies.md) recorded 55 collections in external Atlas `moneda`, a replica set and an `atlasAdmin` principal. That is **D**, not a refreshed inventory. A collection's presence or zero estimated count does not establish whether it is obsolete. Current code also references collections absent from that snapshot (`price_list_definitions`, `price_list_email_logs`, `location_geocode_limits`); treat these as optional/new code paths requiring reconciliation, not lost data.

### Relationships

```mermaid
erDiagram
  roles ||--o{ users : role_id
  users ||--o{ users : manager_id
  users }o--o{ customers : assigned_user_ids
  users ||--o{ devices : user_id
  devices ||--o{ login_events : device_id
  customers ||--o{ carts : customer_id
  carts ||--o{ cart_items : cart_id
  products ||--o{ cart_items : product_id
  customers ||--o{ quotations : customer_id
  quotations ||--o{ quotation_versions : quotation_id
  quotations ||--o| orders : quotation_id
  orders ||--o| order_confirmations : source_order_id
  orders ||--o{ payments : order_id_or_oc_id
  order_confirmations ||--o| incentives : order_id
  incentives ||--o{ incentive_allocations : incentive_id
  order_confirmations ||--o{ credit_notes : order_id
  customers ||--o{ company_assets : customer_id
```

This is a logical code model, not proof every production row obeys cardinalities. Payments can link working/final/legacy order identities, so a migration must resolve actual storage collection and source linkage before imposing a foreign-key interpretation.

### Inconsistent fields and canonicalization plan (B4/B6)

| Concept | Current representations | Safe recommendation |
|---|---|---|
| Customer owner | `customer_id`, `customer_company_id`, `company_id`; companies can represent legacy selectable records or issuer | Canonical `customer_id`; distinct `issuer_id`/issuer snapshot. Maintain read adapters and compare conflicting nonempty aliases before backfill |
| Customer name | `name`, `company_name`, nested snapshots | Canonical business display field; preserve literal historic snapshot display names |
| Actor/ownership | `user_id`, `created_by_user_id`, `prepared_by_user_id`, `salesperson_id`, `owner_user_id` | Keep creator, preparer and commercial owner distinct. Do not mechanically replace all with one user ID |
| Assignment | `customers.assigned_user_ids` and creator; legacy user customer/company arrays | One authoritative relationship, with explicit creator-access policy and team scope; reconcile aliases only from proven IDs |
| Account/client type | `WHOLESALER/DEALER/CUSTOMER`, `DISTRIBUTOR/DEALER`, pricing overrides | Document business mapping in one module; shipping/customer override precedence requires approval-backed examples |
| Payment value/link | `amount`, `payment_amount`; `order_id`, `oc_id`; confirmed vs legacy paid | Canonical receipt amount/link plus explicit source type. Preserve current confirmed-only rollup and audit history |
| Lifecycle | title-case `status`, uppercase `order_status`, `lifecycle_state`, `record_type`, `order_kind`, lock flags | Canonical domain enums plus display labels and derived locks, migrated with transition validation |
| Money/FX | Decimal calculation; float serialization/storage; `eur_totals`, `final_totals`, `totals`, `final_quote`, multiple rate timestamps | Versioned money contract/Decimal128 or integer minor units where suitable, with explicit sheet precision and FX metadata; reconcile before any conversion |
| Incentive scope | `user_id/recipient_user_id`, `role/recipient_role`, percentage/rate, configuration keys | Separate rule identity from recipient/snapshot; preserve scope-specific allocation and ceilings |
| Assets | local path plus WorkDrive IDs and sync flags | Track local existence/hash, remote verification time/hash, source authority and recovery status independently |

### Indexes and query efficiency

**C:** `store.py:_indexes` already creates unique email/username/customer code, user+customer cart, quote number, idempotency, quotation→order, source-order→confirmation, order→incentive/document and WorkDrive-version keys; TTL indexes cover OTP/signup/OAuth/device approval/login events/geocode cache/security outbox. Do not recommend adding these as though missing.

Index initialization is also a migration engine: it detects duplicate quotation orders, drops exact old index shapes, rewrites incentive configuration keys/statuses and fills rule kind. This should be separated from ordinary runtime credentials (B1). Sparse compound unique indexes need representative missing/null/legacy-key tests; `sparse=True` does not mean every partially populated record is excluded. MemoryStore cannot prove Mongo index behavior.

**P:** cart-item user/customer lookups, scoped order lists, order-version/history lookups, lead/search filters and incentive allocation joins may need additional compound indexes. First capture query shapes and `explain("executionStats")` against an isolated realistic dataset. Do not blindly create every possible index; compare scanned/returned ratios and write/storage cost. Existing skip/count pagination is reasonable at small scale but needs cursor alternatives for large histories.

### Integrity, validation and deletion

- **C:** Mongo has no foreign keys here. Application helpers enforce many references, but not every mutation is one transaction. Require integrity scans for customer/user/device/cart/quote/order/payment/incentive/version relationships and conflicting aliases, grouped by business severity.
- **V:** Admin privilege promotion is reproduced locally; see security A2. Custom roles and Superadmin bypass differ across decorators and frontend fallbacks; capability/scope contracts need one policy matrix.
- **C:** user deletion uses a Mongo transaction with no unsafe fallback and preserves historical creators/documents. It removes many linked records and assignment memberships. It does not establish physical upload/WorkDrive erasure or all optional/new collection coverage. Retention/payout/bank/legal obligations need an approved lifecycle policy; stale user IDs in history are not automatically orphan defects.
- **C:** customer archive/delete, quotation archive/restore, order and payment deletion have distinct financial/history gates. Preserve them; a generic soft-delete filter would be unsafe.
- **U:** no deployed Mongo collection validators, live index inventory, alias conflict counts, duplicate counts, document-size distribution or referential scan results were independently verified here. Introduce schema versions, validators initially in warning mode after audit, and additive resumable migrations.
- **D/U:** backups are not demonstrated by Atlas hosting or a local reset backup. Obtain actual policy/recovery points, encrypted uploads/config recovery bundle, and an isolated restore with PDF/signature/reference checks before host retirement.

## Business workflow audit

| Transition | Current code behavior | Gap/recommendation and preserved rule |
|---|---|---|
| Customer→calculator | Server session/customer guards and authoritative effective price list | Remove duplicate context sources incrementally; preserve separate user+customer carts and explicit switch warning |
| Calculation→cart | Decimal engine, family validation, trusted server preview | Characterize rounding/discount/pack/bar cases; reject nonfinite numeric values; no frontend-authoritative totals |
| Cart→quotation | Saved EUR snapshot reuse; `_build(persist=False)` can still create cart/backfill cart IDs | A preview should have documented mutation semantics; aim for pure preview after explicit migration, preserving saved EUR commercial amounts |
| Quotation→working order | Unique quotation link, idempotency lookup, commercial snapshots | Binding a replay key must verify original quotation and payload fingerprint; cross-quote reuse currently requires a targeted test. Use transaction for link+snapshot+audit |
| Working order edit | Recalculate lines server-side and version edits | Add revision precondition/409 on stale edit; protect historical source snapshots |
| Payment→order readiness | Confirmed-only payment rollup, Superadmin confirmation, void/reject/delete paths | Sequential payment/order/quote updates can diverge after partial failure. Commit together, then dispatch notifications |
| Working→final confirmation | Superadmin only; Advance requires PAID; other terms require materials ready; source-order unique index | Process lock is not cross-worker atomicity. Final insert + incentives + documents + source-state updates need UoW/recoverable job state. Existing compensation is not an atomic transaction |
| Final→document/archive | Binary version and signature snapshots; canonical order document; WorkDrive best effort | Preserve saved bytes; separate financial success, document-ready and remote-archive-ready; retry from durable state |
| Final→incentives | Historical allocation/category/config snapshots and manager/customer splits | Show eligibility/configuration blockers before finalization; prevent duplicate payouts and race conditions across workers; do not recalculate historic payouts from new rates |
| Credit note→adjustments | Immutable credit/adjustment behavior and protected paid state | Verify concurrent ceiling/credit/payout interactions on real replica set; review/audit reversal reason |
| Communications | Explicit quotation/order send and central routing | Preserve sender/To/CC/BCC/Reply-To exactly; distinguish provider acceptance from delivery; retry needs deduplication/reconciliation |
| Reports/export | Shared customer/quotation scoping helpers and Python-side aggregations | Complete authorized data, common status/currency definitions and safe CSV output; current caps can silently truncate |

Automation opportunities: shared address/recipient defaults, reusable customer context, preflight incentive blockers, durable archive retry, notification review queues and reconciliation reports. Approval gates, GPS consent and finalization are not candidates for silent automation.

## Zoho Mail, WorkDrive and other integrations

Additional dependency observation (**C**, B7): `_parse_product_upload` advertises and attempts XLSX import through `openpyxl`, but `backend/requirements.txt` does not declare that package. A clean image has no explicit installation guarantee for this feature; local availability would not establish image availability. Declare the dependency if XLSX support is retained, and validate a real synthetic workbook in the release image. Bound worksheet rows/cells/decompressed input before materializing `list(sheet.values)`.

**C — existing safeguards:** Mail OAuth uses PKCE/state/transaction data, bounded HTTP timeouts, encrypted refresh tokens, an in-process access-token cache/lock, account lookup, sender identities and diagnostic IDs. Tokens stay server-side. Purpose identities distinguish OTP/quotation/order/general senders; `CustomerRecipientRegistry` owns CC/BCC including configured operations routing. WorkDrive has independent grant storage, folder/version mapping and user/company destinations. Do not replace this with generic SMTP assumptions.

**Critical key dependency:** `Config.INTEGRATION_ENCRYPTION_KEY` falls back to `SECRET_KEY`. `_CredentialCipher` derives a Fernet key using SHA-256 of a versioned prefix + the supplied secret. Both Mail and WorkDrive encrypted refresh tokens depend on the effective old key. Dated evidence confirms decryption with the signing secret then; it does not prove the providers still accept the grants. Signing-key rotation without token migration breaks refresh.

Safe future migration: inventory encrypted and legacy fields; preserve encrypted backup and old key under independent custody; introduce dedicated versioned encryption key/key ID and old-key read/new-key write; migrate token and any pending encrypted PKCE data in a resumable controlled job; verify both grants and intended identities with approved non-sending checks; reauthorize potentially exposed grants separately; invalidate sessions deliberately; remove old-key support only after count/recovery acceptance. Do not rotate anything during this audit. Rollback must restore the matching ciphertext/key pair; never log plaintext tokens.

**Gaps (B9/D2/E3):** token refresh locks are per process; durable business-email delivery is incomplete compared with security outbox; provider acceptance is not delivered/read; remote archive status is not remote-object integrity; redaction of provider message/body and PII needs systematic review. Retry only safe operations or operations with provider/message identity reconciliation. Do not blindly retry uncertain email submissions.

Frankfurter/ECB: cached EUR/USD/INR rates and marked stored fallback are implemented. The active provider is directly constructed; the presence of generic provider/API-key settings does not establish that the active adapter consumes them. Define maximum acceptable fallback age and multi-worker refresh coordination without changing approved commercial policy. WhatsApp normal runtime is disabled; retain mock/compatibility behavior until a separately approved integration project.


## Appendix ? Collection inventory and source dependencies

All 55 names/counts below are **D: 27 November estimated-document snapshot**, not current counts. Structures/relations are code-derived and not full production schema profiling. Optional/dynamic collection paths may not appear in literal-call extraction. Historical-only `repair_backups` must not be deleted because current runtime imports omit it.

| Collection | Dated estimated documents | Purpose / logical structure | Principal source consumers |
|---|---|---|---|
| `app_settings` | 1 | Brand, issuer, currencies and shared business policy | `backend/app/admin/routes.py`, `backend/app/api/system.py`, `backend/app/catalog/routes.py` |
| `audit_logs` | 891 | Actor/entity/action history | `backend/app/admin/routes.py`, `backend/app/quotations/integrity.py`, `backend/app/services/audit.py` |
| `blanket_bars` | 6 | Bar pricing/options | `backend/app/admin/routes.py`, `backend/app/catalog/routes.py`, `backend/app/pricing/engine.py` |
| `blanket_categories` | 7 | Blanket family metadata | `backend/app/admin/routes.py`, `backend/app/catalog/routes.py`, `backend/app/services/seed.py` |
| `cart_items` | 7 | Configured product lines and EUR snapshots | `backend/app/pricing/routes.py`, `backend/app/quotations/routes.py`, `backend/app/quotations/service.py` |
| `carts` | 10 | User/customer cart ownership | `backend/app/pricing/routes.py`, `backend/app/quotations/service.py` |
| `catalog_options` | 3 | Shared calculator options | `backend/app/catalog/routes.py`, `backend/app/services/seed.py` |
| `categories` | 3 | Calculator families | `backend/app/admin/routes.py`, `backend/app/catalog/routes.py`, `backend/app/services/seed.py` |
| `chemical_categories` | 4 | Chemical metadata | `backend/app/catalog/routes.py` |
| `communication_logs` | 63 | Quotation communication events | `backend/app/quotations/routes.py` |
| `companies` | 1 | Issuer and legacy company bridge | `backend/app/crm/routes.py`, `backend/app/middleware/access.py`, `backend/app/orders/routes.py` |
| `company_assets` | 2 | Customer asset file/remote metadata | `backend/app/customers/assets.py`, `backend/app/customers/routes.py`, `backend/app/services/workdrive.py` |
| `credit_notes` | 0 | Immutable financial credits/void state | `backend/app/finance/routes.py`, `backend/app/orders/routes.py` |
| `customers` | 5 | Canonical customer businesses, addresses, assignments and commercial defaults | `backend/app/admin/routes.py`, `backend/app/api/system.py`, `backend/app/companies/routes.py` |
| `devices` | 25 | Device token hashes, status, activity/history | `backend/app/admin/routes.py`, `backend/app/auth/login_location.py`, `backend/app/devices/routes.py` |
| `email_logs` | 74 | Provider submission diagnostic/status history | `backend/app/admin/routes.py`, `backend/app/auth/service.py`, `backend/app/finance/routes.py` |
| `email_routing_recipients` | 4 | Enabled/disabled CC/BCC policy | `backend/app/communication/email.py` |
| `exchange_rates` | 2 | EUR reference rates, provider dates/fallback metadata | `backend/app/exchange_rates/service.py`, `backend/app/services/seed.py` |
| `incentive_adjustments` | 0 | Credit/financial adjustment references | `backend/app/finance/routes.py` |
| `incentive_allocations` | 4 | Recipient allocation snapshots/payout state | `backend/app/finance/routes.py`, `backend/app/finance/service.py` |
| `incentive_configurations` | 6 | Individual scoped overrides/status | `backend/app/admin/routes.py`, `backend/app/services/business_logic.py`, `backend/app/services/seed.py` |
| `incentive_rules` | 36 | Default/maximum scoped rules | `backend/app/admin/routes.py`, `backend/app/services/business_logic.py`, `backend/app/services/seed.py` |
| `incentives` | 2 | Order-level historical commission snapshots | `backend/app/finance/routes.py`, `backend/app/finance/service.py`, `backend/app/orders/routes.py` |
| `integrations` | 2 | Encrypted Mail/WorkDrive grants and account metadata | `backend/app/admin/routes.py`, `backend/app/communication/zoho.py`, `backend/app/services/workdrive.py` |
| `leads` | 9 | Customer/owner pipeline records | `backend/app/crm/routes.py`, `backend/app/orders/routes.py`, `backend/app/quotations/routes.py` |
| `location_geocode_cache` | 0 | Expiring address lookup cache | `backend/app/auth/login_location.py` |
| `login_approvals` | 0 | Expiring approval bearer hashes | `backend/app/devices/routes.py`, `backend/app/devices/service.py` |
| `login_events` | 2 | Reported GPS/consent/IP evidence and expiry | `backend/app/admin/routes.py`, `backend/app/auth/login_location.py`, `backend/app/devices/routes.py` |
| `machines` | 62 | Machine selection catalogue | `backend/app/catalog/routes.py`, `backend/app/pricing/routes.py`, `backend/app/quotations/service.py` |
| `mpack_types` | 1 | Underpacking type metadata | `backend/app/catalog/routes.py`, `backend/app/services/seed.py` |
| `notifications` | 81 | User security/business inbox | `backend/app/api/system.py`, `backend/app/auth/routes.py`, `backend/app/devices/service.py` |
| `oauth_states` | 0 | PKCE/transaction/state records and expiry | `backend/app/communication/zoho.py` |
| `order_confirmations` | 0 | Final locked source-order snapshots | `backend/app/finance/routes.py`, `backend/app/finance/service.py`, `backend/app/orders/routes.py` |
| `order_documents` | 2 | Canonical saved order PDFs | `backend/app/orders/routes.py` |
| `order_versions` | 5 | Order revision PDFs and signatures | `backend/app/orders/routes.py` |
| `orders` | 4 | Editable working orders and legacy final records | `backend/app/crm/routes.py`, `backend/app/finance/routes.py`, `backend/app/finance/service.py` |
| `otp_challenges` | 0 | Hashed codes, attempts, purposes and expiry | `backend/app/api/system.py`, `backend/app/auth/routes.py`, `backend/app/auth/service.py` |
| `payments` | 0 | Receipt review, proof, confirmation, void/deletion state | `backend/app/finance/routes.py`, `backend/app/finance/service.py`, `backend/app/orders/routes.py` |
| `pending_signups` | 0 | Temporary signup verification state | `backend/app/auth/routes.py` |
| `permissions` | 91 | Capability definitions | `backend/app/admin/routes.py`, `backend/app/services/seed.py` |
| `price_history` | 4 | Pricing change history | `backend/app/admin/routes.py`, `backend/app/services/seed.py` |
| `pricing_configurations` | 1 | Client/account pricing policy | `backend/app/admin/routes.py`, `backend/app/catalog/routes.py`, `backend/app/pricing/routes.py` |
| `products` | 41 | Canonical family products and pricing/configuration | `backend/app/__init__.py`, `backend/app/admin/routes.py`, `backend/app/catalog/service.py` |
| `quotation_counters` | 7 | Atomic numbering sequences | `backend/app/orders/routes.py` |
| `quotation_versions` | 8 | Immutable revision PDFs, diffs and signatures | `backend/app/admin/routes.py`, `backend/app/quotations/routes.py` |
| `quotations` | 8 | Commercial documents/customer/actor/FX snapshots | `backend/app/admin/routes.py`, `backend/app/crm/routes.py`, `backend/app/finance/service.py` |
| `reminders` | 9 | Assigned recurring follow-ups | `backend/app/crm/routes.py`, `backend/app/orders/routes.py`, `backend/app/quotations/routes.py` |
| `repair_backups` | 1 | Targeted repair state, not full backup | Operational/history path; inspect repair/manage scripts and dated evidence |
| `roles` | 4 | Capability bundles | `backend/app/admin/routes.py`, `backend/app/middleware/access.py`, `backend/app/services/seed.py` |
| `security_email_outbox` | 1 | Durable expiring login-alert jobs | `backend/app/communication/security_outbox.py` |
| `system_migrations` | 8 | Applied schema/business migration markers | `backend/app/services/seed.py` |
| `user_bank_details` | 0 | Sensitive staff bank records | `backend/app/finance/routes.py` |
| `users` | 4 | Accounts, credential hashes, role/manager references, profile metadata | `backend/app/account/profile_sync.py`, `backend/app/admin/routes.py`, `backend/app/api/system.py` |
| `whatsapp_logs` | 2 | Mock/compatibility messaging history | `backend/app/quotations/routes.py` |
| `workdrive_document_versions` | 9 | Local/remote version identity mappings | `backend/app/admin/routes.py`, `backend/app/services/workdrive.py` |

Additional code-referenced collections absent from that snapshot:

- `location_geocode_limits`: Geocoding rate state; `backend/app/auth/login_location.py`.
- `price_list_definitions`: Official account price-list document metadata; `backend/app/price_lists/routes.py`, `backend/app/pricing/price_lists.py`.
- `price_list_email_logs`: Price-list sharing events; `backend/app/price_lists/routes.py`.
