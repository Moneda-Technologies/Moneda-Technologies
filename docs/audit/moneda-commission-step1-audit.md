# Moneda Commission & Incentives — Step 1 audit

Date: 2026-12-01 (Asia/Calcutta). Branch: main. Source baseline: 1af03028b1c7784ac428cbc862b485cbb01e5f68.

**Scope: investigation and documentation only. Step 2 has not begun.**

## Evidence and verification boundaries

Read the existing [current-state investigation](moneda-commission-system-current-state.md), [flowcharts](moneda-commission-system-flowcharts.md) and [redesign proposal](moneda-commission-system-redesign-proposal.md) first, then rechecked the commission dependency paths in current source. The checkout still matches the commit cited by the earlier investigation. Its principal findings remain applicable.

This audit adds an explicit investigation of settlement eligibility, severity, expected invariants, reproduction scenarios, and a controlled Steps 2–6 plan. Source evidence below is current; the earlier report's 18 synthetic characterization assertions are **prior evidence**, not tests rerun in Step 1. No application/import-based runtime tests were executed in this step. No Flask startup, database access, migrations, maintenance scripts, financial correction, VPS access, package installation or deployment occurred.

No live records or deployed UI were inspected. A status displayed by another deployment, custom report or manually edited record may differ from this checkout. Production incidence, affected accounts and monetary exposure remain unverified. Source absence does not prove that no historical database row ever contained an arbitrary label.

Only this document and [the Step 1 implementation plan](moneda-commission-step1-implementation-plan.md) were created. Existing three audit files and the unrelated quotation-template edit were preserved.

## 1. Existing calculation and allocation behavior

This is a flat percentage system, not a progressive numeric slab system.

1. Quote pricing creates discounted line amounts in master EUR and selected/display currency.
2. Quotation conversion creates an editable working Order. It snapshots converter ID/role, direct manager ID, customer type, commercial lines and source quote.
3. Working item changes recalculate commercial totals, not an earned commission.
4. Superadmin finalization creates a locked final OC. Advance terms require invoice PAID based on confirmed receipts covering the invoice. Other terms require materials ready for dispatch.
5. Finalization resolves current configuration and creates one parent incentive, embedded immutable line snapshots and allocation documents. Parent starts PENDING PAYMENT; children start PENDING.
6. User converter gets creator commission; the direct snapshotted manager, if the current user document resolves, gets a separate manager_override on the same base.
7. Manager converter gets creator commission only. Admin/Superadmin converter gets no internal commission, regardless of assigned salesperson.
8. Enabled customer bearer incentive is a separate CUSTOMER line/allocation, excluded from internal parent gross. Its role and amount do not represent an employee share.
9. Customer receipt confirmation attempts activation. Activation sets ACTIVE and a due timestamp 30 days after receipt confirmation. Selected reads/commands recompute DUE, OVERDUE or PAID.
10. Payout is a Superadmin-controlled replacement of the parent paid_amount. There is no recipient-specific settlement ledger or bank payout execution in the inspected path.

### Rate resolution

services/business_logic.py:resolve_incentive_configuration filters supported roles, recipient, customer, product, category, client type, allocation type and effective windows. Individual scope priority is customer → product → category → client_type → person → default. A disabled specific configuration stops with zero; inherit/not-configured proceeds broader. Latest timestamp wins within the scope.

A nonzero legacy users.incentive_rates map then acts as a category override/allow-list. Otherwise persisted default rules select by customer > product > category > client type > broad, exact role, newest timestamp. No match is a valid zero allocation. Maximum rules constrain explicit individual configurations; legacy map/default fallback can instead raise the reported maximum to the selected rate. This compatibility exception must not be described as a universal ceiling.

Internal rates accept 0–100% in 0.5 steps. Customer percentage accepts 0.5–20% in 0.5 steps. No order-value/quantity/margin bands are evaluated. Configured base-type labels do not dispatch different formulas.

### Money and currencies

Internal line base is line_total, falling back to total or amount. It is rounded to cents, multiplied by rate/100, then rounded. Recipient aggregate target uses Decimal and HALF_UP; the entire residual goes on the last line. Four .10 lines at5% yield .01,.01,.01,-.01: correct .02 aggregate but an invalid negative component.

