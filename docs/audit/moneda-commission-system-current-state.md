# Moneda commission system: current state

Investigation date: 2026-12-01 (Asia/Calcutta). Inspected checkout: main, commit 1af0302 (Limits).

## Evidence and scope

This is an investigation, not a change to commission policy. Source inspected: backend services, route handlers, repositories/indexes, pricing, startup migrations, maintenance scripts, frontend API clients/views, and existing tests. Eighteen isolated assertions against actual calculation helpers and a payout handler reproduced the examples and selected defects below. No application factory, repository builder, MongoDB connection, real login, email, maintenance command, or deployment was run. The probes used only synthetic MemoryStore records, disabled dotenv loading and outbound sockets, and a minimal Flask request context for the payout handler. They are not HTTP authorization, browser, Mongo concurrency, or production tests.

Production/current database configuration, deployed code, historical payout occurrences, collection counts, and financial impact are **unknown/unverified**. Source maintenance scripts and regression fixtures are historical evidence of anticipated problems, not proof that those repairs ran. Startup and repository initialization perform writes, so starting the app or using build_store would not be a safe read-only database inspection.

Only the three requested audit documents were added. The pre-existing modification to templates/quotation/quotation.html was preserved. No application source, financial record, branch, commit, push, or production configuration was changed.

## Executive finding — confirmed behavior

There is no amount/quantity/margin threshold slab engine in the inspected commission path. “Rules” select one percentage for each recipient and commercial line. Selection depends on recipient configuration, customer, product/category, customer type, role and allocation type. The percentage is flat across that line; different categories/recipients can have different rates. There are no first/highest revenue bands, progressive portions or order-value boundaries to cross.

A final Order Confirmation (OC) creates rate/recipient/amount snapshots and allocation documents. A confirmed customer receipt attempts to activate the incentive and start a 30-day due period. These are separate events, and their ordering is currently inconsistent for Advance orders. Payout is a manual parent-level paid_amount update; it is not an employee-specific settlement ledger or a bank transfer.

## Complete lifecycle and triggers

| Stage | Actual event and behavior | Source |
| --- | --- | --- |
| Configure defaults/ceilings | POST/PATCH persisted incentive_rules; category bulk upsert; optional user configuration PUT; legacy category map through user edit | admin/routes.py functions listed below |
| Customer incentive | Customer create/update validates enabled flag, bearer, designation, rate 0.5–20% in 0.5 steps | customers/routes.py; business_logic.validate_customer_incentive_config |
| Quote calculation | Pricing engine creates discounted commercial/master/display snapshots. No earned incentive created here | pricing/engine.py; quotations/service.py |
| Quote to working Order | convert_quotation creates editable ORDER, snapshots converter role, manager ID, customer type, lines and quote; no incentive yet | orders/routes.py:1073 |
| Working edits | _calculate_order_line uses calculator; _recalculate_working_order updates line/total snapshots and resets dispatch gate. No incentive recalculation | orders/routes.py:92,1503 |
| Record payment | create_payment writes AWAITING SUPERADMIN CONFIRMATION with submitted audit fields; supplied status cannot confirm it | finance/routes.py:699 |
| Verify receipt | Superadmin confirm_payment changes receipt to CONFIRMED, attempts activate_incentive, syncs confirmed-only invoice rollup and sends notification email | finance/routes.py:864 |
| Finalize Advance | Superadmin finalize_order requires confirmed receipts covering the full invoice; copies working commercial state into final OC | orders/routes.py:1282 |
| Finalize non-Advance | Requires materials_ready_for_dispatch; full receipt is not required | same function |
| Calculate/allocate | Finalization preflights current configurations, inserts final OC, calls create_incentive_for_order; PENDING PAYMENT parent and PENDING allocation rows | finance/service.py:578,721 |
| Activate | activate_incentive finds final/source linkage; absent incentive returns None; first successful activation sets ACTIVE, confirmation/activation dates, due = receipt confirmation +30 days | finance/service.py:728 |
| Due/overdue | recompute_incentive_totals derives status on selected reads/commands. No scheduled commission aging job found | finance/service.py:761; finance/routes.py:991,1205 |
| Approve commission | No distinct commission-review/approve/reject state or endpoint found. Bank confirmation and OC finalization are the available privileged gates | finance/routes.py; orders/routes.py |
| Settle | Superadmin POST /incentives/<id>/pay replaces parent paid_amount; recomputes totals; audit. No recipient-specific payout posting or payment-provider transfer found | finance/routes.py:1330 |
| Adjust | Credit note creation stores APPROVED note and adjustments, updates parent deduction; Superadmin void reverses deduction total | finance/routes.py:1409,1496 |
| Cancel/delete | Unpaid incentive can be soft-cancelled with permission and scope. OC deletion blocks active payments and paid/payout-linked incentives; archives/cancels unpaid linked history | finance/routes.py:1267; orders/routes.py:831 |
| Amend/recalculate | Working Order editable; finalized OC locked. Existing incentive returned on repeated creation, not re-rated. No general versioned recalculation workflow found | orders/routes.py:_is_order_locked; finance/service.py:create_incentive_for_order |

