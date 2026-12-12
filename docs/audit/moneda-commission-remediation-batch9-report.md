# Moneda commission Batch 9: startup sequencing and failure safety

Date: 2026-12-11 (Asia/Calcutta). Existing main, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. Changes uncommitted.

## Outcome and scope

Startup is **not globally atomic**. Batch 4A receipt repair retains its complete
preflight and transaction. Startup quotation reconciliation now has complete
preflight, in-transaction revalidation and atomic apply. Its early preflight runs
before receipt repair, so an already-malformed quotation batch cannot cause a
receipt repair to commit before a predictable quotation validation failure.

Independent successful operations remain committed if a later operation fails.
Startup aborts on every required failure; the application is not returned and
dependent financial endpoints cannot serve from that failed factory invocation.
Optional login-alert worker initialization now runs last and its failure is
observable without blocking unrelated functionality. No global rollback claim
or release approval is made.

Read Batch 3, 4A, 5, 6, 7, 8 and lifecycle/ledger/settlement reports and inspected
startup, seed/schema/catalog, store/index initialization, assignment repair,
quotation reconciliation, device migration, service construction and workers.
The actual Batch 5 report filename omits the extra `remediation-` in the prompt.

## Complete startup inventory

Order below follows the final factory. All required failures stop later steps;
earlier independent writes can remain. "Idempotent" distinguishes business-state
convergence from strict absence of timestamp writes. No source-owned catalogue,
incentive configuration, permission or device policy was rewritten in this batch.