Pricing stores line_total in selected currency and master_final_total in EUR. Internal commission ignores master_final_total and is displayed as EUR. Customer base selection is net_total_eur → total_eur → master_totals grand/net → totals grand/net → order_amount → line master values. It omits modern eur_totals and can select display totals. Master and display values can therefore be mixed.

Discounts and line pricing adjustments are already in the line base; active pricing is tax-free. Internal incentives exclude separately stored freight/transport, while customer base can include it through grand_total. Working-order line mutations call quote totals without transport arguments. These are actual paths; intended base policy still needs approval.

### Worked reference

For a EUR1,000 line at user5%, manager2.5%, customer bearer4%: employee50 plus manager25 = internal parent75; customer40 is separate. No common pool is split. With no credits or payouts, these are liabilities, not proof of settlement eligibility or actual payment.

## 2. “Eligible for Settlement” — exact findings

The literal label, ELIGIBLE_FOR_SETTLEMENT status, and a settlement-eligibility predicate were **not found** in frontend/src, backend/app or templates. Neither a persisted transition nor a current UI label by that name was found. Do not equate it with ACTIVE, DUE or configuration eligibility without approval.

| Question | Current source-verified answer |
| --- | --- |
| Where assigned/calculated? | No function assigns that named status. activate_incentive sets ACTIVE; recompute_incentive_totals sets ACTIVE/DUE/OVERDUE/PAID. |
| Persisted or UI-only? | Neither implementation was found for this phrase. The statuses above are persisted on incentives; the UI renders their values. /incentives/payouts is a route title using the same incentivesPage, not a settlement state machine. |
| What does eligible mean elsewhere? | Resolver eligible indicates supported incentive-recipient role, even when NOT_CONFIGURED. incentive_eligible_snapshot is true when config status ENABLED and rate>0. Configurator Eligible=No sends a zero/disabled rate choice. None checks customer receipts, age, paid balances or settlement. |
| Order confirmation requirement? | Normal incentive creation occurs at finalization. pay_incentive does not revalidate that its parent OC exists, remains live or is finalized. |
| Full versus partial receipt? | confirm_payment calls activation after any positive recorded receipt is confirmed; activate_incentive does not compare amount to invoice balance. An existing non-Advance incentive can become ACTIVE after partial payment. Advance full-payment gate is in finalization, not activation. |
| Due requirement? | due = first successful confirmed_at+30 days; DUE only when current time reaches that exact timestamp on the due UTC date, OVERDUE on a later UTC date. No payout handler due-date check exists. |
| Employee/manager/customer consistency? | Employee and manager share parent lifecycle. Children remain PENDING through normal activation/pay. Customer view inherits parent lifecycle and paid/deduction fields even though parent liability excludes customer amount. No independent customer settlement eligibility exists. |
| Can eligibility happen twice? | No named eligibility event. Activation returns early when activation/confirmation date exists, usually preserving the first date. This is a read-then-write guard, not an atomic cross-worker event. Cancelled never-activated rows can reactivate. |
| Can settled money be settled again? | /pay accepts repeated requests for PAID/cancelled/pending rows and overwrites paid_amount. Same amount does not accumulate; nevertheless no payout-event identity, remaining-balance reservation or immutable settlement reference prevents duplicate recording/external manual settlement. Actual duplicate cash transfer is unverified; no transfer integration was found. |
| Cancellation/refund/amendment? | Unpaid cancellation preserves snapshots; paid/payout-linked cancellation blocked. Payment void refreshes invoice, not activation. Credit note modifies parent deduction only. Working edits precede snapshot; final OC locked. No automatic paid-commission clawback or versioned correction workflow. |
| Backend or UI gate? | Backend gates actor as Superadmin, record existence and nonnegative rounded input for /pay. It does not gate approval, activation, maturity, remaining amount or cancelled parent. UI restrictions cannot supply missing backend rules. |
| Recipient reconciliation? | No consistent eligible/pending/settled per-recipient balances exist. Grouped views reset net to gross, copy parent paid amount per recipient and retain parent lifecycle; allocation rows are not a settlement ledger. |

