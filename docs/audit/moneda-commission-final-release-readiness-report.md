# Commission validation and closure

Authoritative status, consolidated 2026-12-12. Superseded development reports have been removed after their current conclusions and operational guidance were consolidated here. Original runtime output, test comparisons and harness sources remain in [release-acceptance-evidence](release-acceptance-evidence/). Source and test history remain in Git.

## Final status

| Area | Status | Basis |
| --- | --- | --- |
| Commission validation | **PASSED** | Genuine three-member MongoDB runtime evidence and 706 passing commission/baseline checks. |
| Application validation | **PASSED based on retained evidence** | Full backend 1,361 passed, frontend 36 passed, Chromium 29 checks, TypeScript/build passed, deployment tooling 8 passed. |
| VPS deployment | **PAUSED / DISABLED** | Workflow manually disabled, production reviewers configured, main restricted, administrator bypass disabled. The VPS remains off-limits. |
| Isolated container release/rollback/restore acceptance | **DEFERRED** | Sole deferred acceptance item, requiring approved nonproduction infrastructure and separate execution authorization. |

Working MongoDB and intentionally paused deployment are not commission-validation blockers. Commission validation is closed. This document does not initiate another audit or remediation cycle.

## Supported financial policy and safeguards

| Control | Authoritative behavior |
| --- | --- |
| Calculation | Canonical Decimal fixed-percentage calculation. Existing supported employee, manager, customer, product, category and role scopes remain. Employee creator commission and supported direct-manager allocation are separate. No numeric slab engine or employee-manager pair override was introduced. |
| Precision | Exact decimal/string snapshots and currency HALF_UP rounding. Preserve each recipient's rounded total and reject ambiguous or unsafe remainders. No cross-recipient redistribution. |
| Currency | Authoritative EUR basis for invoice/receipt comparison. Display currencies and incomplete records cannot supply guessed FX, amounts or authoritative totals. Advance finalization uses verified full EUR invoice receipt. |
| Internal settlement eligibility | Verified positive confirmed receipt and the existing 30-day due date. Full customer payment is not required for this existing employee/manager rule. |
| Customer liabilities | Separate from employee/manager commission. Customer payouts remain blocked by unverified beneficiary mapping and unapproved eligibility policy. No automatic historical resolution. |
| Snapshots | Published historical calculation facts remain immutable. Publication retry reuses the committed graph and does not rerate or silently invent missing ledger facts. |
| Ledger | Stable accrual/movement identity and exact references. Reversal/recovery append linked records. Settlement preserves original accrual entries. Logical API immutability does not certify protection against privileged direct database edits. |
| Authorization | Reload active Superadmin authority. Self-action denial, actor/action/request/state/recipient signatures with 300-second validity, source locking and conditional lifecycle transitions. Stale or altered requests reject. |
| Retry safety | Identical actor/key/payload returns the committed result. Changed request facts reject. Mongo transactions cover financial updates, mirrors and audit without sequential-write fallback. |
| Receipts and terminal records | Cancelled/deleted sources cannot be resurrected through receipt creation, submission or confirmation. Receipt totals and transitions use authoritative financial evidence. |
| Read compatibility | Legacy OC list/detail reads represent unavailable totals as null/review state, preserving BSON dates. Financial commands reject missing, malformed or conflicting authoritative totals. Reads do not backfill records. |
| Recipient privacy | Explicit allowlisted DTOs and customer/recipient predicates. Legacy parent rows do not expose other recipients' allocations or private payment evidence. |
| Quarantine and archive | Unknown/conflicting financial evidence produces review state and nullable balances. Paid status alone proves neither paid nor unpaid. Archive requires complete known-zero/empty liability or explicit appropriate reversals. Ambiguous records remain held. |
| Startup | Receipt and startup quotation repair preflight precedes financial mutation. Atomic apply revalidates and is idempotent. Required failures stop readiness. Independent index, opt-in seed/schema/catalog/assignment and integration metadata work is not one globally atomic startup operation. |
| Derived work | Transaction-linked PDF/archive/receipt intents, conditional claims, 15-minute leases and claim-bound acknowledgements. Financial commands are not replayed to retry artifacts. External delivery is at least once and can duplicate after ambiguous provider acceptance. |