| Operation/call site | Dependencies / data affected / mutability | Validation, idempotency, atomicity and failure/recovery |
| --- | --- | --- |
| Config and filesystem preparation, `create_app` | Config, logging filter, proxy/CORS; creates PDF/upload directories | Required; no DB financial writes. EMAIL_PROVIDER validation moved before store creation, preventing a known invalid-provider failure after repairs. Filesystem/config errors abort. Correct config/permissions and restart. |
| `build_store` / Mongo connect and `_initialize_indexes_with_retry` | Mongo ping; indexes across users, roles/customer/catalog, quotations/orders/OCs, payment/incentive/config/ledger, device/session, audit/cache/outboxes and supporting collections | Required; MemoryStore in isolated testing. Index DDL and data preparation are independent, not one transaction. Transient bounded retries; nontransient/duplicate failures abort. Existing indexes/metadata may remain. Inspect exact reported index stage and original evidence before retry; no financial command replay. |
| Index preparation substep: orders quotation identity | Duplicate quotation association aggregate preflight; drops legacy nonunique index and creates unique order quotation link | Duplicate check precedes that index replacement; earlier index operations remain if it fails. No duplicate order deletion/repair. Replacement failure may leave prior DDL state; needs approved index review, not automatic data guessing. |
| Index preparation substep: incentive configurations | Reads existing configurations, derives missing configuration_key/status, writes rows, drops exact legacy uniqueness shapes, creates replacement indexes | IDs/rates preserved; key collision suffixes retain records. No complete transactional preflight for this whole pipeline; metadata writes can precede later failure. Repeated execution rewrites metadata; not strict no-write idempotency. Unchanged in Batch 9; do not claim atomic financial-configuration migration. |
| Index preparation substep: incentive rule identity | Duplicate scope preflight before legacy-index replacement; missing rule_kind default metadata, replacement rule index; allocation/ledger indexes | Duplicate check precedes this local replacement, but earlier configuration/DDL writes remain. Rule-kind/index mutation not one transaction. No rate repair. Unchanged; requires isolated real-Mongo validation before changing/releasing this pipeline. |
| TTL indexes | Auth/signup/OTP/OAuth/session/login-location/cache/security-email retention | Server TTL deletion is asynchronous and independent of factory success. No commission ledger/settlement repair or delivery occurs. No TTL policy changed. |
| Redis ping / limiter initialization | Configured rate-limit backend; no application Mongo financial mutation | Required when Redis configured; errors abort before seed/repairs. memory:// never probes Redis. Redis connectivity is not Mongo transaction readiness. |
| `seed` when AUTO_SEED or TESTING | Roles/permissions/system_migrations; user hierarchy/incentive configuration; pricing_configurations; categories/products/blanket bars/categories/machines; exchange_rates legacy demo rows; mpack_types/chemical_categories/catalog_options; app_settings; demo companies/users/customers when enabled | Source file reads and per-record checks, migration markers and deterministic IDs. Can insert/update/delete independently, reset source-owned catalogue/settings or clear legacy demo state. Not whole-batch preflight/atomic, and timestamp updates can recur. Existing seed behavior retained; inspect/review partial bootstrap rather than assuming rollback or running financial commands. Opt-in remains opt-in. |
| `ensure_business_logic_schema` every boot | users manager links, customers client/account types; roles/permissions/system_migrations, incentive_rules/config defaults, pricing_configurations | Existing migration guards and role-policy merges; preserved configured-value merge policy. Multiple independent writes, no complete transaction/preflight; updated_at can change on repeat. Failure aborts, earlier bootstrap writes remain. No rates/defaults/policies changed by Batch 9. |
| `sync_blanket_catalog` | products canonical blanket definitions and legacy deactivation | Source-owned convergence, independent row writes, not whole-batch atomic; repeated upserts/timestamps. Required because catalogue/pricing depends on it. Review source data and rerun safe bootstrap after failure. |
| `sync_underpacking_catalog` | products legacy deactivation/canonical inserts/updates, mpack_types, catalog_options | Same independent source-owned reconciliation; partial catalogue changes can remain on failure. Required; not silently skipped. No financial snapshots recalculated. |
| `sync_machine_catalog` | machines, product configuration links | Canonical machine reads and independent updates/inserts. Convergent metadata, not strict no-write or transactional. Required; partial state remains on failure. |
| `sync_commercial_units` | products commercial_unit | Guarded changes based on supported existing categories; independent updates. Repeat converges. No whole-batch transaction. Required before pricing routes. |
| `repair_customer_assignments` | customers.assigned_user_ids from explicit user customer arrays/creator records | Reads users/customers, preserves current members, adds proven associations. Repeat converges, but bounded reads/row updates are not batch-atomic. Required because scopes depend on it; failure aborts. No guessing names/emails. |
| New `quotation_preflight` | Reads quotations/orders via existing integrity helper and captures proposed updates/audits only | Required; before receipt repair. Entire bounded input/history validated, truncation rejected. No writes/locks/side effects. Malformed or missing identity/history evidence fails unchanged. |
| Batch 4A `repair_payment_states` | payments, orders, final order_confirmations, legacy quotation rollup mirrors; source revision locks | Required. Complete read-only preflight, empty no-op without session, transactional revalidation, then sorted source locks/apply. Validation makes zero writes. Apply errors abort entire local repair via existing atomic helper. Repeat completed repair writes nothing. Ambiguous invoice/receipt/currency/relationship evidence is not invented or skipped. |
| New `repair_startup_conversions` | quotations status/history/working conversion references, audit_logs, soft-deleted orders' active quotation links | Required. Reuses existing reconciliation rules through read-only capture, revalidates whole batch inside existing transaction and applies conditional updates plus audit inserts together. No receipt/commission/ledger/settlement mutation. Repeat has no writes/audits. Known apply failures roll back this repair. |
| Email provider/OAuth construction and startup `status()` | Service objects; status can migrate a legacy plaintext integration token to encrypted representation in integrations | No email send/token refresh-alias request by default status call. Credential migration is an independent single-record write; status reports controlled OAuth configuration errors. Unexpected DB/construction errors still abort. StartupOperation records status call with conservative unknown mutation outcome. No credential logging added. |
| ExchangeRate/WorkDrive/Email/OTP/Quotation/WhatsApp service constructors | In-memory service registration; recording providers in tests/demo, disabled WhatsApp in production | Inspected constructors do not generate PDFs, commissions, fetch FX or dispatch commission mail. Later constructor failure does not undo prior repairs. Fix approved service config and restart; no financial replay. |
| `initialize_device_limits` | Missing users.device_limit and device audit records | Existing device-lifecycle atomic helper: Memory snapshot rollback or Mongo with_transaction. Initializes only missing values, preserves custom limits, repeat no-op. Required. Separate transaction, not linked to receipt/quotation commit. Device policy unchanged; real Mongo proof unavailable. |
| Blueprints, middleware, health, Batch 8 CLI registration | In-memory registration only | Required app construction; no Batch 8 drain at startup. A registration failure prevents returning app; earlier data changes remain. |
| Optional `initialize_security_email_worker`, now last | Existing login-security outbox claims/lease/status and email delivery/logs if configured, not testing | Only after required setup/CLI succeeds. Initialization failure logged/recorded without aborting app. Pending durable login alerts remain for worker restart; no commission transaction replay. Worker loop already catches delivery errors. Its mail can execute after startup, not inside repairs. No new scheduler/service introduced. |

