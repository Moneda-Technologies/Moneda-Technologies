# Moneda commission system — Step 2 calculation report

Date: 2026-12-01 (Asia/Calcutta). Branch main; base commit 1af03028b1c7784ac428cbc862b485cbb01e5f68. No commit or push.

## Outcome and approved decisions

Implemented a canonical fixed-percentage Decimal calculation path for **new** incentive snapshots. Existing commercial pricing, finalization/payment gates, due dates, settlement endpoints, permissions, UI and stored historical records were not changed.

User decisions during this step:

- **Keep totals; reject ambiguous rounding cases.** No largest-remainder policy was introduced.
- **Preserve existing supported rate scopes for Step 2.** No employee–manager-pair configuration dimension, new configuration API or UI was added.

The Step1 findings still match the checkout. The absent settlement-eligibility state and known lifecycle/payout defects are not addressed by Step2.

## Exact files changed by this step

| File | Change |
| --- | --- |
| backend/app/finance/calculation.py | New pure Decimal parsing, percentage validation, EUR source resolution, fixed-rate arithmetic and recipient-local reconciliation |
| backend/app/finance/service.py | Route new calculation/snapshot creation through that engine; reject unresolved identities/rates/bases; extend existing embedded line/allocation snapshots with exact values/provenance |
| backend/app/services/business_logic.py | Exact percentage validation; opt-in strict selection for new calculations, tied-rule/conflicting-identity/status/scope/date checks; preserve normal configuration priority and date policy |
| backend/tests/test_commission_calculation.py | 72 new focused checks, including parameterized cases |
| backend/tests/test_business_restructure.py | Update one obsolete missing-configuration assertion: fail before saving instead of silently zero |
| backend/tests/test_api.py | Update one obsolete missing-category assertion: fail before saving instead of silently zero |
| docs/audit/moneda-commission-step2-calculation-report.md | This completion/evidence report |

The Step1 implementation plan was not edited. The five prior investigation/Step1 documents and pre-existing templates/quotation/quotation.html change are retained unchanged. No frontend, pricing engine, quotation/order route, customer CRUD, auth, permissions, repository schema, deployment or migration file was modified.

## Canonical calculation flow

1. create_incentive_for_order first finds an existing order_id/oc_id snapshot and returns it without reading current rates or recalculating it.
2. For a new record, resolve the converter by created_by_user_id. A missing explicitly referenced converter cannot be replaced by the passed salesperson. The historical no-creator-ID helper compatibility path can still use the supplied recipient.
3. Preserve creator branches: user → creator plus connected manager; manager → own creator commission only; Admin/Superadmin → no internal commission.
4. Missing connected manager, self-as-manager/duplicate recipient, unsupported role or conflict between stored/current creator roles fails calculation. Role-time ambiguity is rejected rather than inventing a rate-effective-date policy.
5. build_incentive_lines calls the existing configuration resolver with strict=True. It retains customer/product/category/client/person/default priority, legacy category maps, default rules, allocation_type and existing maximum compatibility semantics.
6. Build Decimal inputs per recipient and stable source product-line ID, using authoritative EUR commercial snapshots.
7. calculation.calculate_lines computes exact base × rate /100, one recipient at a time. It returns bases, rates, exact amounts, rounded line amounts, recipient total, currency, rounding policy and engine version.
8. Customer incentive calls the same arithmetic engine with its own order-level EUR base and configured bearer percentage. Its line/allocation stays separate from internal parent gross.
9. Before persistence, all required identity/configuration/base/currency/line uniqueness validation has completed. New parent gross is the exact Decimal sum of internal calculated line amounts. Child allocations reuse these calculated snapshots rather than recalculate money.

There is no progressive/tier/turnover logic, automatic rate escalation, common employee/manager pool or manager deduction from employee commission.

## Percentage resolution and compatibility

New calculation rejects NOT_CONFIGURED/missing rate instead of silently assigning zero. Explicit ENABLED0% and DISABLED are supported opt-outs. An unresolved manager percentage does not reuse the employee's percentage.

Existing 0–100%/0.5-step internal validation is preserved; it is not a newly imposed cap. Customer 0.5–20%/0.5-step validation remains unchanged. Exact parsing rejects false/true, nonfinite values and decimals that would previously round to a valid half-step during float conversion.