**Ordering defect:** Advance receipts must be confirmed before the OC/incentive is created. confirm_payment then finds no incentive. Finalization always initializes PENDING PAYMENT and does not replay receipts. A fully paid order can therefore have a pending incentive. The compatibility confirm-payment handler additionally requires payment.order_id == incentive.order_id; modern payments tied to the source working Order do not match final OC IDs. This is confirmed from both call paths and a helper-level reproduction; affected live orders were not queried.

## Rule selection, boundaries and base

Canonical resolver: backend/app/services/business_logic.py:224, resolve_incentive_configuration.

1. Recipient roles supported by the resolver: admin, user, manager_sales_admin and legacy manager (normalized for matching). Other roles, including Superadmin, resolve ineligible.
2. Filter incentive_configurations by user/role, allocation type, customer type, category, product, customer and effective dates.
3. Consider scopes in order: customer → product → category → client_type → person → default. Within a scope newest updated_at/created_at string wins. DISABLED stops with 0%; INHERIT or NOT_CONFIGURED continues to a broader scope.
4. If unresolved, a nonzero legacy users.incentive_rates map acts as a category override/allow-list. An omitted category in that map returns NOT_CONFIGURED; an all-zero map allows fallback.
5. Otherwise filter incentive_rules by active flag, date, matching dimensions, and creator/manager_override. Maximum rows do not supply actual rates.
6. Sort rules by customer > product > category > customer-type > broad; then exact role > wildcard; then newest timestamp string. Equal ranks/timestamps have no explicit ID tiebreak.
7. No selected configuration means NOT_CONFIGURED. build_incentive_lines snapshots missing/disabled/0 as zero rather than blocking finalization. Unknown catalogue category can still fail validation.
8. Resolve maximum with similar specificity. Explicit person-configuration above maximum raises IncentiveConfigurationValidationError. Legacy maps/default rules above maximum instead raise the reported maximum to their own rate: a deliberate compatibility exception, not a universal cap.

There are no numeric slab bounds, overlaps, gap handling or “whole order versus portions” decisions. Effective_from/effective_to comparisons are inclusive. The optional resolver effective_date applies to individual configurations; rule/maximum matching uses current UTC time instead. Duplicate scope windows are not a general versioning feature: repository unique keys and configuration_key govern identity.

Employee rates accept 0–100% in 0.5 steps. Customer rates accept 0.5–20% in 0.5 steps. UI Users legacy selector offers only 0–6% while backend and configurator allow up to 100%; these are different interfaces.

### Actual arithmetic

For each internal recipient and commercial line:

    base = money(line.line_total, falling back to line.total, then line.amount, then 0)
    provisional line incentive = money(base * selected percentage / 100)
    recipient target = HALF_UP(sum(Decimal(base) * Decimal(rate) / 100), 2 places)
    residual = recipient target - sum(provisional rounded line incentives)
    add residual to the last recipient line

money uses Decimal(str(value)) with ROUND_HALF_UP to cents, then returns a Python float. Some multiplications/sums occur in float before money converts them. This is not end-to-end Decimal accounting.

The configured incentive_base_type is captured as metadata, but internal calculation always uses _line_amount; no margin/quantity/payment-dependent formula is dispatched from that setting.

