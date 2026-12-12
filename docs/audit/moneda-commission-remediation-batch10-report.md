# Moneda commission Batch 10: evidence-based financial quarantine

Date: 2026-12-11 (Asia/Calcutta). Existing `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit/push/deployment.

## Scope and evidence audit

Read Batch 3, 4A, 5, 6, 7, 8, 9 and calculation/ledger/settlement reports;
traced legacy reads/DTOs, ledger reconciliation, eligibility, signed actions,
linked reversals, direct cancellation and order/incentive archive paths.
The actual Batch 5 filename omits `remediation-`. All observations concern code
and isolated fixtures, not production prevalence or real account balances.

| Category and source identifiers | Evidence / previous treatment / decision |
| --- | --- |
| Verified zero | Modern publication/source/final/parent IDs, engine/version, exact snapshots, complete allocations/ledger, zero amounts and no conflicting paid/adjustment/payout evidence | Existing Batch 2 empty/explicit-zero proof and archive behavior retained. Missing fields or a numeric zero alone cannot establish this proof. |
| Verified outstanding liability | Immutable exact accrual and allocation IDs tied to the source/publication | Existing pending reservation/unreversed accrual guards protect archive. Positive amounts are not silently discarded. |
| Verified recorded payment | Settlement/workflow/payment-reference IDs plus reservation release/debit, actor/date/method and audited movements | Preserved internal payment-record evidence; not a claim of externally verified bank transfer. Partial remainder, reversals and recovery remain unchanged. |
| Ambiguous historical payment | Legacy incentive ID/order or OC reference; PAID status, paid_amount, deductions, payout aliases, missing ledger/payment workflow | Status alone never proves paid or unpaid. Original values remain observations. Existing legacy activity guards block modern commands; new explicit review metadata never returns verified_paid or verified_unpaid. |
| Missing or malformed amount | Invalid/missing exact ledger amount or movement amount | Projection previously used zero placeholders, exposing a false zero-like balance. Now financial observation fields are null and state is REVIEW_REQUIRED; aggregate unknown propagates instead of summing a partial value. |
| Unknown currency | Legacy parent/line currency absent/unsupported; invoice or receipt lacks explicit currency evidence | Explicit review code/unknown state. Settlement eligibility now uses strict invoice/receipt evidence; banking reads remain visible with null comparison balances. No default EUR is assigned to these strict review comparisons. |
| Conflicting currency | Parent versus line snapshots, non-EUR master context, receipt/accrual mismatch, conflicting authoritative invoice sources | Legacy classifier flags explicit currency conflict. Existing strict invoice/snapshot validation and new eligibility check block spending. No FX/normalization or historical total reconstruction. |
| Verified internal recipient | Frozen recipient_user_id, consistent recipient snapshot and existing active user plus intact ledger/source graph | Existing internal recipient identity remains the policy for manual settlement records; this does not assert verified external bank-beneficiary ownership. No new bank verification requirement was invented. |
| Missing/conflicting recipient mapping | Missing user/recipient ID, or a frozen recipient_snapshot._id contradicting recipient_user_id | Missing/inactive user was already ineligible. New explicit mapping conflict/missing labels and eligibility rejection prevent contradictory snapshots being treated as an authorized recipient. No name/email matching. |
| Customer incentive bearer | Frozen customer/bearer technical identity and original customer liability | This is not a verified beneficiary mapping. CUSTOMER_BENEFICIARY_UNVERIFIED and CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED remain blockers. Existing verified linked reversal/recovery can preserve/correct the liability; customer payouts remain disabled. |
| Legacy or orphan allocation | Allocation ID with no verified matching parent/publication, including order_id/oc_id aliases | Old archive guards could bypass unversioned parents or cancel orphan rows after treating missing paid amounts as zero. New archive guard requires verified parent evidence and rejects orphan/truncated allocation sets. |

## Root causes and changes

1. `project` caught invalid accrual/movement amounts and displayed numeric zeros.
   It now returns null accrued, pending, settled, reversed, recovery and effective
   settled observations on invalid amount evidence, with explicit review state.
   `known_total` propagates null into account/workspace aggregates. Eligible and
   available remain zero **execution caps**, not a statement of zero liability.
   Exact existing accruals, legitimate movements and recovery obligations are not
   rewritten or recalculated.
2. `require_reversed` returned early for non-ledger parents. It now refuses
   unverified historical liability/payment evidence and orphan allocation sets
   before archive. Order deletion and direct cancellation use the same guard,
   including order_id/oc_id compatibility. Modern verified-zero and fully verified
   reversal rules remain intact.
3. Eligibility accepted missing receipt currency through a legacy EUR fallback
   and did not recheck authoritative invoice evidence. It now uses existing
   strict EUR policies for both. Conflicting frozen recipient identity adds a
   review reason. Final signed authorization/approval/payment checks consume
   this current projection; no stale-token bypass or new signing scheme.
4. Legacy read derivation could label zero/missing mirrors PAID. Read-only
   legacy totals no longer derive PAID from them. Original stored status remains
   an observed status. Legacy DTOs add review/liability/payment evidence fields
   and keep payable/paid/deduction/remaining values null. Visible scoped gross
   remains an accrual observation, not authoritative liability or spendable money.
5. Banking enrichment/summary could fail the whole read for an unknown invoice
   or use currency fallback in comparisons. It now reuses Batch 6's read summary
   with strict currency evidence, shows workflow status separately from review
   state, identifies ambiguous legacy PAID rows, and returns null unknown invoice
   aggregates. Invalid confirmed receipt totals also return null. Summary basis
   is CONFIRMED_RECEIPTS_ONLY; zero confirmed receipts is not proof of no liability.

## Review visibility, read-only semantics and boundaries

Quarantine is a **computed read-only state**, not a new persistent financial flag,
migration, repair, cache or override. Historical workspace/reconciliation records
carry review_status, reason codes, unknown liability and explicit null verified
paid/unpaid evidence. Original historical amounts/status/currency remain stored.
The existing historical explanation exposes review requirements. Banking tables
and summary cards now explicitly format null/quarantined values as Review required
instead of zero or a fallback invoice amount, and rows show a review status.

The workspace retains existing role/customer/recipient predicates. Its historical
observed_lines are filtered before display; no hidden recipient IDs/amounts or
new raw snapshots/bank details are returned. Legacy finance DTO additions remain
explicit allowlisted categorical metadata, based on visible lines for that DTO.
Reconciliation remains Superadmin-only. Standard users/managers retain only
their established scoped visibility; Admin global customer grants are unchanged.
Banking still uses its existing payment access control and proof-body redaction.

Read tests assert full fixture equality and instrument update/insert/upsert/delete
to reject storage writes. No receipt, ledger, historical snapshot, settlement or
audit value is changed merely by reading. Archive rejection is before financial
mutation. Invalid ledger entries remain present and reconciliation stays incomplete,
not repaired or presented as a reconciled zero.

## Resolution decision and evidence still required

No existing general historical-resolution workflow safely establishes all missing
facts. **No release-from-quarantine button/API or automatic correction was added.**
Changing a displayed status or setting a version field cannot supply the missing
verified graph. A separate authorized decision/process must establish:

- Original invoice/receipt currency and authoritative totals, with conflicting
  sources reconciled through original evidence; an approved FX policy if needed.
- Attributable historical payment/reference/amount/date/recipient evidence;
  absence of a debit or a PAID marker alone is insufficient.
- Original calculation/allocation/source/publication relationships and exact
  precision; no recalculation at current rates as a substitute for history.
- Verified beneficiary identity and destination where required, plus separately
  approved customer eligibility/payment policy. Customer bearer names are not
  an employee account or bank-beneficiary mapping.
- An authorized, auditable correction/resolution procedure preserving original
  values and existing reversals/recovery; none is invented in this batch.

## Files changed

- `backend/app/finance/review.py` - new read-only evidence classifiers/null aggregation.
- `backend/app/finance/settlements.py` - strict evidence, nullable unknown projection and archive guards.
- `backend/app/finance/commission_view.py` - safe historical review DTOs and unknown aggregates.
- `backend/app/finance/ledger.py` - review metadata on retained legacy observations.
- `backend/app/finance/service.py` - direct archive guard, no inferred legacy PAID read state, optional strict read-summary argument.
- `backend/app/finance/routes.py` - allowlisted review metadata, nullable legacy payable values and safe banking review reads.
- `backend/app/orders/routes.py` - pass order identity to common orphan-allocation archive guard.
- `backend/tests/test_commission_remediation_batch10.py` - focused quarantine/evidence tests.
- `backend/tests/test_payment_oc_deletion_flow.py` - three legacy deletion expectations updated for the explicit Batch 10 contract.
- `frontend/src/pages/finance.ts` - Banking review labels and unknown-value display.
- `frontend/src/utils/commission-display.ts` - review-aware monetary display helper.
- `frontend/tests/commission-display.test.mjs` - missing/zero/quarantined display tests.
- `docs/audit/moneda-commission-remediation-batch10-report.md` - this report.

## Tests and baseline comparison

Execution uses the Batch 5 offline prelude (dotenv disabled, Mongo/provider env
cleared, synthetic keys, empty Mongo URI, Temp document paths, MemoryStore and
denied outbound sockets). No actual Mongo/provider call. Temp scripts:
`moneda-batch10-new.py`, `moneda-batch10-focused.py`, `moneda-batch10-regression.py`,
`moneda-batch10-archive.py`, `moneda-batch10-payments.py`. Pytest flags:
`-q --tb=short --show-capture=no -p no:cacheprovider`.

Focused new suite covers unknown/conflicting currency, missing/conflicting
recipient evidence, ambiguous paid/unpaid history, unknown versus zero, legacy
and orphan archive rejection, current/fresh authorization rejection, null
entries/aggregates, hidden-recipient filtering, read writer spies, unchanged
ledger/current verified payment behavior, legacy zero-mirror status and safe
banking review visibility. **23 passed in 2.57 seconds.**

Earlier existing regression selection: **569 passed**, 242.27 seconds. Expanded
selection with then-current new tests: **591 passed**, 228.91 seconds. These
overlap; they are not additive. The latter completed before the final banking
read/summary and legacy regrouping refinements; final focused/payment checks
cover those changes. A final focused combined run is recorded below.

An initial new test incorrectly treated MemoryStore's list as a dictionary, and
an initial API fixture omitted its originating OC (correctly returned 410). Both
fixtures were corrected; no authorization/orphan policy was relaxed.

Three old deletion tests assumed paid_amount=0 or pending status proved an unpaid
legacy liability could be cancelled. They initially failed 409 versus 200 under
the required new policy. Their assertions now explicitly require
FINANCIAL_RECORD_REVIEW_REQUIRED, unchanged source/incentive/allocation records,
and authorized review visibility. This is an intentional changed contract,
**not a pre-existing failure dismissed as baseline**. Valid zero archive behavior
continues to be tested by Batch 2; paid records remain blocked.

Archive suite after those updates: **5 passed, 1 known baseline failure**, 4.67
seconds. The unchanged `test_superadmin_can_delete_oc_and_lower_roles_remain_denied`
still fails at the initial listing 401 vs 200, documented in Batch 3's original
15 baseline cases. It never reaches the archive rule; no session shortcut was added.

Payment/cleanup/updated-deletion selection: **10 passed, 5 known failures**, 14.51
seconds. All five match Batch 3 report lines 328-332 exactly: normal-user allowed
creation 401 vs 201; roles endpoint 401 vs 403; role options 401 vs 200; working
order delete 401 vs 403; payment summary request 401 vs 200. These unchanged auth
fixtures were not rewritten. No unknown finance error was counted as passing.

Frontend `node --test tests/commission-display.test.mjs`: **9 passed** on final
source (6 earlier cases plus 3 review display cases). `npx tsc --noEmit` and
`npx vite build --outDir <Temp output>` passed; 1,606 modules, main bundle
552.34 kB / 144.45 kB gzip. Existing >500 kB warning retained. No browser
acceptance was performed. An initial frontend edit command used the frontend cwd
with repository-relative paths and failed before changing files; its build was
not final validation. The corrected edit and final checks above completed.

## Remaining limits and stop boundary

This is logical evidence quarantine and isolated fixture validation, not a live
historical inventory, monetary repair or resolution approval. No verified FX,
beneficiary, customer payout or historical payment policy was supplied; those
remain unresolved as described above. Customer payouts stay blocked.

Batch 5 real Mongo transaction/concurrency safety remains **NOT VERIFIED**. No
new transaction infrastructure is added. Batch 7 signatures, Batch 8 durable
effects, Batch 9 startup boundaries, append-only ledger and existing verified
reversal/recovery behavior are preserved by regression coverage. No deployment
safeguards or production release work was started.

No commit, push, deployment, production access, persistent database change,
migration/backfill execution, branch creation/switch, reset, clean, stash or discard
operation occurred. All mutations in testing were isolated synthetic fixtures.
Final Git/preservation and test results follow below.

## Final results and preservation

| Check | Result |
| --- | --- |
| Final focused quarantine/settlement/workspace/Batch 2 selection | **258 passed**, 115.16 seconds. Includes all 23 new quarantine tests and verified-zero, customer/reversal and recipient access cases. |
| Broader Batches 1-9/lifecycle/ledger/settlement/reversal/auth/recovery selection | **591 passed**, 228.91 seconds; scope/timing noted above. |
| Payment/cleanup/updated deletion selection | **10 passed, 5 documented baseline authentication failures**. |
| Archive selection | **5 passed, 1 documented baseline authentication failure**; overlaps the baseline above. |
| Frontend | **9 passed**, TypeScript and build passed. |
| Syntax / diff / added-file whitespace | Passed. |

Overlapping selections are not additive. No final focused/new test failed or was
skipped/deselected. Updated deletion expectations reflect the explicit requested
quarantine rule, not an auth bypass or silently weakened financial assertion.
No remaining baseline failure is reported as fixed or passing.

Pre-batch manifest: **351 existing versionable files**, none missing.
**341 remain byte-identical**; the ten existing changed paths are exactly those
listed in the source/test inventory above. Three new files were added (review
module, focused tests and report). All prior tracked/untracked changes remain
present. The existing unrelated template, startup/outbox implementations and
Batch 7 signing code were not changed. Final branch **main**, HEAD unchanged,
index empty. No staging/commit/push/history/discard operation occurred.

**Stopped after Batch 10. Customer payouts remain blocked; no production release
or evidence-resolution approval claimed.**
