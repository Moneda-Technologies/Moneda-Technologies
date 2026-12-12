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

## Isolated Docker acceptance preflight - 2026-12-12

Stage 1 failed. Stage 2 acceptance was not executed. MongoDB acceptance remains PASS. Trusted target/restore and database-compatible rollback remain NOT_VERIFIED and deferred.

Docker Desktop and Docker client 29.9.3 are installed. Compose v5.7.0 responds. The active desktop-linux context is a local Windows named-pipe endpoint, but its dockerDesktopLinuxEngine pipe is absent. The default context's docker_engine pipe is also absent. Docker version returned client information and failed to reach either server. No alternate podman or nerdctl command was found on PATH.

Observed free space is 25.99 GiB on C and 5.53 GiB on W. Engine storage availability and expanded image sizes cannot be established without a running daemon, so sufficient acceptance capacity is not certified.

GitHub CI run 48948016715 completed successfully for e9237ec0ecaaf95381409ebccb48eadb23fdfefa. Its unexpired artifact is moneda-e9237ec0ecaaf95381409ebccb48eadb23fdfefa-48948016715-1, size 314,571,682 bytes. GitHub reports archive digest sha256:c66298d7e61942fd9dd035c324e7f2c4156d7f0bdff207008e31e0124272dda5. Artifact contents were not downloaded or verified. Image IDs and the release-manifest checksum remain uninspected. This metadata is not release integrity acceptance.

Preflight used local Docker version/Compose/context queries, executable discovery, disk-space queries and read-only GitHub run/artifact/workflow metadata. The deployment workflow remains disabled_manually. No deployment or acceptance test ran.

Required approved nonproduction environment:

- A running dedicated Linux Docker Engine with Compose, reachable client and server, and verified local/isolated context ownership. The existing Docker Desktop Linux engine could satisfy this after approved startup, or an approved disposable Linux host can be supplied.
- Storage for two expanded image sets, original bundles, synthetic database data, backup and restored copies, plus headroom. Capacity must be measured from the actual artifacts and engine storage.
- Bash, Python3, realpath, flock, curl and sha256sum, with the actual controller's application/releases layout, synthetic runtime configuration, reviewed Compose project, existing isolated network and volumes, and baseline backend/frontend services.
- The exact-SHA original bundle, its separately trusted manifest checksum and an accepted prior original bundle for rollback. Production credentials, mounts, accounts and customer/payment records are excluded.

After approved preflight, the existing deferred procedure covers tamper rejection, exact image identity, startup/readiness, locking, synthetic schema/index and financial/job integrity, backup/restore, interruption/recovery and rollback to the prior bundle. None of those outcomes is marked passed here.

Production was untouched. No service was started, database mutated, workflow enabled, commit made or push performed. The unrelated quotation-template edit is preserved. The Git index was empty at preflight. Release-gate configuration and original evidence remain unchanged. Automatic approval review blocked the initial shell-based report update; this document-only patch records the findings without infrastructure execution.


## Concurrent backend startup diagnosis and local correction - 2026-12-12

Release e9237ec0ecaaf95381409ebccb48eadb23fdfefa failed during actual isolated two-worker Gunicorn startup. Both workers ran create_app and ensure_business_logic_schema. Both could read the same absent permission before ordinary insert_one, causing E11000 on permissions._id dashboard.view. The backend exited 3 with OOMKilled=false. This is an application initialization race, independent of memory pressure. The currently loaded original image still contains the defect. No existing container was restarted or recreated and no replacement image was built.

### Affected paths and correction

backend/app/__init__.py calls optional seed, always-run ensure_business_logic_schema, blanket/underpacking/machine catalogue synchronization, commercial-unit synchronization, customer-assignment repair, financial receipt/quotation repair and optional provider/email-worker initialization. Gunicorn's existing two workers and four threads remain unchanged.

The same missing-row then insert pattern existed in permissions, roles, system_migrations, pricing_configurations, categories, products, blanket_bars, blanket_categories, machines, catalogue options/types, app_settings and opt-in synthetic company/user/customer seeding. Atomic insertion alone does not serialize role permission merges or the effects preceding migration markers.

The local source correction is limited to these files:

- backend/app/services/seed.py adds _insert_default using the existing insert-only upsert_one, which maps to MongoDB $setOnInsert. Existing documents and customized permission fields are preserved. The original existing-record reconciliation and one-time migration policies remain unchanged.
- The same file wraps seed, ensure_business_logic_schema and the four catalogue/commercial-unit synchronizers with a shared initialization transaction guard. The guard row is created once in system_migrations under startup-schema-catalog-guard-v1. Each independent initializer writes that existing row first inside publication.atomic. Concurrent snapshots encounter a write conflict and with_transaction retries the complete initializer before its migration reads and writes can interleave. This is per-initializer serialization, not a global transaction around all application startup.
- Only a DuplicateKeyError while creating that guard can be accepted, and only when the reported keyPattern is exactly _id, the keyValue is the expected guard ID and a read confirms that exact guard record exists. Other unique-key errors and missing/unconfirmed conflicts propagate. There is no blanket duplicate-error suppression.
- backend/app/finance/publication.py adds session-aware unset_many to TransactionStore because the existing opt-in seed uses that repository operation. MemoryStore delegates to its existing method; MongoDB uses update_many with the same session. No financial policy or transaction fallback changes.
- backend/tests/test_startup_concurrency.py adds focused unit and explicit opt-in real-replica-set regressions.

Migration markers and their protected changes commit together, with rollback on failure. The guard's revision/timestamps are operational synchronization metadata. Existing role customizations made after a completed migration remain authoritative. Existing canonical catalogue overwrite rules are retained deliberately. Startup now requires replica-set transaction support for these initialization operations, consistent with the application's existing financial startup transaction requirement. Demo/test MemoryStore uses its existing lock and rollback implementation.

Other startup boundaries were reviewed. MongoStore index creation remains outside this guard and retains its existing bounded index retry handling. Customer-assignment repair is update-only. Receipt and quotation repair retain their existing preflight/transaction boundaries. Optional provider/worker setup remains separate. No claim is made that all application startup, external effects or concurrent administrative edits are globally atomic. The full-factory regression exercises the actual startup sequence on two processes.

### Tests and actual results

The final focused run passed 12 tests in 13.36 seconds. It used the unchanged loaded backend image with current app/tests mounted read-only in a separate resource-limited, unprivileged test container on the dedicated acceptance network. It ran pytest backend/tests/test_startup_concurrency.py with no cache provider. The original release container was not used as a test runner. No host production environment file or credentials were mounted.

Coverage includes two missing-permission initializers, insert-only preservation, repeated initialization, customized permission and post-migration role preservation, expected versus unexpected duplicate-key handling, transactional rollback after a controlled schema failure, opt-in seed concurrency and repository unset support, synchronized real MongoDB initializer processes, and two complete application factory processes. Real processes use spawn rather than fork after a Mongo client starts its threads. Full factories use AUTO_SEED=false, synthetic keys and memory rate-limiting to isolate the startup question; Redis-backed limiter acceptance is not inferred from that test. Both factories reached a healthy /health response.

The first replica-set test attempts failed at a fixture assertion comparing the insert method's microsecond/timezone-aware return with MongoDB's stored millisecond timestamps. The test now compares stored records before and after. This did not require changing stored dates or application timestamp semantics. The final synchronized test passed without that mismatch.

The local offline regression selection passed 99 tests, with two integration tests explicitly skipped because the host runner has no test URI, in 45.62 seconds. It includes the new unit tests, receipt-repair and startup-sequencing regressions, business-role behavior, production cleanup/access guards, catalogue pricing and TDS tests. Both skipped integration cases were actually run and passed in the real container test above. No skipped integration result is counted as a runtime pass. No full backend or frontend suite was rerun for this focused Python correction. git diff --check passed.

### Synthetic data and evidence preservation

Real tests used uniquely named moneda_startup_regression_* databases, never moneda_acceptance_bf4434a3. Test databases were retained, including failed fixture-attempt databases. The original acceptance database's complete ordered EJSON snapshot hash matched before and after every final check. No database was deleted, reset or repaired to hide the original failure. Existing synthetic volumes and original failure logs remain intact.

Evidence is retained outside the repository under E:/MonedaReleaseAcceptance/prepared-moneda-acceptance-e9237ec-bf4434a3:

- original-concurrent-startup-failure.log captures the original backend failure.
- startup-regression-final.log retains the first successful full-factory run.
- startup-regression-barrier-final.log retains the final synchronized 12-test run.
- startup-local-regressions.log retains the 99-pass local regression selection.
- acceptance-db-before-startup-regression.sha256 records the original acceptance snapshot.
- startup-source-hashes.json identifies the exact mounted source/test files.

The final complete-factory test database is moneda_startup_regression_4be56baae3a54b65a28814ffe745b8b7. The final initializer test prints its separate database ID in the retained runtime output. Test containers were short-lived and removed after exit; no original acceptance service was removed or restarted.

### Safety and remaining execution boundary

This local correction is validated through mounted source, not a rebuilt or replaced release image. The existing backend remains exited 3 and the frontend has not been started. Validation of a newly built candidate and actual Gunicorn container startup requires separate review/authorization. No acceptance success is claimed for the original failing image and no release-gate status was changed.