Pricing lines are after discount and pricing adjustments. Active pricing is tax-free (company_tax_values returns no_tax; tax snapshot fields are stripped). calculate_quote_totals adds transport to the order grand_total; employee incentives operate on line totals and exclude separate transport. Working-order line mutations call calculate_quote_totals without transport arguments, a separate commercial-total risk.

Internal incentives read line_total, which pricing stores in selected currency, ignoring available master_final_total. Thus a non-EUR line can produce an amount treated/displayed as EUR using the wrong base. The probe with line_total=200, master_final_total=100, rate=5 produces 10, not 5. Production currency occurrence is unverified.

Customer incentive uses money(incentive_base_amount(order)): first available net_total_eur, total_eur, then master_totals.grand_total/net_total, totals.grand_total/net_total, order_amount, finally summed line master_final_total/line_total. This does not read eur_totals, which modern working Orders populate. It can include transport via grand_total and can fall back to display-currency totals. Customer and employee base semantics therefore differ.

## Recipient allocation and history

Ownership begins with created_by_user_id of the working Order converter, not necessarily quote salesperson or finalizing Superadmin. created_by_role selects the branch; current user role/configuration resolves rates at finalization.

- User creator: creator allocation plus manager_override allocation if manager_id_at_creation resolves a current user document.
- Manager/manager_sales_admin creator: creator allocation only.
- Admin/Superadmin creator: no internal allocation, even if a salesperson is assigned or Admin configuration exists.
- Optional customer bearer: separate CUSTOMER line and allocation from current customer configuration.
- Manager relationship is one direct stored ID, not a recursive hierarchy. Manager incentive is additive on the same full line base, not deducted from employee share.
- No overall commission pool, combined-rate budget or margin ceiling exists. A 5% user and 2.5% manager yield 7.5% combined. Both 100% produce 200% combined in the synthetic probe.
- Gross/net parent totals exclude CUSTOMER lines. Customer allocations remain separate liabilities; no separate customer settlement endpoint found.
- Current manager lookup in build_internal_incentive_lines does not enforce active state or valid manager role; inactive eligible manager still receives money. Current employee-role changes can alter rate eligibility before finalization even though branch selection uses stored role.
- Once created, line/rate/recipient snapshots are returned without rereading rules on repeat create. Role/rule/customer/manager changes normally do not re-rate historical incentive amounts.
- This is application-level snapshot preservation, not database-enforced immutability. Parent statuses/deductions/payouts change, and explicit repair script can replace internal snapshots.
- Modern allocation status starts PENDING and normal activate/pay handlers update the parent, not the persisted per-line allocation statuses/paid amounts. Reporting predominantly rebuilds views from embedded lines.

## Collections and financial fields

