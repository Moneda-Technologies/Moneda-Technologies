# Moneda commission system — Step 5 settlement report

Date: 2026-12-01. Scope: backend settlement eligibility, explicit approval, internal payment recording, linked reversals and recovery obligations. Step 6 UI work has not begun.

## Approved policy and eligibility

The user explicitly selected **“Verified positive receipt plus the existing 30-day due date.”** This preserves activation after a partial confirmed receipt; full customer payment is not required. The existing calculation engine, percentages, recipient scopes, rounding rejection rule and EUR master snapshots remain unchanged.

| Category | Backend eligibility |
| --- | --- |
| Employee commission | Verified managed accrual, intact calculation/allocation/source references, resolvable active frozen recipient, positive confirmed receipt for the same customer/source and currency, matching activation confirmation and existing due date, and current time at or beyond confirmation + 30 days. |
| Manager commission | The same evidence, using the frozen manager recipient. Manager and employee commissions remain additive and separate. Current role changes never reassign earned commission or recalculate rates. |
| Customer bearer incentive | Remains accrued and unavailable: `CUSTOMER_BENEFICIARY_UNVERIFIED` and `CUSTOMER_ELIGIBILITY_POLICY_UNAPPROVED`. The frozen bearer bucket is not a verified payout identity. No employee, manager or bank-beneficiary mapping is invented. |

Cancelled/deleted sources, missing recipients, corrupt snapshots, conflicting receipt amount mirrors, missing confirmation evidence, future due dates and unrepresented legacy paid/deduction/payout/adjustment activity block approval/payment recording. Unknown or historical precision is not reconstructed. Inactive recipients require explicit review rather than receiving a new payout automatically.

Eligibility is checked inside the transaction before both approval and payment recording. Reading a report does not activate, approve or pay anything.

## Financial source of truth and states

The existing `commission_ledger` accrual is retained exactly. Settlement commands append linked movements; they do not overwrite commission amounts, percentages or parent totals. All amounts use exact Decimal strings and the existing precision/sum helpers. No FX conversion occurs. Balances are grouped by recipient category, recipient ID and currency.

| State | Meaning |
| --- | --- |
| ACCRUED | Recorded amount; eligibility has not been established, or a review condition blocks payment. |
| ELIGIBLE_FOR_SETTLEMENT | Eligible amount has a positive unreserved balance. |
| PENDING_SETTLEMENT | Explicitly approved money is reserved and unavailable to another payout. |
| PARTIALLY_SETTLED | Confirmed internal payment exists and an economic remainder remains. |
| SETTLED | Confirmed payment consumes the currently unreserved economic balance. Reversal/recovery amounts remain separately visible. |
| REVERSED | The entire original positive accrual has a linked economic reversal. Original cash-payment history remains visible. |

These labels summarize each entry; the independent amount buckets are authoritative for partial states. Settlement workflow records themselves transition only `PENDING_SETTLEMENT → SETTLED` or `PENDING_SETTLEMENT → CANCELLED`.

For each original accrual:

```text
A = original accrued amount
R = cumulative linked economic reversals (positive magnitude)
S = confirmed cash settlements (positive magnitude)
P = outstanding reservations (positive magnitude)
E = A - R
recovery obligation = max(S - E, 0)
effective settled = S - recovery obligation
remaining available = max(E - S - P, 0), only while eligible and reconciled
```

`eligible_decimal` is the remaining economic accrual E that passes policy; it includes amounts already reserved/paid and is **not** an available-balance field. `available_decimal` alone excludes both reservations and confirmed cash payments. `settled_decimal` preserves actual recorded cash; `effective_settled_decimal` separately shows the amount retained after economic reversal. Recovery is never added to available money or netted against another entry/recipient.

Reports expose accrued, eligible, pending, settled, reversed, recovery, effective-settled and available buckets separately. Nonpositive/unverified accruals cannot be paid. Customer amounts never join employee or manager balances.

## Approval and payment workflow

1. A Superadmin reads balances and receives an opaque `balance_token`.
2. Approval submits distinct accrual IDs (1–100), exact amount, matching recipient/category/currency, the token and an idempotency key.
3. The server locks the selected sources, revalidates authority and evidence, and allocates the requested amount deterministically across the selected entries by creation time and ID. Approval creates a pending settlement plus negative `RESERVATION` movements.
4. A fresh settlement read supplies `state_token`. An authorized explicit payment-recording request supplies a nonempty payment reference, method, nonfuture ISO payment date and idempotency key. Recipient, amount and allocations cannot be edited at this stage.
5. In one transaction, the server claims the unique normalized payment reference, appends positive `RESERVATION_RELEASE` and negative `SETTLEMENT_DEBIT`, and records payment actor/time/date/method/reference and SETTLED status.
6. Explicit cancellation of an unpaid pending settlement requires a reason and fresh token; it releases reservations without recording a cash payment. Original approval remains intact.