`migrate_device_sessions` is a separate explicit migration and is NOT called by
create_app; only initialize_device_limits is. Batch 8 recovery CLI registration
does not process commission jobs automatically. No startup repair generates OC
PDFs/versions, publishes commission, approves settlements, reverses ledger or
queues new financial notifications. Those remain on their existing explicit
financial command/recovery paths.

## Dependencies, root causes and failure semantics

Confirmed second repair gap: `repair_stale_conversions` previously updated a
quotation, then inserted its audit, and subsequently unlinked archived order
references. A late malformed history or failed audit/order write could leave
earlier quotation changes committed. Startup called it only after receipt repair.
It also silently limited its scan to 100,000 rows and could spread a string
history into characters. These inputs now reject at startup preflight.

New private quotation plan captures the existing helper's updates/inserts without
writing. It validates identities and history shapes, rejects truncation, then
repeats validation in the transaction snapshot. Conditional application uses
row ID/updated_at; target mismatch aborts. Existing commercial previous-status
rules, historical/locked OC exclusions and archived-link cleanup policy are
retained; no amount, currency, receipt reference or commission value is inferred.

Batch 4A receipt repair logic is unchanged except optional progress reporting.
Both repairs report preflight, transaction_preflight, apply, committed/noop.
Mutation flags distinguish no-write validation from started/confirmed/uncertain
apply. In the face of an apply exception the generic diagnostic conservatively
retains uncertainty; actual MemoryStore rollback is asserted separately. An
uncertain Mongo commit is NOT proof of rollback. Retry/reconcile the repair
against authoritative state; never replay publication, payment or settlement.

Independent operation completion never means global atomic startup. Example
proved in tests: receipt repair commits; later quotation apply/audit fails and
rolls back locally; receipt remains canonical; restart sees no receipt repair
and then completes quotation repair exactly once. Early quotation preflight
reduces predictable late failures but cannot prevent a storage outage or new
conflicting data arriving afterward.

Required bootstrap/financial/access/device repair failures abort the factory and
stop later steps. Optional login-alert worker failure affects delivery availability
and is reported, while the core app can run; it is started only after all required
setup to avoid notifications being launched during an already-failed startup.

## Observability and safe recovery

`StartupOperation` logs and stores **in-memory only** operation ID, required flag,
stage, completed/failed state, exception class, mutation-began/confirmed flags,
outcome uncertainty and recovery guidance. No exception strings, customer payloads,
tokens or financial records are logged by this mechanism. Unknown bootstrap
mutation outcomes use null flags and uncertainty rather than claiming no writes.
The outer database error log now uses exception class instead of arbitrary text.
No persistent repair-status collection/subsystem was introduced.

After required failure: keep the process unready, identify the operation/stage,
preserve original evidence, determine whether commit is known/uncertain, and
review unsupported historical/configuration/index state through a separately
approved procedure. Correct only verified evidence/configuration and restart.
Do not erase audit/history, guess currencies/amounts, bypass validation or call
financial publication/settlement to "repair" startup. No existing database was
modified during this batch. Batch 8 derived failures still use its outbox/CLI;
startup repairs never substitute a financial replay for external recovery.

## Limits and changes deliberately stopped