Legacy nonzero category maps remain overrides/allow-lists. Existing **all-zero legacy maps remain empty migration sentinels** and may resolve a configured persisted rule; without any actual configuration, calculation fails. Deliberate zero-rate behavior should use the existing explicit configuration/disabled mechanism, not an ambiguous seed sentinel.

Strict selection rejects same-specificity/same-timestamp ties rather than selecting arbitrarily. Existing newest-timestamp selection within a scope remains; effective-date evaluation remains at the existing calculation stage. No new backdated rate policy was added. Unsupported basis labels are rejected; no margin/quantity formula is guessed.

Existing configuration actor permissions are unchanged: individual configuration remains Superadmin-controlled; permission-based generic rules remain available under the existing policy. This step does not expand ordinary Admin authority. Legacy read/rate helper functions remain available; all newly created monetary allocations use the new engine.

The same manager can still have distinct supported customer/product/category/client/allocation-type configurations. Different rates solely by connected employee would need a new scope and is intentionally excluded following the user's answer.

## Decimal, precision and reconciliation

- Parse int/string/Decimal using Decimal(str(value)); reject missing/nonfinite/invalid/bool values. Legacy BSON/JSON float inputs are interpreted by their decimal spelling, never Decimal(float); no new monetary arithmetic uses binary float.
- Preserve unrounded input bases through multiplication; do not round a fractional base before calculating its percentage.
- Existing supported currencies are EUR, USD and INR, all with two fractional digits. Unknown currencies including JPY/KWD are rejected, not given invented precision. New commission snapshots remain EUR.
- ROUND_HALF_UP sets the recipient total from the sum of exact line commissions. Lines round to the same precision.
- Preserve the existing recipient-local last-line residual rule only when it conserves the recipient total and does not create an opposite-sign allocation or any nonzero amount on an exact-zero line.
- Four .10 EUR lines at5% are rejected because the old residual would create -.01; no guessed redistribution is performed. Two .10 lines remain .01 and .00, total .01, under the existing safe rule.
- Signed negative bases stay signed; no refund/reversal workflow or positive allocation is fabricated. Mixed-sign calculations are validated by the same sign/reconciliation rule.
- Employee and manager are calculated independently. A residual is never transferred between recipients.
- Currency totals and internal parent summation use Decimal with sufficient local precision for large values.

Existing numeric snapshot/API fields remain numeric compatibility mirrors at serialization, not arithmetic inputs to the new engine. Exact string fields in the same snapshots preserve the canonical amounts, rates and unrounded results. This avoids introducing a second collection/system or changing legacy API types. Existing report/settlement readers still consume legacy numeric fields; their float precision/ledger issues are deferred and not claimed fixed. Exact strings cannot recover precision already lost by older commercial/storage code before this engine receives an input.

## Currency-base behavior

Verified source basis: pricing.engine.calculate_line/with_display_currency persist master_final_total/master_total in EUR; compatibility line_total is selected display currency. No new FX lookup or exchange-rate policy was introduced.

Internal base precedence: master_final_total → master_total → legacy line_total/total/amount **only when the available currency context is EUR**. A non-EUR line without master EUR values fails; it is not converted using today's rate or treated as EUR.

Customer base preserves order-level semantics (including transport where present): net_total_eur → total_eur → master_totals grand/net → eur_totals grand/net → EUR totals grand/net → EUR order_amount → legacy EUR line sum. Adding eur_totals corrects the verified omission of the modern authoritative field. Non-EUR records without an EUR order aggregate are rejected rather than substituting an item subtotal that could omit freight.

Legacy records without currency fields retain their established EUR interpretation. Explicit unsupported currency/master-currency values fail. Ambiguous currency records need approved source evidence; no stored record is repaired.

No prices, discounts, taxes, transport values, line amounts, exchange rates, order totals or quote documents are rewritten.

## Snapshot/history protection

New embedded line/allocation snapshots retain recipient ID/type/role, source line reference and category/product, exact base, percentage, EUR currency, exact rounded/unrounded amount, calculation timestamp, engine version, rule ID, configuration fingerprint and available configuration update time. Existing field names and numeric aliases remain.