| Collection | Fields used in this lifecycle |
| --- | --- |
| users / roles | _id, role_id, active, permissions via role resolution, manager_id, incentive_rates, legacy incentive_percentage; name/email for snapshots |
| incentive_rules | rule_kind(default/maximum), scope, allocation_type, client_type, recipient_role, category_id, product_id when present, customer_id, rate, maximum_rate, base, active, effective_from/to, created/updated_at/by |
| incentive_configurations | configuration_key, user_id/recipient_user_id, scope, role/recipient_role, allocation_type, customer/client/category/product dimensions, status, rate, base/incentive_base_type, effective dates, creation/update attribution |
| customers | client_type/account_type, assigned_user_ids, have_to_give_incentive, incentive_bearer_name, incentive_designation, customer_incentive_percentage, customer identity |
| products / categories | product IDs, category_id; category hierarchy used by configurator; calculation recognizes blankets/mpacks/chemicals |
| quotations / quotation_versions | lines, totals/master/display snapshots, transport and discounts, prepared_by/creator/salesperson references, customer snapshots, converted_order/OC references; source evidence, not earned liability |
| orders / order_versions | quotation_id, created_by_user_id/role, salesperson/prepared_by snapshots, manager_id_at_creation/manager_at_creation, client/account_type_at_creation, lines/products_snapshot, totals/eur_totals/final_totals/order_amount, payment/lifecycle flags, final_oc_id |
| order_confirmations | copied commercial/relationship fields, source_order_id, finalized_at/by, unique source linkage, incentive_id/status/amount |
| payments | order_id/oc_id, amount/payment_amount, EUR currency, status, submitted/confirmed/rejected/void/deleted attribution, dates, proof/reference, audit |
| user_bank_details | user_id and bank account metadata used in the banking/profile workflows; no bank transfer is executed by incentive payout handlers |
| incentives | order_id/oc_id, quotation/customer/salesperson/creator/manager snapshots, incentive_lines, gross_incentive_amount, incentive_percentage_snapshot, customer incentive snapshots, source/pricing context, paid_amount, credit_note_deduction, net_payable_incentive, remaining_amount, activation/confirmation/due dates, status, cancellation and payment audit fields |
| incentive_allocations | allocation_key, incentive_id/order_id/oc_id/quotation_id/invoice_id, recipient user/type/role/snapshot, creator/manager/client IDs, oc_line_id, product/category, rate/amount aliases, customer bearer snapshots, base, status, created_at |
| credit_notes | order/OC links, amount, lines, historical rates, incentive_deduction_amount, APPROVED/VOID, date/reason/actor/audit |
| incentive_adjustments | credit_note_id, incentive_id/order_id, product/line/category, amount, rate snapshot, deduction_amount, created_at |
| app_settings | customer incentive visibility flags for manager/salesperson |
| audit_logs / email_logs | audit action actor/resource/metadata/time; receipt notification records |
| system_migrations / counters | one-time legacy configuration migrations; payment/OC/credit-note numbering |
| repair_backups | maintenance copies before targeted snapshot repair |

Mongo indexes: incentives.order_id unique; order_confirmations.source_order_id unique; incentive_allocations.allocation_key unique sparse; configurations.configuration_key unique sparse; rules composite unique by kind/allocation/client/role/category/customer/product. These limit duplicates, but do not transactionally couple all financial documents.

## Worked examples from the actual functions

Inputs are synthetic EUR line amounts, a user with blankets=5%, and (only where noted) manager=2.5%. No tax, deductions or prior payout. These are example configurations, not asserted live settings.

| Requested scenario | Input / matching rule | Calculation and allocation | Final liability before payout |
| --- | --- | --- | --- |
| Below first slab | line 50; user/category 5% | 50 × .05 = 2.50 to user | 2.50 internal |
| Exactly boundary | line 100; same 5% | 100 × .05 = 5.00 | 5.00 internal |
| Between slabs | line 150; same 5% | 150 × .05 = 7.50 | 7.50 internal |
| Above highest | line 10,000; same 5% | 10,000 × .05 = 500.00 | 500.00 internal |
| Multiple employees | line 1,000; user5%, manager2.5% | user50 + manager25; neither is a share of the other | 75.00 parent; 50/25 recipient liabilities |
| Mixed categories | blankets100@5%, mpacks100@3%, chemicals100@1% | 5 +3 +1 to creator | 9.00; scalar percentage null |
| Customer bearer | order base1,000; customer4%; employee5% on line1,000 | bearer40 separate; employee50 | parent50 plus separate customer40 |
| No match | no config/rule, no nonzero legacy map | snapshot NOT_CONFIGURED, rate0, eligible false | 0.00 |
| Rounding | two lines .10 each @5% | each provisional .01; target .01; last adjusted to .00 | .01 total |
| Rounding defect | four lines .10 each @5% | .01,.01,.01,-.01 after final residual | .02 total but negative final allocation line |

The first four satisfy value examples only: **first slab/boundary/between/highest semantics are unsupported**. No threshold exists at 100; it is merely a representative input. “Final liability” above is net/gross absent adjustments, not proof of bank payment or current eligibility for settlement. Creation starts pending; activation/payout ordering defects apply.

## Confirmed defects and policy inconsistencies