This is an internal administrative record of completed payment, not provider verification or an external bank transfer. No bank request, payroll integration or automatic payment was introduced. One payment reference belongs to one settlement; splitting a single bank reference across multiple settlement records is deliberately unsupported.

Partial approvals/payments preserve the full original accrual. For example, EUR 3 accrued and eligible → EUR 2 pending / EUR 1 available → EUR 2 settled / EUR 1 available. Another separately approved EUR 1 settlement can consume the remainder.

## Authorization

Existing payout authority was canonical Superadmin only. That boundary is preserved; ordinary Admin permissions do not authorize commission payout approval, recording, cancellation or reversal. No new role or permission grant was introduced. Every mutation rereads an active actor from storage; stale role claims are rejected. Superadmins cannot approve, record or cancel their own settlement. Ordinary employees cannot approve their own or other payouts.

Direct calls to the command services enforce these rules as well as the HTTP layer. Both `/api` and `/api/v1` registrations use the same services. Strict payload schemas reject extra financial/identity fields, and database facts determine available amounts. Existing GPS, device, session and authentication functionality is unchanged.

## Reversal, cancellation and recovery

A Superadmin supplies an exact positive correction, original accrual ID, reason, fresh balance token and idempotency key. A reversal is capped by the remaining unreversed original accrual. It appends negative `ACCRUAL_REVERSAL` and an immutable reversal record containing reason, actor, timestamp and original references. It never reruns the calculation engine.

Reversing reserved money is blocked: explicitly cancel the pending settlement first. Unreserved amounts can be corrected independently. Missing source/snapshot integrity or unknown legacy financial activity requires review rather than a guessed adjustment.

Before cash payment, reversal reduces the economic balance. After partial/full cash payment, any overpaid amount creates a positive linked `RECOVERY_OBLIGATION`, with related confirmed settlement IDs retained on the reversal record. Example: original 3, cash settled 2, reversal 2 → economic accrual 1, cash facts 2, recovery 1, available 0. No negative available balance, automatic payroll deduction, cross-entry offset or reassignment occurs. Recovery collection/discharge policy and UI remain a later approved decision; this step records the obligation only.

Customer corrections retain the original frozen customer/bearer bucket. This permits a linked liability cancellation without pretending that the bearer has been verified for payout.

Managed incentive cancellation, confirmed receipt voiding and OC archive require all source accruals to be explicitly reversed and all pending reservations released first. All recipient categories are included. The cancellation service itself also enforces the guard transactionally. Original accruals, settlements, audit logs and reversal history remain. Existing paid legacy snapshots remain protected by their previous guards. Source cancellation is still reported as a source-review observation by the Step 4 reconciliation view, even after a fully linked reversal; it is not silently repaired away.

## Atomicity, concurrency and idempotency

- Commands reuse Step 3 `atomic`: Mongo snapshot read concern, majority write concern, primary reads and driver transaction retries. There is no sequential-write fallback. Source locks are acquired in sorted order, sharing the publication/receipt/cancellation lock boundary. Contenders spending the same accrual conflict and must retry/revalidate.
- New ledger movement IDs, approval IDs, reversal IDs and payment-reference claims are deterministic UUIDs protected by Mongo's unique `_id` index. No startup index creation/migration was added.
- Repeating the same successful request with the same key, actor and payload returns the recorded result. Reusing a key for different facts is rejected. Distinct requests against a spent/stale balance are rejected. Payment completion cannot be repeated under another key.
- Balance/state tokens cover the financial projection, movements and workflow records. Stale requests must refresh. Successful retries are resolved before stale-token checking. Tokens are conservative across the entire current financial report; unrelated financial activity may require a refresh.
- Reservation, settlement, reversal, reference claim and audit inserts commit together. Failure rolls everything back. Movement writes are insert-only. Workflow records update only completion/cancellation facts, preserving approval allocations.
- Read projections cross-check expected movement sets against workflow records, amount signs, recipient/currency/source identity, payment-reference ownership, audit linkage, pending bounds and recovery equations. Unknown, missing, extra or inconsistent financial movements quarantine available balances. No repair or cache write occurs.