Parent includes exact internal gross and engine/currency metadata. Customer uses the same source/provenance conventions while remaining a separate CUSTOMER allocation.

A configuration fingerprint identifies the resolved rate/metadata, not a new mutable policy-version collection. Historical documents are not backfilled or re-rated. Calling create for an existing snapshot returns that snapshot unchanged, even if today's configuration is invalid or the recipient has changed.

## Tests executed

All runs disabled dotenv loading, cleared database/provider configuration, set synthetic test secrets, blocked outbound socket connections, and used MemoryStore/TestConfig only. Temporary PDFs/uploads went to an isolated temporary directory. No development/production database, real mail/OTP, migration, deployed app or VPS was accessed.

| Check | Result |
| --- | --- |
| Initial new focused run | 58 passed,2 failed: test timestamp fixture was overwritten by MemoryStore insert; corrected by freezing synthetic clock |
| Focused run after fixture correction | 60 passed |
| Expanded focused run | **72 passed** |
| Relevant existing regression selection | 57 passed,15 failed,71 deselected |
| Baseline verification of those15 failures using original HEAD service/business modules loaded only in memory | **All15 failures reproduced**,97 deselected; no checkout files replaced |
| Final combined focused + relevant regression selection, excluding the verified baseline failures | **129 passed,86 deselected** in22.29s |
| AST inspection | Six lifecycle functions in finance/service.py and five surrounding business/date/customer functions unchanged |
| Whitespace / preservation | git diff --check and final SHA-256/file-scope checks; no staged changes |

Existing regression files: test_business_restructure.py, test_pricing_engine.py, test_customer_profile.py, test_payment_oc_deletion_flow.py, test_order_deletion.py and the relevant quotation/order/payment/incentive subset of test_api.py. No full unrelated suite or browser build was run.

The15 pre-existing failures are:

- test_business_restructure.py: test_user_cannot_read_or_modify_incentive_configuration (401 versus403).
- test_order_deletion.py: test_superadmin_can_delete_oc_and_lower_roles_remain_denied (401 versus200).
- test_api.py: test_quotation_sequence_and_snapshot_immutability (old quotation-number expectation).
- test_api.py: test_sent_quotation_can_be_resent_without_duplication_and_logs_event (422 versus200).
- test_api.py: test_customer_specific_quotation_sequences_are_independent (403 versus200).
- test_api.py: test_user_can_convert_own_authorized_quotation; test_user_cannot_convert_another_users_quotation_outside_scope (401).
- test_api.py: test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm; test_authorized_admin_can_view_and_record_payment_but_not_confirm (401).
- test_api.py: test_order_confirmation_configuration_is_server_authoritative; test_order_confirmation_rejects_more_than_five_additional_recipients; test_order_confirmation_rejects_invalid_additional_recipient (403).
- test_api.py: test_non_superadmin_cannot_confirm_payment; test_category_incentive_configuration_is_superadmin_only (401).
- test_api.py: test_india_inr_display_creates_eur_tax_free_quotation (403 selecting retired fixture customer).

These failures were not repaired or hidden as Step2 successes. Final deselection includes them plus unrelated API tests.

## Limitations and deferred work

- Missing configuration now blocks new calculation; administrators must explicitly configure/disable it. This is the authorized replacement for silent zero fallback, not a startup migration.
- Unsafe residual cases remain rejected under the user's chosen policy. A future distribution rule needs separate approval.
- Changed creator roles, missing currency evidence or indeterminate configuration need review, not a guessed historical rate.
- No employee–manager-pair override was added.
- New creation still uses the existing preflight and persistence sequence. Snapshot reads stay unchanged; multiworker atomic publication, missing-child repair, lifecycle event ordering and rate changes between preflight/create belong to later steps.
- Settlement eligibility, maturity, payout validation, recipient balance/ledger redesign, receipt void/refund/reversal behavior, historical orphan repair, UI/report/export changes and numeric legacy reader precision remain deferred.
- No new ordinary-Admin configuration permission, slabs, scheduled jobs, migrations or correction commands.
- No production-readiness or live-login/financial correctness claim is made.

Step2 stops here. Do not begin Step3 without explicit authorization.