Branch remains main and the index is empty. The previous uncommitted report content is retained, with this section appended. The unrelated quotation-template edit is preserved. No commit, push, image rebuild/replacement, existing-container restart, workflow enablement, production/VPS access or payout occurred. Stop after this diagnosis and focused local validation.


## Separate Docker candidate validation - 2026-12-12

The concurrent startup correction passed actual Gunicorn startup in a newly built isolated candidate. The original release image and failed container remain unchanged. No release gate was changed.

Candidate tag: `moneda-acceptance-backend:startupfix-7b3be13dd1f0`. Candidate image ID: `sha256:e1476b28d3be8c11a3247692d0e58926654d88f6c9dd28556931b7af0b8f5e47`. Source-manifest identity: `7b3be13dd1f03e9ff8669d41b61360e9efb9454ff665f6f93a642a9d64c3a334`. Base commit is `e9237ec0ecaaf95381409ebccb48eadb23fdfefa` plus the local uncommitted startup changes. This is a test-only dirty-tree candidate, not the original validated release. A dedicated build context copied 193 selected backend/data/template/brand files from current local source and the existing backend Dockerfile. It excluded environment files, logs, generated runtime data, Git metadata and production exports. Source hashes and image labels identify the exact copied contents. The existing unrelated quotation-template edit was included because this build used the current working tree; that edit was not altered. PDF layout behavior was not evaluated by this startup test.

The intended code diff remains the two initializer/repository source files and the new startup regression test described above. No production configuration or credentials were introduced. No application source was changed during this Docker validation. The Dockerfile CMD remains Gunicorn with two workers and four threads, 120-second timeout.

### Actual Docker test results

| Test | Actual result |
| --- | --- |
| Fresh database | New `moneda_candidate_startup_86668ac1b2` with deliberate synthetic custom permission and role fixtures. No reuse of the earlier partial acceptance database. |
| Two independent application containers | `moneda-startupfix-86668ac1b2-a` and `moneda-startupfix-86668ac1b2-b` launched concurrently against the same fresh database and existing isolated Redis. |
| Gunicorn concurrency | Each container had two live workers, four total, with original image startup command. Both remained running/healthy; no DuplicateKeyError or Worker failed to boot appeared in logs. |
| Backend health | Both /health responses reported status healthy, MongoDB connected, indexes_ready true and Redis-backed rate limiter. Health was tested inside each container with no host port published. |
| Concurrent defaults | 93 distinct permissions, four roles, six migration/guard markers, 15 products and 61 machines, with matching unique ID counts and expected index inventories. |
| Existing customized data | Existing permission document stayed exactly unchanged. Custom role name/extra fields and installation-specific permission survived initial migration. |
| Repeated startup | One planned restart of candidate A after health passed. Its two workers and healthy status returned. Post-migration role customization and original permission were unchanged, and completed migration markers were identical, excluding the operational guard. Candidate B remained running. |
| Failure handling | No candidate startup failed. No failure-restart loop was used. Build/runtime logs and synthetic database state were preserved. |
| Original state | Original acceptance database canonical EJSON hash matched before/after. Original image tag still resolves to its original ID. All six original bundle file hashes match. Original backend remains exited with code 3 and OOMKilled=false. |

Both candidates are left healthy/running for inspection, using dedicated test PDF/upload volumes, the existing isolated network, a fresh synthetic database and Redis DB 2. The original prepared frontend was not started. No original service, database or volume was recreated, reset, removed or repaired. No Docker cleanup or prune was performed.

### Evidence and remaining scope

Evidence directory: `E:/MonedaReleaseAcceptance/prepared-moneda-acceptance-e9237ec-bf4434a3/candidate-startup-82cf24b3`. It contains build.log, candidate.iid, identity.json, source-manifest.json, candidate-image.json, test-candidate.py, runtime.log, runtime-results.json, original-db.sha256, original-bundle-hashes.json, both application logs and pre-repeat logs. The test harness contains the exact Docker commands and bounded readiness checks. Candidate image labels record the base commit and full source identity.

This validates the local startup fix in an actual separately built image with two Gunicorn workers and Redis. It does not establish immutable release-bundle acceptance, backup/restore, controller lock/interruption behavior, prior-image rollback, production TLS/login/provider behavior or PDF layout. Full financial regression acceptance and release-gate changes were not inferred from backend readiness. No frontend was started and no payout occurred.

No commit or push was made. Branch remains main and the index is empty. The unrelated user edit is preserved, VPS deployment remains disabled_manually, and no production/VPS connection occurred. Stop after this validation.