| ID | Finding and evidence | Consequence / evidence level |
| --- | --- | --- |
| C1 | Advance pre-confirmation not replayed at finalization; compatibility handler requires final-ID match | Fully paid final OC can remain pending; source trace + helper probe |
| C2 | pay_incentive checks Superadmin and amount >=0 only: no activation/due/cancelled/deleted-parent/upper-bound check; replaces paid_amount | Synthetic cancelled gross10 accepted paid100, became PAID with remaining -90; next request reduced paid to1 |
| C3 | _internal_allocation_views repeats min(parent paid,total) for each recipient and sets recipient net=gross; list/detail selected views likewise overwrite net | Parent paid5 displayed as5+5 for user50/manager25; credit deductions disappear from per-recipient net |
| C4 | credit-note line selection takes first matching product/line, not every recipient sharing base; updates parent only | User and manager rates need not both be reversed; allocation rows/deductions are not reconciled. Source-confirmed path; actual refund policy unknown |
| C5 | recompute allows net/remaining below zero; credit creation has no cumulative original-base or earned-amount bound | Synthetic gross5/deduction10 yielded net -5; over-credit and recovery handling undefined |
| C6 | activate_incentive has no CANCELLED guard | Synthetic cancelled, not previously activated snapshot became ACTIVE |
| C7 | internal line formula uses display line_total while labeling/reporting EUR | Synthetic display200/master100@5% produced10; production incidence unknown |
| C8 | residual entirely assigned to last line can make it negative | Four .10 lines@5% produced final -.01; total remains .02 |
| C9 | persisted allocation rows not updated by normal activation/payout; retry existing parent skips missing allocation repair | Synthetic removal of child rows remained unrepaired; source status divergence confirmed |
| C10 | cleanup_orphan_incentives._parent checks orders only, not order_confirmations | Modern valid final-OC incentive can be classified orphan and soft-cancelled in apply mode; script NOT executed |
| C11 | configured base type is metadata, not formula dispatch; legacy configurations can override maximum | Confirmed semantics that can violate intended universal-base/ceiling expectations; 5% legacy map defeated2% ceiling in probe |

## Potential risks and intentional behaviors requiring a business decision

- **Potential risk:** finalization uses a process-local lock, unique indexes and compensating deletes, not a multi-document financial transaction. Parent insert followed by child failure can leave an incentive/allocation partial set even when final OC is removed. Retry can return existing final OC before full downstream completion.
- **Potential risk:** pay, bank confirm, credit create/void and activation use read-then-write. Concurrent requests can lose updates/audit-array entries or observe inconsistent state; no live multiworker race was tested.
- **Potential risk:** Decimal/float mixing; non-finite or invalid numeric inputs can raise unexpected conversion errors. Precision drift at high values not quantified.
- **Potential risk:** scalar parent status is reused across recipients; customer payment status/detail and internal reporting can disagree. List truncates to at most500 parents before application filters, then expands recipients, so total and summary are not full-company ledger totals.
- **Confirmed behavior, policy decision:** manager commission is additive, with no combined cap; not proof of a bug until intended budget is specified.
- **Confirmed behavior, policy decision:** inactive recipients may still earn at finalization; decide whether earned entitlement or current activity governs.
- **Confirmed authorization distinction:** individual configuration and legacy user rate mutation require Superadmin; generic rule POST/PATCH/bulk require incentives.manage only. Seed Admin includes that permission. Admins can therefore alter defaults/ceilings, but cannot confirm bank receipts or payouts. Whether broader configuration authority is intended must be specified.
- **Confirmed behavior:** get/list incentive routes recompute and persist parent totals/status. “GET” is not side-effect-free; due aging depends on reads, not a periodic financial job.
- **Potential risk:** stored-role/current-role mixture and current rates/current customer config at finalization can diverge from working-Order creation expectations.
- **Confirmed behavior:** unpaid cancellation preserves history, paid/payout-linked cancellation/deletion blocked. No general refund, chargeback, paid-commission clawback or append-only negative entitlement workflow found.
- **Confirmed behavior:** void_payment updates invoice rollup but does not reverse previously activated incentive. No automatic deactivation/recovery on receipt voiding.
- **Unknown:** live indexes, old snapshots, manually repaired records, payout duplication, intended commission approval/due-date policy, custom role permissions and deployed version.

## Exact implementation and frontend/API map

All paths below are relative to repository root. Both /api and /api/v1 registrations exist; paths shown omit that prefix.