Net parent formula: gross − credit_note_deduction. Remaining: net − paid_amount. Neither is floored. Presentation may clamp totals, then grouped views replace net again. UI “Net payable” summary says “After deductions and payments” while underlying net formula does not subtract paid_amount; remaining_amount would be the unpaid concept.

The earlier report remains directionally correct but should not be interpreted as proving a real settlement-eligibility state. It also does not establish duplicate bank payouts, full-payment activation, a complete ledger or live financial impact.

## 3. Complete source and interface map

Paths are relative to repository root. API routes exist under /api/v1 and compatibility /api. Quotation blueprint adds /quotations. Frontend API wrappers are in frontend/src/api/index.ts.

| Concern | Backend source/functions and route | Frontend consumer |
| --- | --- | --- |
| Optional individual configuration | backend/app/admin/routes.py:get_user_incentive_configuration, update_user_incentive_configuration; GET/PUT /admin/users/<user_id>/incentive-configuration | incentive-configurator.ts:openIndividualEditor; adminApi.userIncentiveConfiguration/updateUserIncentiveConfiguration |
| Defaults/maximums | same file:incentive_configurator, list_incentive_rules, create_incentive_rule, update_incentive_rule, configure_product_incentive_rules; GET /admin/incentive-configurator, GET/POST /admin/incentive-rules, PATCH /admin/incentive-rules/<rule_id>, POST /admin/incentive-rules/configure-products | incentive-configurator.ts:renderIncentiveConfigurator, openGroupEditor, openAddIncentiveRule; corresponding adminApi wrappers |
| Legacy category map | admin/routes.py:update_user/_normalise_incentive_rates; PATCH /admin/users/<user_id>; admin/user_policy.py:save_user_update boundary | management.ts:usersPage; adminApi.updateUser |
| Resolution | backend/app/services/business_logic.py:resolve_incentive_configuration, resolve_incentive_maximum, resolve_incentive_rate, _effective_configuration/_configuration_matches/_rule_matches | Configurator projections; no independent browser arithmetic authority |
| Calculation | backend/app/finance/service.py:money, _line_amount, build_incentive_lines, build_internal_incentive_lines, customer_incentive_snapshot, validate_incentive_configuration, create_incentive_for_order | Immutable incentive views |
| Customer configuration | business_logic.py:validate_customer_incentive_config; backend/app/customers/routes.py:create_customer/update_customer; POST/PATCH /customers | customers.ts customer editor; customerApi |
| Quote/commercial basis | backend/app/pricing/engine.py:calculate_line/with_display_currency/calculate_quote_totals; quotations/service.py:QuotationService; orders/routes.py:_calculate_order_line/_recalculate_working_order | quotations.ts/orders.ts; calculator/pricing API |
| Working Order/OC | backend/app/orders/routes.py:convert_quotation, mark_materials_ready, finalize_order, _is_order_locked, _update_order; POST /quotations/<id>/convert-to-order, /orders/<id>/materials-ready, /orders/<id>/finalize; PATCH /orders/<id> | quotationApi.convert, orderApi.convert/finalize and order editor wrappers |
| Receipt recording/verification | backend/app/finance/routes.py:create_payment, update_payment, submit_payment, confirm_payment, reject_payment, void_payment, delete_payment; POST /payments, PATCH /payments/<id>, POST /payments/<id>/submit/confirm/reject/void, DELETE /payments/<id> | finance.ts:paymentsPage; financeApi receipt methods |
| Payment/activation calculations | finance/service.py:payment_rollup, sync_order_payment_state, activate_incentive, recompute_incentive_totals | Banking/incentive displays |
| Internal list/detail | finance/routes.py:list_incentives, get_incentive, _serialize_incentive_for_actor, _internal_allocation_views, _allocation_snapshot_views; GET /incentives and /incentives/<id> | finance.ts:incentivesPage; /incentives, /overview, /user, /payouts via state/store.ts |
| Customer list/detail/privacy | finance/routes.py:list_customer_incentives/get_customer_incentive/_customer_incentive_visibility; GET /customer-incentives, /customer-incentives/<id>, /customer-incentive-visibility; admin visibility endpoints | finance.ts:customerIncentivesPage; financeApi customer methods |
| Settlement write | finance/routes.py:pay_incentive; POST /incentives/<id>/pay | financeApi.payIncentive exists; no call in inspected incentivesPage |
| Compatibility activation | finance/routes.py:confirm_incentive_payment; POST /incentives/<id>/confirm-payment | financeApi.confirmIncentivePayment sends reference but no required payment_id |
| Cancel/reverse | finance/routes.py:cancel_incentive/create_credit_note/void_credit_note; DELETE /incentives/<id>, POST /credit-notes, POST /credit-notes/<id>/void; orders/routes.py:delete_order; finance/service.py:cancel_unpaid_incentives_for_order | finance.ts cancellation modal/creditNotesPage; financeApi |
| Reports/exports | backend/app/reports/routes.py:dashboard, quotations_csv and report definitions; GET /dashboard and /reports/quotations.csv. No commission ledger export found. Incentive summaries are frontend calculations over scoped capped API results | finance.ts:incentivesPage summary, customerIncentivesPage; no commission CSV/export handler found |
| Storage/uniqueness | backend/app/repositories/store.py:MongoStore index initialization, insert/update/upsert methods | Not a settlement policy |
| Startup/maintenance | backend/app/__init__.py:create_app; services/seed.py:ensure_business_logic_schema/_seed_default_incentive_rules; finance/service.py:repair_payment_states; backend/repair_incentive_snapshot.py:repair/_build_plan; backend/cleanup_orphan_incentives.py:find_orphans/_parent/cleanup | No commission scheduler found; scripts not executed |