**No global startup safety/release gate is closed.** Index DDL plus incentive
configuration preparation and legacy seed/schema/catalog/assignment bootstrap
remain independently mutating and can leave partial metadata after failure.
Changing their financial configuration/default/permission policies would violate
this batch's preservation constraints. Making index DDL/data preparation one
transaction is unsupported as a blanket design and lacks real replica-set
evidence. Those changes were stopped at audit/documentation, not silently treated
as fixed. Some bootstrap scans remain bounded and bootstrap repeated writes can
update timestamps; strict no-write idempotency is claimed only for completed
receipt and startup quotation repairs.

Real MongoDB transaction, concurrent startup/conversion, commit ambiguity, index
failure/recovery and device transaction behavior remain **NOT VERIFIED** under
Batch 5. Code uses existing transaction architecture; tests are synthetic
MemoryStore/mock evidence. Large full-batch transactions may hit limits and fail
closed. Existing non-startup callers of repair_stale_conversions (quotation APIs
and explicit check command) retain their behavior; this batch changes the startup
boundary only, not those unrelated route workflows.

## Files changed and tests

- `backend/app/startup.py`: operation diagnostics and startup quotation plan/apply.
- `backend/app/__init__.py`: wrappers, early provider validation, preflight ordering,
  required device/status diagnostics, optional worker moved last.
- `backend/app/finance/service.py`: optional receipt repair progress reporting only.
- `backend/tests/test_commission_remediation_batch9.py`: focused startup tests.
- `docs/audit/moneda-commission-remediation-batch9-report.md`: this report.

Focused selection: Batch 9 tests, Batch 4A's 35 tests, quotation scope tests and
mocked Mongo startup tests. Covers inventory/order, zero-write malformed receipt
and quotation rejection, repair atomicity/rollback/idempotency, a later failure
after receipt commit, required failure blocking downstream services, optional
failure observability, sanitized errors, early config/index failure and deferred
worker delivery. No financial ledger/effects are generated during repair recovery.

Broader selection adds Batch 8 effects, Batch 7 signatures, settlements, workspace,
lifecycle, ledger and remediation Batches 1, 2 and 6. Backend commands use the
Batch 5 offline prelude: dotenv disabled, cleared Mongo/provider environment,
empty Mongo URI, synthetic keys, Temp documents, MemoryStore and denied sockets.
Temp scripts: `moneda-batch9-run.py`, `moneda-batch9-regression.py`; pytest flags
`-q --tb=short --show-capture=no -p no:cacheprovider`.

Final results and preservation evidence follow below. Customer payouts, rates,
eligibility, beneficiary, currency and payout policies remain unchanged/blocked.
No financial quarantine or deployment safeguard work was started. No commit,
push, deployment, production access, persistent DB operation, migration execution,
branch creation/switch, reset, stash, clean or discard occurred.

## Final validation and preservation

| Check | Result |
| --- | --- |
| Final focused startup/repair suite | **63 passed**, 7.97 seconds, including inventory, late required/optional failures and transactional revalidation observing a newly created conversion without repairing it. |
| Broad financial/ledger/lifecycle/reversal/authorization/recovery regression | **566 passed**, 226.43 seconds. |
| Syntax / diff / added-file whitespace | Passed. |
| Real MongoDB / provider / deployment | Not run; NOT VERIFIED. |

Focused and broad counts overlap, not additive. The broad run started before
the final startup diagnostic/worker-order refinements and final test additions;
the focused run validates the final source. No final run failed, skipped or
deselected tests. No selected existing case regressed. Other known Batch 3
baseline failures (including unrelated receipt authorization and archive fixture
assertions) were not rerun or claimed fixed. No financial permission or test
assertion was weakened to hide a failure. Frontend is unchanged and was not rerun.

Pre-batch manifest: **348 versionable files**, none missing. Only
`backend/app/__init__.py` and `backend/app/finance/service.py` changed;
**346 remain byte-identical**. Three new paths: startup helper, Batch 9 test and
this report. All prior tracked/untracked work remains, including Batches 4A-8,
frontend and the unrelated quotation-template change. Final branch **main**,
HEAD unchanged, index empty; no staging, commit or push. **Stopped after Batch 9.**