| Concern | Frontend → backend |
| --- | --- |
| Rules page | frontend/src/pages/finance.ts:incentivesPage → incentive-configurator.ts:renderIncentiveConfigurator → adminApi.incentiveConfigurator → GET /admin/incentive-configurator → admin/routes.py:incentive_configurator |
| Default/ceiling writes | incentive-configurator.ts:openAddIncentiveRule, grouped editor → adminApi.createIncentiveRule/configureProductIncentiveRules/updateIncentiveRule → admin/routes.py:create_incentive_rule, configure_product_incentive_rules, update_incentive_rule |
| Individual overrides | incentive-configurator.ts:openIndividualEditor → adminApi.userIncentiveConfiguration/updateUserIncentiveConfiguration → GET/PUT /admin/users/<id>/incentive-configuration → get_user_incentive_configuration/update_user_incentive_configuration |
| Legacy rate map | management.ts:usersPage user editor → adminApi.updateUser → admin/routes.py:update_user, _normalise_incentive_rates and admin/user_policy.py account mutation policy |
| Customer bearer | customers.ts customer form → customers/routes.py customer CRUD → business_logic.validate_customer_incentive_config |
| Pricing | pricing/engine.py:calculate_line, calculate_quote_totals; orders/routes.py:_calculate_order_line, _recalculate_working_order |
| Conversion/finalization | quotations.ts/orders.ts → quotationApi.convert or orderApi.convert/finalize → POST /quotations/<id>/convert-to-order, /orders/<id>/finalize → orders/routes.py:convert_quotation/finalize_order |
| Calculation | finance/service.py:build_incentive_lines, build_internal_incentive_lines, customer_incentive_snapshot, create_incentive_for_order, validate_incentive_configuration |
| Resolve configuration | services/business_logic.py:resolve_incentive_configuration, resolve_incentive_maximum, resolve_incentive_rate; finance/service.py legacy category/rate compatibility helpers |
| Receipt workflow | finance.ts:paymentsPage/payment dialog → financeApi.createPayment/updatePayment/submitPayment/confirmPayment/rejectPayment/voidPayment/deletePayment → finance/routes.py corresponding snake_case handlers under /payments |
| Incentive views | finance.ts:incentivesPage; state/store.ts maps /incentives, /overview, /user, /payouts → financeApi.incentives/incentive → finance/routes.py:list_incentives/get_incentive, _internal_allocation_views, _allocation_snapshot_views |
| Customer view | finance.ts:customerIncentivesPage → financeApi.customerIncentives/customerIncentive → list_customer_incentives/get_customer_incentive; app_settings visibility gates |
| Settlement | api/index.ts:financeApi.payIncentive → POST /incentives/<id>/pay → pay_incentive; no live transfer. API wrapper exists but inspected incentives page has no payIncentive invocation |
| Compatibility activation | financeApi.confirmIncentivePayment sends reference but no payment_id → confirm_incentive_payment requires payment_id unless already activated; client/server contract mismatch |
| Reversal | finance.ts:creditNotesPage → financeApi.createCreditNote → create_credit_note; /credit-notes/<id>/void → void_credit_note; OC delete → cancel_unpaid_incentives_for_order |
| Reports/dashboard | Incentive summary/payout “dashboard” in finance.ts derived from filtered incentive list. reports/routes.py defines sales, quotes, customers, products, tax and currency reports; no separate reconciled commission ledger report found |
| Startup | app/__init__.py:create_app → seed.ensure_business_logic_schema and finance/service.py:repair_payment_states. Rule seeding now returns0; one-time seed migrations retire automatic rates/ceilings and reset legacy configuration |
| Explicit maintenance | backend/repair_incentive_snapshot.py:repair/_build_plan (backup then explicit guarded repair); backend/cleanup_orphan_incentives.py:find_orphans/cleanup. Neither is a scheduled calculation |
| Storage/uniqueness | repositories/store.py:MongoStore index initialization; sequential store writes in finance service/routes |

## Verification record

18 assertions passed in a network-disabled synthetic probe: four flat-rate examples, additive team, pre-final receipt ordering, negative net, cancelled activation, missing allocation retry, display/master currency base, two-line rounding, legacy ceiling exemption, inactive manager, cancelled overpay, payout decrease, duplicate displayed recipient paid total, negative residual, combined200% payout base. Assertions intentionally confirm current defects; “passed” does not mean those behaviors are correct.