Authorization: individual/legacy user rates require Superadmin (individual routes also incentives.manage); generic rule writes require incentives.manage and seeded Admin has it. Bank confirmation/rejection, incentive pay/compatibility confirmation and credit void require Superadmin. Cancellation requires incentives.delete plus record scope and paid/payout-link protection. Credit creation requires credit_notes.create/manage, customer/order access, and Superadmin for financially locked orders. Actor scope and CSRF/login middleware still apply. These distinctions are current authority, not approved future policy.

## 4. Collections, snapshots and history

| Collections | Commission-relevant fields and purpose |
| --- | --- |
| incentive_rules | kind, allocation_type, scope dimensions, rate/maximum_rate/base, active, effective dates, author/time; mutable future configuration |
| incentive_configurations | configuration_key, user_id/recipient_user_id, role, scope and dimensions, status/rate, effective dates, actor/time |
| users / roles | role_id, active, manager_id, legacy incentive_rates/incentive_percentage and effective permissions |
| customers / products / categories | customer incentive enabled/bearer/designation/percentage and client/account type; product/category lookup |
| quotations / quotation_versions | commercial lines, totals/master/display/FX/source versions and actor context; no earned commission on quote creation |
| orders / order_versions | converter/role, salesperson, manager_id_at_creation/manager_at_creation, customer type, line/total/FX snapshots, final_oc_id, payment/dispatch state |
| order_confirmations | finalized copy, source_order_id, finalized_at/by, incentive_id/status/amount |
| payments | order_id/oc_id, amount/currency, review/confirm/void/delete status, dates/actor, references/proof, audit |
| incentives | order/OC/quote/customer IDs, embedded incentive_lines with rate/base amount/recipient/rule/ceiling/config/source snapshots; customer bearer snapshots; gross/deduction/net/paid/remaining; activation/due/status; paid_at/by; cancellation/audit |
| incentive_allocations | allocation_key; parent/source IDs; line/product/category, recipient/type/role, allocation_type, amount/rate/base aliases, PENDING status and created_at |
| credit_notes / incentive_adjustments | source IDs, approved/void state, credit lines, original rate snapshots, deduction amounts, actor/reason/time |
| user_bank_details | recipient bank metadata; not evidence a transfer occurred |
| audit_logs / email_logs | actor/resource/action/metadata/time and receipt-notification evidence |
| app_settings / system_migrations / counters | visibility flags; legacy migration markers; OC/payment/note sequence |
| repair_backups | targeted repair's preserved before-state copies |

Existing rate/recipient/source snapshots normally survive future configuration changes. Parent financial values remain mutable; /pay replaces cumulative paid_amount and audit records only the submitted value, not a complete settlement transaction with recipient/reference/idempotency. Normal activation/pay does not advance child allocations. There is no published immutable policy-version or calculation-engine version.