**Validation boundary:** isolated MemoryStore tests prove serialized in-memory behavior and rollback. Existing transaction adapter contract tests verify session plumbing and fail-closed behavior, not a real Mongo deployment. No development/production database was contacted. A transaction-capable replica set/sharded Mongo deployment must be validated separately before use. The repository's standalone Docker Mongo configuration does not establish that support. Unsupported topology returns sanitized 503 with no success fallback. A duplicate unique-reference race across unrelated sources may also surface as the existing sanitized transaction failure; no partial payout is committed.

## API changes and compatibility

Paths below exist under both `/api` and `/api/v1`:

| Method and path | Purpose |
| --- | --- |
| GET `/commission-settlements/balances` | Read-only entry/account balances, states, reasons, evidence and fresh balance token. |
| GET `/commission-settlements/<id>` | Approval/payment/cancellation facts and fresh state token. |
| POST `/commission-settlements/approve` | Explicit recipient-specific reservation/approval. |
| POST `/commission-settlements/<id>/record-payment` | Internal confirmation of completed payment. |
| POST `/commission-settlements/<id>/cancel` | Release an unpaid pending reservation with reason. |
| POST `/commission-reversals` | Explicit linked economic reversal and recovery obligation. |

Existing `/commission-ledger` and `/commission-ledger/reconciliation` retain recorded-accrual balances and add settlement balances/states to reconciliation. Ledger entries include linked financial movements; the old `RECORDED_ACCRUALS_ONLY` balance basis still describes the original gross accrual view, not payable money.

Existing incentive/payment/credit-note read paths remain. Legacy POST `/incentives/<id>/pay` is rejected with `LEGACY_PAYOUT_DISABLED`; it can no longer arbitrarily overwrite parent paid totals. Legacy credit-note creation/voiding is blocked for managed-ledger commissions with `LINKED_REVERSAL_REQUIRED`: those parent-only deductions cannot safely infer all recipient refund allocations. Existing unmanaged historical credit-note behavior is retained; it is not imported into recipient balances. A broader commercial refund/credit-note allocation policy remains a separate decision.

The existing parent `paid_amount` and frontend payout screens are not updated to masquerade as recipient balances. Step 6 must integrate the authoritative APIs and handle errors/tokens explicitly.

## Files and collections

Step 5 changes only:

- `backend/app/finance/settlements.py` — new projection, authorization, transactional commands, movement graph validation and cancellation guard.
- `backend/app/finance/ledger.py` — recognizes linked movement types and includes financial reconciliation alongside the existing accrual report.
- `backend/app/finance/routes.py` — six settlement/reversal routes; rejects payout bypass; guards cancellation, receipt voiding and managed credit-note mutations.
- `backend/app/finance/service.py` — transaction-safe direct cancellation service with source lookup and linked-reversal guard.
- `backend/app/orders/routes.py` — guard before archiving managed commission sources.
- `backend/tests/test_commission_settlements.py` — new focused tests.
- `backend/tests/test_commission_lifecycle.py` — three existing cancellation tests now perform explicit reversals while preserving their prior history, reactivation and rollback assertions.
- `docs/audit/moneda-commission-step5-settlement-report.md` — this report.

Collections used by future authorized runtime commands:

| Collection | Effect |
| --- | --- |
| `commission_ledger` | Append RESERVATION, RESERVATION_RELEASE, SETTLEMENT_DEBIT, ACCRUAL_REVERSAL and RECOVERY_OBLIGATION; original accrual rows never updated/deleted. |
| `commission_settlements` | New approval record and explicit payment/cancellation completion fields. |
| `commission_reversals` | New immutable reasoned corrections, recovery deltas and related cash settlement IDs. |
| `commission_payment_references` | New unique reference claims; no bank integration. |
| `audit_logs` | Actor, movement, exact amount, currency, source references and timestamp in the same transaction. |
| `orders` / `order_confirmations` | Existing source transaction lock; existing archive behavior after reversal guard. |
| `incentives` / `incentive_allocations` / `payments` | Existing cancellation/void workflow after new guard; no parent settlement totals used or rewritten by new payout commands. |
| `users`, `customers` and calculation snapshots | Read-only identity/evidence; no role/configuration mutation. |

No migration, historical backfill, startup correction, persistent database mutation or external transfer was executed during this task. Test records existed only in isolated MemoryStore fixtures.

## Tests and review

The test harness disables dotenv loading and outbound socket connections, blanks Mongo configuration, uses synthetic credentials/location fixtures and redirects test PDF/upload directories to a temporary folder. No real provider calls or persistent database access are allowed.