Administrative settlement/payment records are not proof of an external bank transfer. Finance must approve original-evidence requirements before any future historical correction, beneficiary or eligibility change. Existing financial policy remains unchanged.

## Resolved defects and historical test comparison

Resolved defects included terminal-source resurrection, recipient leakage from legacy incentives, display/EUR receipt comparison, BSON/date read incompatibility, legacy OC unknown-total serialization, incorrect empty/customer-only correction handling, stale authorization confirmation, receipt/startup quotation partial repair, durable derived-work recovery and ambiguous-history false-zero/archive behavior. Their regression tests remain in backend/tests/test_commission*.py and related receipt/order/access tests.

The three later focused failures were invalid fixtures. A quotation referenced a missing customer, and two incentive cases lacked customer relationships and visible recipient allocations. Explicit assigned customers, real device/session fixtures and creator allocations restored the intended positive paths. Foreign-user denial and Superadmin-only confirmation assertions remain.

The 42 older backend failures were classified individually and resolved. Causes included cookie-only sessions, removed demo-customer assumptions, pending employee-device approval, stale quotation prefixes, missing authoritative EUR fields, absent customer rows for mail/archive fixtures, and an archive expectation incompatible with ambiguous incentives. The deletion test now checks a held order's 409 and successful eligible-order deletion separately. No authorization weakening or historical value invention was used. The original failed test IDs and traces remain in [baseline-comparison.json](release-acceptance-evidence/baseline-comparison.json), [backend.txt](release-acceptance-evidence/backend.txt) and [focused.txt](release-acceptance-evidence/focused.txt).

The staged-image test dependency list includes the validated pypdf 6.14.2 used by PDF tests. Actual image execution remains part of deferred container acceptance.

## Validation evidence

Counts describe separate, overlapping executions and must not be added as a unique test total.

| Execution | Result | Evidence |
| --- | --- | --- |
| Earlier complete backend, before catalogue/TDS work | 1,352 passed in 593.22 seconds | [prior-final-backend.txt](release-acceptance-evidence/prior-final-backend.txt) |
| Complete backend including catalogue/TDS | 1,361 passed, zero failed, 724.31 seconds | [current-final-backend.txt](release-acceptance-evidence/current-final-backend.txt) |
| Latest commission and all 42 formerly failing nodes | 706 passed, zero failed, 241.32 seconds | [safe-commission-validation.txt](release-acceptance-evidence/safe-commission-validation.txt) |
| Focused authorization/payment selection | Nine passed; original three failures included | Recorded final focused execution and subsequent 706-case run |
| Frontend unit suite | 36 passed | [frontend.txt](release-acceptance-evidence/frontend.txt), reconfirmed in the final execution |
| Chromium responsive/action fixture | 29 checks passed against synthetic APIs | [browser.txt](release-acceptance-evidence/browser.txt), reconfirmed in the final execution |
| TypeScript and production build | Passed; existing large-bundle warning | [build.txt](release-acceptance-evidence/build.txt), reconfirmed in the final execution |
| Deployment tooling | Eight unittest cases passed | [tooling.txt](release-acceptance-evidence/tooling.txt), reconfirmed in the final execution |

The offline backend runner disables dotenv loading, clears inherited database/integration configuration and blocks outbound sockets. MemoryStore API results remain distinct from genuine MongoDB runtime tests. Source hashes matched the full-suite validated tree during the latest 706-case execution. Commands and original environment metadata remain in [commands.txt](release-acceptance-evidence/commands.txt) and [environment.json](release-acceptance-evidence/environment.json). Historical logs intentionally retain the failures and environment limitations that applied at their recorded times.

## Genuine MongoDB replica-set acceptance

MongoDB 8.0.17 ran as three disposable loopback-only members using user-local binaries and isolated data directories. Real MongoStore, publication.atomic and settlement services were exercised. Synthetic financial fixtures were used; publication document preparation used the fixture callback rather than live PDF/provider generation.