Unique indexes constrain final OC source_order_id, parent order_id and child allocation_key. They do not make multi-collection writes atomic or repair partially created children.

Future changes must not re-rate old snapshots, run startup repair/backfill, execute orphan cleanup, overwrite paid totals or reinterpret old status as approved eligibility. A historical correction requires explicit preview, source evidence, approval, an append-only signed adjustment/reversal and a link to the original entitlement/settlement. Preserve original records even if a corrected projection supersedes them.

## 5. Confirmed defects

Severity describes potential financial consequence in current code, not measured production loss. “Expected” below means a proposed integrity invariant; policy-dependent choices are explicitly conditional.

| ID / severity | Exact source/function | Existing behavior and reproduction | Expected invariant / proposed correction | Potential impact |
| --- | --- | --- | --- | --- |
| D1 High | orders/routes.py:finalize_order; finance/routes.py:confirm_payment/confirm_incentive_payment; finance/service.py:create_incentive_for_order/activate_incentive | Confirm full Advance receipt before finalization: no incentive exists. Finalization creates pending row and never replays receipt; compatibility final-ID check rejects source-order payment ID | Reconcile source/final linkage and approved receipt criterion regardless of event order | Earned amounts stuck pending; inconsistent maturity dates |
| D2 High | finance/routes.py:pay_incentive | Call /pay on pending, cancelled, already PAID or orphan parent; any rounded nonnegative amount accepted. Gross10 can accept paid100, then paid1 | Central terminal-state/approved-eligibility/balance validation and immutable recipient settlement entries; no overwrite of payment history | Overpayment, concealed corrections, duplicate manual settlement exposure |
| D3 High | finance/routes.py:_internal_allocation_views/list_incentives/get_incentive | User50+manager25, parent paid5/deduction3: grouped rows each show paid5 and net=gross | Recipient-specific credit/settlement ledger; reconcile sum of recipients with totals | Misstated payable/paid totals and wrong payout decisions |
| D4 High | finance/service.py:_line_amount/build_incentive_lines; business_logic.py:incentive_base_amount | Line display200/master100 at5% creates10 presented as EUR; customer base may select display totals before line master values | Use approved canonical currency/base fields; freeze original FX/basis; no historical silent re-rate | Scaled under/over-accrual in non-EUR transactions |
| D5 Medium | finance/service.py:build_incentive_lines | Four .10 lines@5% produce .01,.01,.01,-.01 after residual | Nonnegative deterministic cent distribution conserving recipient total | Negative child liability and incorrect line reversal/reporting |
| D6 High | finance/routes.py:create_credit_note/void_credit_note; finance/service.py:recompute_incentive_totals | Product credit chooses first matching incentive line, not every recipient. Cumulative credits unbounded; gross5/deduction10 produces net−5 | Reverse original basis for all affected recipients under approved refund policy; cumulative bounds; explicit paid recovery | Incorrect manager/customer reversals; negative payable without recovery meaning |
| D7 High | finance/routes.py:void_payment; finance/service.py:activate_incentive | Void confirmed receipt: invoice changes but incentive stays active. Cancel never-activated row then confirm: it becomes ACTIVE | Reconcile void/reversal events; cancelled state terminal unless an explicit approved reinstatement exists | Cancelled or unfunded liability remains payable |
| D8 Medium | finance/service.py:create_incentive_for_order/activate_incentive; finance/routes.py:pay_incentive | Parent lifecycle changes while children stay PENDING. Existing parent returns early even if child allocation creation failed | Atomic entitlement publication and consistent projections; deliberate recovery for partial legacy sets | Missing/duplicated-looking balances, unreliable recipient status |
| D9 High | backend/cleanup_orphan_incentives.py:_parent/find_orphans | Modern incentive references order_confirmations ID; script looks only in orders and flags valid OC as orphan | Resolve both collections, source linkage and status; preview review before any repair | Valid unpaid liabilities could be cancelled if apply script runs |
| D10 Medium | finance/routes.py:confirm_incentive_payment; frontend/src/api/index.ts:confirmIncentivePayment | Client sends reference without payment_id required by backend; source-order vs final-OC mismatch separately remains | Align contract and canonical source lookup; never bypass bank review | Compatibility activation fails, pending history remains |
| D11 Medium | frontend/src/pages/finance.ts:incentivesPage renderSummary; finance/routes.py:list_incentives | Summary claims net is after payments; net does not subtract paid. Repeated parent deductions across recipient DTOs and pre-filter500-parent cap further distort totals | Separate gross/net/outstanding, recipient reconciliation and real server pagination/totals | Misleading management totals and settlement selection |
| D12 Medium | finance/routes.py:list_customer_incentives/get_customer_incentive/_serialize_incentive_for_actor | Customer amount excluded from parent gross but customer view inherits internal status/paid/deduction fields; list does not recompute while detail does | Separate customer financial lifecycle and balances, retaining privacy | Employee settlement can misleadingly label customer liability paid; stale views |

