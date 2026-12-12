# Moneda commission remediation Batch 8: durable derived-work recovery

Date: 2026-12-11 (Asia/Calcutta). Existing `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit/push/deployment.

## Audit before modification

Read Batch 3, 4A, 5, 6, 7 and relevant lifecycle/ledger/settlement/UI reports.
The Batch 5 filename in the prompt has an extra `remediation-`; the actual
`moneda-commission-batch5-mongodb-transaction-validation-report.md` was used.

| Path | Previous behavior/failure and recovery gap |
| --- | --- |
| `publish_final` -> finalize route | Financial OC/source/commission/allocation/ledger/audit transaction commits, then route creates order version/PDF, archives and ensures canonical PDF. Exceptions become a response document warning. Repeating publication returns early, so it cannot recover missing derived work. A crash between commit and post-commit work loses the intent. |
| `_record_order_version` | Deterministic `<OC>-vNN` ID; existing version returns early, even if an earlier render RuntimeError persisted `pdf=None`. Recovery needs to fill missing derived PDF without recreating snapshots. |
| `archive_version` -> WorkDrive | Best effort; catches provider failures and writes sync-status metadata. No durable commission retry trigger. Existing remote exact-filename lookup/local mapping can recover an upload whose local mapping write was lost. |
| `confirm_receipt` -> confirmation route | Financial receipt/rollup/activation/audit transaction commits, then synchronous email attempt. Failure is logged and an email log says not_sent; repeated receipt confirmation returns early without redelivery. |
| Explicit OC send/resend/status email | Separate user actions after publication; email exceptions return failure and explicit resend exists. No automatic durable failed-delivery record; provider acceptance followed by lost response can duplicate mail on retry. |
| Existing login security outbox | Durable pending rows, conditional claim, lease and bounded delay in a local thread. This establishes a repository pattern; login worker/config and authentication were not modified. |

Stable sources exist: committed final OC/publication ID/version and confirmed
payment ID. PDF/version metadata is derived; financial publication is not needed
to recreate it. Pre-final working-order and quotation emails remain on their
existing paths; publication does not introduce a new automatic customer OC email.

## Mechanism and state model

New `commission_effects` records follow the existing outbox pattern. Each has
an explicit `_id`/idempotency key, effect type, source ID/version, financial
reference, actor ID, correlation ID, state, attempts, last sanitized error,
created/updated timestamps, next retry and processing lease/claim fields.
No message bodies, recipient lists, credentials or financial amounts are copied
into jobs. Handlers reconstruct from authoritative source/version records.

States: `pending` -> `processing` -> `completed`, `retryable_failure` or
`terminal_failure`. Missing sources, changed publication/version/receipt state,
unsupported effects and missing recipients require explicit review and become
terminal. Provider/storage/render availability failures stay retryable. Fixed
error codes are stored; exception strings/provider response bodies are never
stored in job error fields. Retry delay grows exponentially and is capped at
one hour; jobs are not silently discarded or expired after a retry count.

`oc_pdf` and `oc_archive` intents are inserted with the new financial publication
inside its existing `atomic` callback. `receipt_notification` is inserted inside
receipt confirmation. Failure to enqueue aborts that entire financial callback;
no successful financial commit is deliberately accepted without its new intent.
Only IDs/reference metadata are queued inside transactions; rendering, WorkDrive
and mail are outside retrying transaction callbacks.

**Atomic linkage is implemented through the existing session-bearing adapter,
and tested with MemoryStore rollback. It is NOT proved against real MongoDB.**
Batch 5 remains NOT VERIFIED. A compatible server must support the transaction,
including collection availability/creation semantics; unsupported cases fail
closed. No migration/index creation against an existing database was performed.

Explicit OC send/resend/status requests create a new durable notification intent
BEFORE I/O, linked to the existing publication/version. Each explicit user intent
has its own UUID so an intentional resend remains possible. That intent is not
part of the earlier financial commit: it did not exist until the user requested
it. These requests never repeat financial writes. Old publications without jobs
are not automatically scanned/backfilled by this batch.

## Execution, restart recovery and scheduling

The successful request path attempts due jobs immediately, retaining existing
success responses, generated-PDF fields and failure warnings. Repeated financial
requests can attempt existing due derived jobs but never enqueue duplicate
publication/receipt intents. Completed jobs return without external I/O.
Claim/ack storage failures leave the original pending or leased durable row;
request handling reports recovery required rather than assuming rollback of a
financial commit.

Existing Flask CLI is the recovery execution mechanism; no scheduler, background
service or infrastructure dependency was added:

```powershell
# Use the normal approved application environment; this was NOT run on any real database.
flask --app app:create_app recover-commission-effects --limit 50
```

Run from the backend import environment. The command drains only due pending,
retryable or expired-processing jobs, bounds work to 1-1000 jobs, and prints state
counts without payloads. It respects next-retry timestamps. Normal application
initialization still runs when creating the Flask app; startup sequencing was
not changed. Pending jobs survive process restart in Mongo storage and can be
drained by another process. A running approved operator/automation must invoke
the command for unattended failed-job recovery; no periodic production schedule
was installed or claimed. Terminal jobs remain recorded for review, with no
automatic forced replay or source repair.

Claiming uses one conditional update on ID plus due state/time or expired lease.
Each claim has a fresh UUID, a 15-minute lease and incremented attempt count.
Completion/failure updates require the same claim and processing state. A stale
worker cannot acknowledge the new owner's job. Concurrent MemoryStore tests
prove one active claim while the lease is valid. No multi-process Mongo claim
acceptance is claimed.

## Per-effect retry and financial boundaries

- PDF/local version: reuse deterministic version ID and stored snapshot/signature.
  Fill a missing PDF, preserve version history, upsert deterministic canonical
  document ID, and retain generated-document metadata. Stable PDF audit identity
  prevents duplicate audit records on derived retry. Recovery does not recalculate
  commercial prices or commissions.
- Archive: waits until the version PDF exists; calls existing user/customer
  archive logic and requires SYNCED. A helper's swallowed failure/status is now
  an explicit retryable job failure. Existing mapping and filename reconciliation
  are retained. No new provider overwrite semantics were invented.
- Receipt notification: verifies the receipt remains confirmed, reconstructs
  source/customer/salesperson recipients and current configured CC/BCC, and uses
  the existing payment-confirmed request reference. Sent-log ID is deterministic.
- Explicit published-OC notification/status: durable per-intent job reuses the
  stored version PDF where required and original mail service/template. Successful
  log ID is deterministic per intent. Pre-publication callers preserve their
  existing synchronous delivery behavior.

Recovery writes are limited to job/delivery logs, document/version artifacts,
WorkDrive mapping/folder metadata, and final OC PDF-status/reference fields.
It never invokes publish/confirm/approve/pay/reverse or writes accruals,
allocations, settlements, reversals, amounts or balances. Original financial
audits remain; PDF audit is a separate derived-artifact event. Batch 7 signed
authorization, exact idempotency, append-only ledger and customer payout blocks
are unchanged. No notification is treated as payment evidence.

## Provider capability verification and residual duplication

Inspected the current Zoho mail submission and WorkDrive upload/reconciliation
code plus official documentation on 2026-12-11:

- [Zoho Mail send API](https://www.zoho.com/mail/help/api/post-send-an-email.html)
  documents submission fields without an idempotency key. In current code
  `request_id` is a trace/log reference, not a provider deduplication guarantee.
- [WorkDrive upload API](https://www.zoho.com/workdrive/developer/docs/api/v1/upload-file.html)
  documents replacement-as-version or timestamp-renaming behavior for duplicate
  names. Existing code sends override-name-exist=false and reconciles exact names
  and local mapping rows; this is not a provider exactly-once contract.

This is **at-least-once recovery**, not exactly-once external delivery. Mail can
be duplicated if a provider accepts it but the acknowledgement or local completion
write is lost. Remote uploads can race/repeat during uncertain acceptance or
overlapping expired leases. Fixed IDs protect local artifact/financial identity;
they do not eliminate provider acceptance ambiguity. A stale worker may still
finish external I/O after lease expiry even though its job acknowledgement is
fenced. No automatic financial operation is used to resolve that ambiguity.
No live provider send/upload or production topology was tested.

## Files changed

- `backend/app/finance/effects.py` - new durable tracking, handlers, claims/drain/CLI.
- `backend/app/finance/publication.py` - enqueue intents in publication/receipt transactions.
- `backend/app/orders/routes.py` - post-commit attempts and durable explicit published-OC notifications.
- `backend/app/finance/routes.py` - durable receipt-notification attempt.
- `backend/app/__init__.py` - register recovery CLI only; startup order unchanged.
- `backend/tests/test_commission_remediation_batch8.py` - new isolated recovery tests.
- `docs/audit/moneda-commission-remediation-batch8-report.md` - this report.

No frontend, rates, settlement, beneficiary, currency, eligibility or infrastructure
file was changed.

## Validation and baseline

All backend execution uses the Batch 5 offline prelude: dotenv disabled,
Mongo/provider environment cleared, empty Mongo URI, synthetic test keys,
MemoryStore, denied outbound sockets and Temp document paths. Test scripts are
retained in Temp as `moneda-batch8-run.py`, `moneda-batch8-regression.py` and
`moneda-batch8-compat.py`. Pytest flags:
`-q --tb=short --show-capture=no -p no:cacheprovider`.

Focused selection: new Batch 8 tests plus existing commission lifecycle tests.
Broader selection: Batch 8, Batch 7 authorization, settlements, workspace,
lifecycle, ledger and Batches 1, 2, 4A and 6. Compatibility selection: original
central order mail and revision archive tests plus `test_login_email_outbox.py`.

New tests cover failures after commit, durable pending/retry/terminal records,
retry success, idempotent replay, conditional/concurrent claims, expired leases,
restart reconstruction/CLI, sanitized errors, financial snapshot equality,
actual mocked PDF missing-version repair, archive failure/status retry, receipt
mail failure/retry, explicit OC notification recovery, failed acknowledgement,
outbox enqueue rollback, and archive dependency ordering. Restart/claim/rollback
evidence is in-memory/mock evidence, not actual Mongo durability/concurrency.

An initial run had one new fixture error: `example.test` recipients are rejected
by the existing email validator. The synthetic address was corrected to
`example.com`; validation was not relaxed. Subsequent focused runs passed 57
and then 59 cases as coverage grew. Final results follow below.

Compatibility run: **8 passed, 1 failed**. The sole failure is
`test_order_update_is_noop_for_duplicate_payload_and_archives_each_revision_once`,
line 1295: expected customer archive version list, observed empty list. Batch 3
report line 306 explicitly documents this same HEAD baseline failure. It was not
fixed or counted as passing. Existing central mail and login-outbox tests passed.
No new application failure was reclassified as baseline.

## Remaining limits and stop boundary

No live Mongo durability/transaction/claim/failover acceptance, real provider
delivery or production recovery is certified. Jobs can accumulate without a
drain operator/schedule; this batch installs neither production automation nor
new indexes. Collection scale and large PDF/runtime behavior need separate
acceptance. Mail/provider deduplication limitations are explicit above.

Customer payouts remain blocked; no payout, startup repair sequencing, financial
quarantine or deployment safeguard remediation was attempted. No commit, push,
production/VPS access, migration, persistent database mutation, deployment,
branch change, reset, stash, clean or discard occurred. Test mutations touched
disposable MemoryStore fixtures only. Stop after Batch 8.

## Final results and preservation

| Check | Result |
| --- | --- |
| Broad financial/authorization regression | **547 passed**, 241.16 seconds. Includes Batch 7 signatures, settlement/reversal/customer restrictions, lifecycle/ledger and earlier remediation suites. |
| Final focused recovery/lifecycle suite | **62 passed**, 22.02 seconds, including 18 Batch 8 cases and the additional source-reference guard. |
| Existing mail/outbox compatibility | **8 passed, 1 known baseline failure**, 11.46 seconds, described above. |
| Syntax / `git diff --check` | Passed. Existing LF/CRLF normalization notices are not failures. |
| Frontend | Not changed; no frontend rerun required or claimed. |

Broad and focused selections overlap and their totals are not additive. The
broad run began before the last focused handler/CLI refinements and extra cases;
the final focused suite covers that final source. No new application failures
remain in these selections. Other Batch 3 baseline cases were not rerun or
claimed fixed.

The preservation manifest contains **345 pre-existing versionable files**.
None is missing. Exactly four existing paths changed (initializer, publication,
finance routes and order routes); **341 remain byte-identical**. Exactly three
new paths were added: effects module, Batch 8 tests and this report. All earlier
tracked/untracked work, financial implementations, authorization protections,
frontend, reports and unrelated template changes remain preserved.

Final branch **main**, HEAD unchanged, index empty. All changes remain
uncommitted. No branch/history/discard operation or provider delivery occurred.
**Batch 8 completed; no release approval or production recovery claimed.**