| Scenario | Observed result |
| --- | --- |
| Publication rollback | Exception after real graph creation left original records unchanged and no partial new graph. |
| Concurrent same-key settlement | One deterministic stored settlement and the same successful identity. |
| Concurrent different-key settlement | One reservation succeeded; the competing request rejected without overspending. |
| Authorized duplicate approval/payment | Original committed result preserved with no additional effect. |
| Ledger, receipt and mirror consistency | Receipt-backed eligibility, reconciled balances and unchanged original ledger records for the exercised graph. |
| Natural write conflict | Concurrent snapshot writers retried, final counter 2, callback counts 1 and 2. |
| Transient server error | Real server failpoint returned WriteConflict/TransientTransactionError once; callback retried and one record committed. |
| Unknown commit result | commitTransaction failpoint returned write-concern error 64 with UnknownTransactionCommitResult during settlement. Authorized retry returned the same ID; one settlement existed. |
| Retry exhaustion and abort | Persistent server conflicts produced 120 callbacks over 120.45 seconds, a sanitized 503 and no partial insert/update. |
| Primary election and recovery | Actual stepdown elected another primary and post-election transactions succeeded. An election during an open transaction retried the callback twice and committed one record. |

Output and exact inert harness sources are [mongo.txt](release-acceptance-evidence/mongo.txt), [mongo-harness.py.txt](release-acceptance-evidence/mongo-harness.py.txt), [focused-mongo-runtime.txt](release-acceptance-evidence/focused-mongo-runtime.txt) and [focused-mongo-harness.py.txt](release-acceptance-evidence/focused-mongo-harness.py.txt). Primary elections were actual. Commit and transient-error scenarios used explicit server fault injection. Tests do not establish production topology, durability after machine loss, every historical schema combination or external-provider delivery. No temporary MongoDB process remains running.

## Current deployment controls and deferred acceptance

Read-only GitHub checks confirmed disabled_manually, required reviewers Moneda-Technologies and ADCY245, allowed branch main and can_admins_bypass=false. The API also reports prevent_self_review=false. Required-reviewer configuration permits self-review and does not imply both reviewers must approve. Exact configuration is retained in [safe-deployment-configuration.json](release-acceptance-evidence/safe-deployment-configuration.json). The older [remote-workflow.txt](release-acceptance-evidence/remote-workflow.txt) is historical evidence of the superseded push-triggered workflow.

The current workflow uses manual full-SHA dispatch, exact checkout identity/main ancestry, CI dependencies, same-run immutable image bundles, a separately recorded manifest checksum and loaded/running image-ID checks. Production requires the protected environment and enable latch. CI push validation has no production deployment step. Server locking uses flock and the workflow serializes production runs. Readiness checks backend health, frontend login and image identity with bounded retries.

[moneda-release-gates.json](moneda-release-gates.json) remains consumed by CI and the release controller. Local MongoDB acceptance is PASS. Trusted-target/restore and database-compatible rollback are NOT_VERIFIED because isolated container acceptance is deferred. This does not reopen commission validation or treat the paused VPS as a defect.

An approved nonproduction Linux Docker/Compose target and exact SHA-bound image bundles are required to exercise actual integrity rejection, controller lock contention, application readiness and release/rollback. Both local Docker engine pipes were absent. No production target, credential, deployment or payout was used.

### Retained rollback procedure for separately authorized isolated acceptance

1. Identify the previously accepted source SHA, original same-run image bundle, independently trusted manifest checksum and deployment receipt. Preserve the failed release's previous-images.json and logs/jobs.
2. Retrieve that original bundle and verify file hashes, image IDs and platform. Stop if it is unavailable. Rebuilding an old SHA does not recover the accepted artifact.
3. Establish old/new database/index/snapshot/job/key compatibility, synthetic restore evidence and writer/startup/worker coordination. Application image rollback does not imply database rollback.
4. Use a fresh release directory and the existing controller with the original SHA/hash/project. Apply the same lock, integrity, exact-image and readiness checks. Existing controller paths, volumes and network must match the reviewed target.
5. Compare financial records and durable jobs before/after release and rollback. Do not replay settlement/publication, run down migrations, erase financial history or restore over production as part of this procedure.