D2 proves unsafe recording; it does not prove that two bank transfers occurred. D6 confirms incomplete mechanical reconciliation; the intended refund policy is still a business decision.

## 6. Confirmed behaviors requiring approval, and potential risks

**Business-policy choices, not automatically bugs:** additive employee/manager amounts with no combined cap; converter rather than assigned salesperson owns commission; Admin/Superadmin converter gets none; inactive manager can resolve; partial receipt activates existing incentive; 30-day due period; legacy ceiling exemption; default rules editable by incentives.manage while individual settings require Superadmin. Changing these would alter financial rules and needs approval.

**Potential risks:** nontransactional OC/parent/children creation plus compensating OC delete; read-then-write payout/activation/credit updates across workers; non-finite numeric handling; float/Decimal mixing at large values; timestamp tie/effective-date inconsistencies; direct helper callers without central authority; working-order transport loss; provenance field says server_recalculated_at_finalization although finalize_order copies already priced lines. No concurrency, precision-bound, production or historical-data impact test was run in Step 1.

No distinct approval workflow, immutable recipient payout ledger, duplicate provider-transfer key, complete refund/clawback process or commission-specific export was found.

## 7. Actual current-state flowchart

~~~mermaid
flowchart TD
    Q["Priced quotation"] --> W["Convert to editable Order; freeze creator and manager context"]
    W --> T{"Advance terms?"}
    T -->|Yes| R["Superadmin confirms receipts until invoice PAID"]
    R --> EARLY["Activation attempt finds no incentive yet"]
    EARLY --> F["Superadmin finalizes"]
    T -->|No| M["Materials marked ready"]
    M --> F
    F --> C["Create final OC and incentive snapshots; parent PENDING PAYMENT"]
    C --> ALLOC["User plus direct manager OR manager creator; optional separate customer line"]
    ALLOC --> LATE["Later confirmed receipt can set parent ACTIVE"]
    LATE --> D["First confirmation plus 30 days; read-triggered DUE / OVERDUE"]
    C --> PAY["Superadmin pay: replace parent paid_amount"]
    D --> PAY
    PAY --> TOT["Recompute parent net and remaining; may set PAID"]
    C --> CREDIT["Credit note updates parent deduction; children not reconciled"]
    CREDIT --> TOT
    LATE --> VOID["Receipt void updates invoice but not activation"]
    C --> CANCEL["Unpaid cancellation; paid or payout-linked cancellation blocked"]
    CANCEL --> REACT["First later activation may revive cancelled row"]
~~~

There is deliberately no “Eligible for Settlement” node: it has no implementation in this checkout. PAY has no receipt/maturity/terminal-state guard.

## 8. Checks executed and stopping point

- Read current source and existing audit documents; checked main/HEAD and worktree.
- Searched settlement/eligibility terms in source and templates: no named status or label.
- Reviewed existing tests as evidence; no pytest, browser, synthetic financial probe or runtime tests executed in Step 1.
- Static checks passed: both documents' local links, one Mermaid fence per document, and 34 referenced backend symbols across six dependency files. Mermaid rendering was not performed.
- git diff --check passed; index remained empty and branch remained main.
- SHA-256 comparison confirmed all three prior documents and the unrelated quotation-template file were byte-for-byte unchanged.
- No application, financial/business rule, database, production environment, Git history or unrelated file was modified.

Stop here. The implementation plan is a proposal awaiting business decisions and separate authorization for Step 2.