- Initial Step 5 focused run: 41 passed.
- Intermediate Steps 2–5 regression: 209 passed after adapting the three cancellation prerequisites and correcting malformed-recipient reconciliation handling.
- Expanded relevant regression: 288 passed, 86 deselected before the final legacy-child-activity guard tests.
- Final focused settlement suite: **68 passed** in 6.05 seconds.
- Final combined relevant regression after the final quarantine-state consistency check: **293 passed, 86 deselected** in 31.23 seconds (the preceding run also passed all 293 checks).

Coverage includes mature partial receipts, not-due/unconfirmed/missing/cancelled sources, unavailable recipients, ambiguous customer beneficiaries, employee/manager/customer separation, unsupported USD history in a separate bucket, exact cents, pending/full/partial payments, cancellation, stale/crafted requests, ordinary Admin/employee denial, Superadmin success, self-approval/payment denial, unauthenticated requests, both API prefixes, legacy payout/credit-note bypass, idempotency conflicts, duplicate references, concurrent approval/payment/reversal requests, rollback injection, linked reversal before/after payment, recovery, missing movement/audit/source integrity and read-only projections.

Relevant regression files: `test_commission_calculation.py`, `test_commission_lifecycle.py`, `test_commission_ledger.py`, `test_commission_settlements.py`, `test_business_restructure.py`, `test_pricing_engine.py`, `test_customer_profile.py`, `test_payment_oc_deletion_flow.py`, `test_order_deletion.py` and the relevant quotation/order/payment/incentive subset of `test_api.py`.

The 86 deselections comprise unrelated API cases and the 15 failures previously reproduced against the pre-Step-2 baseline and documented in the Step 2 report. Those known failures were excluded deliberately, not rerun or claimed fixed. No full unrelated suite, browser acceptance, real Mongo concurrency/failover, production login/payment or deployment was verified.

A pre-Step-5 temporary copy/hash manifest preserved all 21 previously dirty/untracked source, test, template and audit files. Comparison confirmed that only the five intended existing integration/test files changed; Step 2 calculation, Step 3 publication, business logic, existing API/business test edits, all eight prior audit docs and the unrelated quotation template remain byte-for-byte unchanged. AST comparison confirmed that shared-file changes are restricted to the documented integration functions; existing tests retain their assertions with explicit reversal prerequisites added.

## Flow

```mermaid
flowchart TD
    A[Immutable recipient accrual] --> E{Verified receipt and existing 30-day due date?}
    E -->|No / unknown beneficiary| B[Accrued; unavailable with explicit reason]
    E -->|Yes and reconciled| V[Eligible unreserved balance]
    V --> P[Superadmin approval: reserve exact amount]
    P --> R{Explicit payment recording; eligibility rechecked}
    R -->|Success| S[Release reservation + append cash debit; SETTLED]
    R -->|Failure| H[Rollback; reservation retained]
    P --> C[Explicit pending cancellation: release reservation]
    C --> V
    A --> X[Reasoned linked economic reversal]
    S --> X
    P -->|Reserved money must be released first| C
    X --> O{Cash already exceeds remaining economic accrual?}
    O -->|Yes| K[Separate recovery obligation; no automatic offset/deduction]
    O -->|No| N[Reduced available liability; original facts retained]
```

## Remaining acceptance and Step 6 dependencies

- Approve a verified customer bearer-to-beneficiary mapping/evidence policy and customer settlement eligibility before enabling those payouts.
- Define recovery collection/discharge and any commercial refund allocation policy separately; no automatic repayment, deduction, write-off or credit-note inference exists.
- Explicitly review historical precision/unknown financial activity before any future backfill; no guessing or runtime reconstruction.
- Validate transaction-capable Mongo topology, new-collection provisioning where required, real concurrency/failover and operational indexes in a separately authorized environment. Reconciliation scans full financial history; scale/performance and conservative global refresh/quarantine behavior remain operational limitations.
- Append-only is an application write boundary, not newly configured WORM storage/database ACLs. Privileged database modifications require reconciliation; coordinated edits to all evidence are outside this application's tamper model.
- Step 6 must integrate balances, reasons, approval confirmation, fresh tokens, payment recording, reversal and recovery displays. No frontend redesign was started.

Work remains on existing `main`, with an empty index and all changes uncommitted. No commit, push, deployment, VPS access or production access occurred. Stop after Step 5.

Final validation: `git diff --check` passed; new source/test/report whitespace checks passed. HEAD remains `1af03028b1c7784ac428cbc862b485cbb01e5f68`. All 21 pre-Step-5 files are retained; 16 are byte-identical and five have only the reviewed integration/test additions described above. The index remains empty.