Real image transport, container startup, interruption/lock behavior, retained-artifact rollback and restore remain unexecuted acceptance cases. Text image IDs alone do not prove recoverability. Startup metadata mutations and provider-worker compatibility require inclusion in that isolated acceptance.

## Derived-work recovery and operational limits

Recovery uses the existing operator command, invoked only in an explicitly approved application environment from the backend import environment:

```powershell
flask --app app:create_app recover-commission-effects --limit 50
```

This command was not executed against a real application database during validation or cleanup. It drains only due pending/retryable jobs and expired processing leases, bounds work to 1-1000 jobs and prints counts without payloads. Startup initialization still runs when the Flask app is created. A running authorized operator or separately approved scheduler must invoke it for unattended recovery. No production schedule is installed by this work. Terminal jobs remain available for review, and stale claim owners cannot acknowledge a newer lease. Multi-process provider/lease recovery acceptance remains outside the exercised local financial scenarios.

Full-history projection/query and quarantine costs lack representative load evidence. The bundle warning remains. Prior performance budgets and UI proposals were source-based recommendations, not measured acceptance results or approved requirements. No numeric slab redesign, blanket historical repair or unsolicited architecture rewrite is authorized by this report.

## Security and operational documentation retained outside this folder

[Architecture decisions](../ARCHITECTURE.md), [API documentation](../API.md) and the [catalogue/TDS guide](../catalog-tds.md) remain current project references. The old stack review recommended retaining Flask, PyMongo, Vite/TypeScript and ReportLab and using existing service boundaries for incremental changes.

The historical Admin-to-Superadmin escalation was corrected with centralized backend actor/target checks, rejection of crafted bulk/authority fields and atomic role-change audit. Ordinary Admins cannot promote or edit protected Superadmin authority. Existing self-protection and last-active-authority checks apply. CLI provisioning remains an explicitly trusted operator capability. The regression sources are retained in the application test suite.

Security incident and data-recovery evidence remains in [production incident assessment](../security/moneda-production-incident-assessment.md) and [production data dependencies](../security/moneda-production-data-dependencies.md). These preserve dated host-trust findings, MongoDB/files/provider/key dependencies and original security evidence. Neither an empty cache nor sync metadata proves a complete recoverable backup. Any future recovery requires reviewed manifests, remote-file verification, isolated restore and controlled key/grant custody. Old host state is not certified by these local commission checks. No live host or data inventory was refreshed for this consolidation.

Current authentication/device, GPS/IP, Mail/WorkDrive and PDF documentation under docs/ and docs/security/ remains preserved. Tests and source are the current implementation references. Historical investigations and speculative planning no longer duplicate those materials in docs/audit/.

## Repository and evidence handling

Original evidence logs, JSON metadata and harness files remain byte-identical. Scoped Git attributes preserve their bytes; historical .txt whitespace is intentionally exempt while JSON retains whitespace checks. No evidence was normalized, deleted or silently relabeled as passing. Older records are interpreted with the outcome/date distinctions above.

The earlier blocked temporary-directory cleanup remains manual. Known execution-owned directories under C:/Users/athul/AppData/Local/Temp include moneda-acceptance-t71cxdyu, moneda-focused-rs-p8ybdz99 and the documented moneda-commission-ui profiles. Remove only the exact reviewed execution-owned paths after confirming their processes have exited. No recursive cleanup was performed by this documentation consolidation.

The cleanup changes documentation only. The unrelated quotation-template edit remains preserved and excluded from delivery. No application logic, tests, configuration, data, deployment scripts, rates, beneficiary mappings or financial rules are changed. No commit/push of application changes, production access, deployment, workflow enablement or payout is implied by this closure document. Subsequent documentation delivery is reported in the cleanup summary.

Exact previously recorded temporary directory names, each beneath C:/Users/athul/AppData/Local/Temp/:

- `moneda-acceptance-t71cxdyu`
- `moneda-commission-ui-5jd3T7`
- `moneda-commission-ui-JLebwq`
- `moneda-commission-ui-dgvFGr`
- `moneda-commission-ui-fZnBUE`
- `moneda-commission-ui-gOaeyf`
- `moneda-commission-ui-mCzoSM`
- `moneda-focused-rs-p8ybdz99`