Existing test source inspected: test_business_restructure.py (rule priority, optional configuration, category snapshots, manager allocation and preservation); test_api.py (receipt confirmation/authorization and category snapshots); test_payment_oc_deletion_flow.py and test_order_deletion.py (linked cancellation/deletion). Full pytest/browser suites were not run for this documentation-only task. One initial probe used unsupported MemoryStore.delete_many; it failed before completion, was corrected to delete_one loops and the final18 assertions passed. No repository test/application file was edited.

See [flowcharts](moneda-commission-system-flowcharts.md) and [redesign proposal](moneda-commission-system-redesign-proposal.md).

## Historical evidence and interface caveats

Local Git history contains commission work in 5122aa6 (order/payment/incentive workflows), fe5028b (incentives and banking), 5586254 (manager/user incentives), 4b1c5db and e43cfc6. These commit subjects and the targeted repair/orphan scripts establish evolution of the implementation; they do not establish the state of a deployed database.

The legacy Users category editor writes both users.incentive_rates and incentive_configurations category rows. Omitted categories mark matching existing configuration rows NOT_CONFIGURED; the loop is not restricted to creator-only rows. The newer individual PUT instead marks omitted rows only when replace is requested. Neither should be treated as an append-only configuration-version store. Review interactions before redesigning editor behavior.

Individual configuration GET/PUT also require incentives.manage in addition to the explicit Superadmin check. Generic rules rely on that permission without the additional role check. API prefixes and CSRF/login middleware still apply; the isolated handler probe below deliberately bypasses only the login wrapper with a synthetic Superadmin, and makes no claim about HTTP authentication coverage.


## Reproducible isolated characterization probe

Run this Python from the repository root using the existing backend dependencies. It disables dotenv loading and outbound socket connections before importing the app modules, never calls create_app/build_store, and uses only MemoryStore. Financial handler dependencies are replaced with synthetic Superadmin context and a no-op audit function. All records are ephemeral. The expected result is passed=18; these are current-behavior assertions, including defects.

```python
import sys, os, socket, json, dotenv
dotenv.load_dotenv=lambda *a,**k:False
for key in list(os.environ):
 if key.startswith(('MONGODB_', 'ZOHO_', 'MAIL_', 'SUPERADMIN_')): os.environ.pop(key,None)
def blocked(*a,**k): raise RuntimeError('Network disabled')
socket.socket.connect=blocked; socket.create_connection=blocked
sys.path.insert(0,os.path.abspath('backend'))
from app.repositories.store import MemoryStore, utcnow
from app.finance.service import create_incentive_for_order, activate_incentive, recompute_incentive_totals, build_incentive_lines
from app.services.business_logic import resolve_incentive_configuration
from app.finance import routes
from flask import Flask
s=MemoryStore(); checks=[]
def check(name, condition, value):
 assert condition,(name,value)
 checks.append({'check':name,'result':value})
u=s.insert_one('users',{'_id':'u','role_id':'user','active':True,'incentive_rates':{'blankets':5}})
m=s.insert_one('users',{'_id':'m','role_id':'manager_sales_admin','active':True,'incentive_rates':{'blankets':2.5}})
def order(oid,amount,**kw):
 return {'_id':oid,'created_by_user_id':'u','created_by_role':'user','client_type_at_creation':'DEALER','customer_id':'c','order_amount':amount,'lines':[{'line_id':'l','category_id':'blankets','line_total':amount}],**kw}
for i,amount in enumerate([50,100,150,10000]):
 r=create_incentive_for_order(s,order('ex'+str(i),amount),u)
 check('flat example '+str(amount),r['gross_incentive_amount']==amount*.05,r['gross_incentive_amount'])
team=create_incentive_for_order(s,order('team',1000,manager_id_at_creation='m'),u)
check('additive team',team['gross_incentive_amount']==75,[(l['recipient_user_id'],l['incentive_amount']) for l in team['incentive_lines']])
a=activate_incentive(s,'before-final',utcnow()); r=create_incentive_for_order(s,order('before-final',100,payment_status='PAID'),u)
check('pre-final payment not replayed',a is None and r['status']=='PENDING PAYMENT',r['status'])
s.update_one('incentives',{'_id':r['_id']},{'credit_note_deduction':10,'paid_amount':0})
r=recompute_incentive_totals(s,r['_id']); check('negative net allowed',r['net_payable_incentive']==-5,r['net_payable_incentive'])
s.update_one('incentives',{'_id':r['_id']},{'status':'CANCELLED','credit_note_deduction':0})
r=activate_incentive(s,'before-final',utcnow()); check('cancelled activation',r['status']=='ACTIVE',r['status'])
for alloc in s.list('incentive_allocations',{'incentive_id':r['_id']},limit=100)[0]: s.delete_one('incentive_allocations',{'_id':alloc['_id']})
create_incentive_for_order(s,order('before-final',100),u)
check('retry skips allocation repair',s.count('incentive_allocations',{'incentive_id':r['_id']})==0,0)
lines=build_incentive_lines(s,order('currency',200,lines=[{'category_id':'blankets','line_total':200,'master_final_total':100}]),u)
check('display base selected',lines[0]['incentive_amount']==10,lines[0]['incentive_amount'])
lines=build_incentive_lines(s,order('rounding',.2,lines=[{'category_id':'blankets','line_total':.1},{'category_id':'blankets','line_total':.1}]),u)
check('rounding residual',[x['incentive_amount'] for x in lines]==[.01,0.0],[x['incentive_amount'] for x in lines])
s.insert_one('incentive_rules',{'recipient_role':'user','category_id':'blankets','rule_kind':'maximum','rate':2,'active':True})
v=resolve_incentive_configuration(s,recipient=u,client_type='DEALER',category_id='blankets')
check('legacy max exemption',v['rate']==5 and v['maximum_rate']==5,{'rate':v['rate'],'maximum':v['maximum_rate']})
s.update_one('users',{'_id':'m'},{'active':False})
r=create_incentive_for_order(s,order('inactive',1000,manager_id_at_creation='m'),u)
check('inactive manager included',r['gross_incentive_amount']==75,r['gross_incentive_amount'])
app=Flask('audit-probe'); routes._store=lambda:s; routes.current_user=lambda:{'_id':'sa','role_id':'superadmin'}; routes.audit=lambda *a,**k:None
s.insert_one('incentives',{'_id':'payprobe','gross_incentive_amount':10,'net_payable_incentive':10,'status':'CANCELLED','paid_amount':0})
with app.test_request_context(json={'paid_amount':100}): routes.pay_incentive.__wrapped__('payprobe')
row=s.find_one('incentives',{'_id':'payprobe'})
check('cancelled overpay accepted',row['paid_amount']==100 and row['status']=='PAID',{'paid':row['paid_amount'],'status':row['status'],'remaining':row['remaining_amount']})
with app.test_request_context(json={'paid_amount':1}): routes.pay_incentive.__wrapped__('payprobe')
row=s.find_one('incentives',{'_id':'payprobe'}); check('payout total can decrease',row['paid_amount']==1,row['paid_amount'])
views=routes._internal_allocation_views({'_id':'view','incentive_lines':team['incentive_lines'],'paid_amount':5,'credit_note_deduction':3},{'role_id':'superadmin'})
check('recipient paid duplicated',sum(x['paid_amount'] for x in views)==10,[{'gross':x['gross_incentive_amount'],'net':x['net_payable_incentive'],'paid':x['paid_amount']} for x in views])

lines=build_incentive_lines(s,order('negative-residual',.4,lines=[{'category_id':'blankets','line_total':.1} for _ in range(4)]),u)
check('negative rounding residual',lines[-1]['incentive_amount']==-.01,[x['incentive_amount'] for x in lines])
s.update_one('users',{'_id':'u'},{'incentive_rates':{'blankets':100}})
s.update_one('users',{'_id':'m'},{'incentive_rates':{'blankets':100}})
r=create_incentive_for_order(s,order('over100',100,manager_id_at_creation='m'),u)
check('no combined cap',r['gross_incentive_amount']==200,r['gross_incentive_amount'])
print(json.dumps({'passed':len(checks),'checks':checks},indent=2))
```
