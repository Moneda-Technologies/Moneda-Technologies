# Commission validation closed - 2026-12-12

This is the authoritative final status, recorded at the project owner's direction. Earlier release verdicts and blocker descriptions below are retained as historical evidence and are superseded by this closure status.

| Area | Final status | Evidence / disposition |
| --- | --- | --- |
| Commission validation | **PASSED** | Working MongoDB and genuine replica-set evidence retained. The latest commission/backend selection passed 706 tests. |
| Application validation | **PASSED based on retained evidence** | Full backend suite 1,361 passed. Frontend 36 passed, Chromium 29 checks passed, TypeScript and production build passed, deployment tooling 8 passed. |
| VPS deployment | **PAUSED / DISABLED** | GitHub Actions VPS deployment workflow is manually disabled. Production reviewers are configured, main is restricted and administrator bypass is disabled. The live VPS remains off-limits. |
| Isolated container release/rollback/restore acceptance | **DEFERRED** | The sole deferred item requires approved nonproduction infrastructure and separate authorization to execute its acceptance procedure. |

Working MongoDB and the intentionally paused VPS deployment are not commission-validation blockers. Commission validation is complete and closed. The deferred infrastructure acceptance does not reopen this validation work or initiate another audit/remediation cycle.

This closure changes only this report. All existing report content and evidence are preserved below. No tests were repeated and no application code was changed. No commit, push, deployment, production access, payout or workflow enablement occurred. Work remains on main with an empty Git index.

---

# Moneda Calculator - Batch 14 final release-readiness audit

Date: 2026-12-11 (Asia/Calcutta). Existing `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. Audit only.

## 1. Executive verdict

**NOT READY**

Mandatory genuine replica-set transaction evidence and effective production
approval enforcement remain unverified. The local deployment safeguards have
not been exercised through real CI image transport/readiness/rollback acceptance,
and no clean final full-backend run exists. Passing selected tests cannot close
these gates. All three checked-in release prerequisites remain NOT_VERIFIED.

This assessment consolidates actual reports and current source/configuration;
no tests, application startup, workflow, deployment, database or infrastructure
operation was executed in Batch 14. No production readiness is claimed.

The original 2026-12-01 audit already occupied this requested path. Its entire
content is retained verbatim in the historical appendix below, rather than
discarded or silently rewritten. This Batch 14 assessment supersedes its current
status conclusions; the appendix is historical evidence, not another current
verdict or a claim that its tests were rerun now.

## 2. Review coverage and disposition of earlier findings

Reviewed the initial current-state investigation, flowcharts/redesign proposal,
Step 1 audit and plan, Steps 2-6 calculation/lifecycle/ledger/settlement/UI reports,
the original final audit, Batch 1/2 remediation, Batch 3 release validation,
Batch 4A, Batch 5 and Batches 6-13 reports. No Batch 4B report is present; no
success/evidence is inferred for an unavailable report.

Reports are phase-specific evidence. A completion label means work stopped at
its stated scope, not that release gates passed. In particular Batch 13 stopped
without a Mongo runtime, and Batch 12 explicitly left approval and runtime
deployment acceptance unverified.

| Earlier finding | Final disposition supported by reports/current source |
| --- | --- |
| Terminal-source resurrection, legacy recipient leaks, display/EUR receipt comparison (original H1-H3) | Locally remediated in Batch 1; isolated regression evidence and current guards/allowlists/receipt policy present. No live incidence or production fix certified. |
| BSON/date legacy reads and empty/customer-only correction bugs (H4, M1/M2) | Batch 2 normalization/non-mutating reads and verified-empty archive rules present; Batch 10 tightened ambiguous legacy archive protection. Legacy numeric zero is not proof of zero liability. |
| Startup receipt partial repair (Batch 3 R1) | Batch 4A complete preflight and transactional revalidation/apply remain present. Batch 9 also protects startup quotation repair, but independent bootstrap/index mutations remain. |
| Legacy OC list/detail regression (Batch 3 R7) | Batch 6 read projection uses null/review state while mutations keep strict totals. Original failing origin/read test reported passing. |
| Confirmation silently replaced with fresh token (original M3 / Batch 3 R4) | Batch 7 actor/action/request/state signatures and refreshed final confirmation are present; local tests/browser contract checks reported passing. Actual Mongo conflict behavior remains unverified. |
| Lost post-commit work | Batch 8 transaction-linked intents and derived-work recovery CLI present; external duplicate delivery and manual drain requirements remain explicit. |
| Ambiguous history and false zero balances | Batch 10 computed quarantine, nullable aggregates, review display and archive guards present. No historical correction or general evidence-resolution workflow was invented. |
| Automatic deployment on main | Removed from local deploy workflow by Batch 12; ordinary push/PR jobs validate only. GitHub activation/settings and old queued/server entry points were not verified. |
| Real transaction acceptance (H5 / Batch 3 R2) | Still open. Batches 5 and 13 produced no actual replica-set runtime evidence. |
| Projection scale, large bundle, unrelated template typo | Not remediated here. Full-history query/token/quarantine cost lacks representative load evidence; bundle warning and preserved unrelated template edit remain outside this audit's fix scope. |

## 3. Financial safeguards assessment

Evidence labels: **reported isolated tests** means prior MemoryStore/unit/mock or
synthetic HTTP/browser fixtures, not genuine database or provider validation.
**Current code inspection** establishes implementation presence, not runtime
correctness under production races, failures or data volume.

| Area | Current control / approved behavior | Evidence and practical limit |
| --- | --- | --- |
| Calculation | Canonical Decimal fixed percentages using supported existing rate scopes. Employee creator owns commission with additive direct-manager allocation; manager creator has its own supported branch. No numeric slab policy was invented. | Step 2 reports 72 focused cases; later calculation/lifecycle regressions. Not a review of actual account configuration or amounts. |
| Precision/rounding | HALF_UP currency precision, adaptive precision sums, exact string snapshots; sign-safe recipient-local remainder preserves totals and rejects ambiguous/unsafe cases. No largest-remainder redistribution or cross-recipient transfer. | Calculation code and reported exact/large/remainder tests. Does not certify every possible amount/history. |
| EUR and reconciliation | Persisted authoritative EUR basis; strict financial comparison rejects missing/conflicting invoice or receipt evidence. No guessed FX. Display totals cannot override authoritative EUR masters. | Batch 1 exact/EUR tests; Batch 6/10 read-versus-command tests. Unknown readings use null/review; no currency backfill. |
| Employee/manager configuration | Existing supported individual/customer/product/category/customer-type/role/allocation scopes and ceilings retained. Snapshots record rate/source/version; missing configuration fails rather than defaulting a new entitlement. | Initial audit/Step 2 contract and later tests/code. No live rate or hierarchy signoff; no employee-manager pair override added. |
| Customer separation | Customer bearer liability stays separate from internal employee/manager totals and actual verified payment identity. Customer payout remains blocked. | Step 5/Batch 2/10 denial and separation tests; current beneficiary/eligibility reasons present. No verified customer payout beneficiary/policy exists. |
| Historical snapshots | Final OC/commission publication snapshots are immutable facts. Existing publication retries validate/reuse the committed graph rather than re-rate, recalculate or silently fill missing ledger entries. | Lifecycle/ledger tests and source inspection. No historical inventory/backfill/migration was performed. |
| Append-only ledger | Stable accrual/movement identities, exact source references and reconciliation; reversals/recovery append linked records and preserve accruals. | Ledger/settlement/reversal fixture tests. Logical API protections are not DB-level immutability or protection against privileged direct edits. |
| Settlement authorization | Fresh stored active Superadmin, self-action denial, signed 300-second actor/action/request/state/recipient evidence, source locking and conditional status/version/updated_at transition. | Batch 7 reported 119 focused passes and 29 synthetic Chromium checks; current code present. Environment clock/key management and real cross-worker Mongo behavior unverified. |
| Duplicate retries | Identical actor/key/payload can return the original committed result without another effect; changed request/key/action/actor and stale signatures reject. Payment references/reservations prevent re-spending under existing transaction boundary. | Fixture retries/concurrency tests. An uncertain Mongo commit cannot be assumed rolled back; runtime duplicate/conflict/failover acceptance is absent. |
| Receipts/mirrors | Confirmation/activation/source mirrors/audit share financial command transaction. Advance uses full verified EUR invoice payment; existing positive confirmed receipt plus 30-day maturity remains employee/manager settlement policy. | Lifecycle, Batch 1/4A/7/10 evidence. Read projection does not manufacture amounts. Actual server atomic rollback not proved. |
| Quarantine | Computed explicit unknown/conflicting currency, recipient and historical payment review; null invalid balances and unknown aggregate propagation. Paid status alone establishes neither paid nor unpaid. Original observations remain stored. | Batch 10 23 new tests and 258 focused combined passes; code/read writer-spy evidence. Not a production census or approved historical resolution. |
| Archive | Known complete zero/empty or appropriately reversed liability proof; outstanding, missing/conflicting legacy and orphan allocation facts block archive. | Batch 2 verified-zero/reversal tests and Batch 10 changed-contract legacy rejection tests. Three old deletion expectations were intentionally changed, not dismissed as baseline. |
| Role/recipient privacy | Existing customer/access predicates and explicit DTO allowlists, scoped visible lines and private payment-proof handling retained. | Batch 1/workspace/Batch 10 fixtures. No live access review; known stale auth fixtures still fail in broader baseline selections. |
| Startup | Complete receipt and startup quotation preflight plus local atomic apply; required failure stops factory; optional login worker runs last with observable failure. | Batch 4A/9 tests. Index, opt-in seed/schema/catalog/assignment and some integration metadata changes remain independent, partially mutating on later failure. No global atomic startup claim. |
| Derived work | Durable transaction-linked PDF/archive/receipt intents, conditional claims, leases, deterministic local IDs and manual recovery CLI. No financial command replay for artifact retry. | Batch 8 62 focused / 547 broader reported passes. Real durability, lease races, WorkDrive/mail and provider acceptance ambiguity unverified; at-least-once external delivery can duplicate. |

No new financial policy is approved by this audit. Verified internal payment
records are administrative records, not proof of a bank transfer. Customer and
ambiguous record restrictions are safe feature boundaries; readiness does not
require enabling customer payouts or guessing a historical resolution.

## 4. Deployment safety: Batch 11 versus current Batch 12 files

Inspected actual local `.github/workflows/deploy.yml`, `ci.yml`, `deploy.sh`,
Dockerfiles/runtime Compose, backend release-check entry point and release
manifest/gate verifier. These remain uncommitted local definitions.

| Control | Verified local definition | Not verified / required acceptance |
| --- | --- | --- |
| Main push/PR | ci.yml has push main, pull_request main and workflow_call; deploy.yml has workflow_dispatch only. Push-to-main no longer directly deploys in this local definition, including docs-only pushes. | Installed GitHub workflow and previously queued/remote legacy deployments not inspected or disabled. No push occurred. |
| SHA targeting | Required full lowercase SHA, exact checkout/HEAD equality and main ancestry; manual workflow restricted to main ref. | No actual Actions execution/server-side acceptance or released candidate/artifact. |
| CI | Full backend test directory in isolated built image; frontend unit/TypeScript/build; release unit tests, syntax and diff checks; required job dependencies; no test exclusions or fake success. | Full current backend not rerun/green. Known baseline debt likely blocks CI; actual image build and CI run not performed. |
| Immutable artifact | Same-run saved images, exact image IDs/source SHA, file manifest and separate trusted manifest checksum; receiver checks hashes before executing bundled tooling and compares loaded/running IDs/platform. No server branch reset/rebuild. | Docker build/save/load, GitHub upload/download/retention and SSH/Compose pipeline not exercised. Hash integrity is not independent attestation or runner/host trust proof. |
| Deployment locks | moneda-production concurrency, cancel-in-progress false; server flock; fresh release directory and exclusive receipts. | Real overlapping/timeout/interrupted deployment and manual-controller tests not performed. Cancellation does not prove remote work stopped. |
| Readiness | Bounded backend healthy JSON/frontend login probes plus image identity checks, no automatic DB rollback. | No actual target test, HTTPS/Chrome acceptance, financial readiness or rollback proof. Health cannot establish transaction capability. |
| Rollback | Batch 12 runbook identifies original retained artifact/SHA/hash/receipt, uses fresh directory and reviewed compatibility/writer coordination. Prior image identities captured. | No known-good artifact/restore/compatible rollback rehearsal proven; text/image IDs alone are not a recoverable release. No automatic rollback workflow. |
| Approval | production environment reference and repository PRODUCTION_DEPLOYMENT_ENABLED latch; job requires successful validation and evidence gate. | Required reviewers, plan support, bypass/self-approval restrictions and actual variable/secrets/settings are **NOT VERIFIED**. Environment name/latch is not evidence of approval enforcement. |
| Release evidence | JSON explicitly contains NOT_VERIFIED/null for Mongo acceptance, trusted target/restore and DB-compatible rollback; verifier rejects unpassed/missing evidence. | A future PASS/file must reflect reviewed genuine evidence, not a checkbox bypass. No real gate is closed by the existence of this JSON. |

Repository administrator configuration still requires separate authorization:
production protections/reviewers and main policy, production-scoped SSH secrets
and independently verified host key, actual Compose project variable, appropriate
required checks, and only then a reviewed enable-variable decision. Infrastructure
must establish trusted target/configuration, matching existing network/volumes,
runtime/tool/platform compatibility and retirement of unsafe old entry points.
None of those settings or server contents was changed or certified here.

## 5. MongoDB transaction safety

**Status remains NOT VERIFIED. No genuine isolated replica-set evidence exists
in the reviewed record.** Batch 14 did not provision, install, connect or test.

Batch 13 rechecked availability: local Docker engine named pipe missing; no
Mongo server/shell/tools on PATH, standard installation or bounded portable-cache
locations; no safe declared disposable replica-set infrastructure. It stopped
before runtime validation. Compose's standalone Mongo is unsuitable, and historical
production topology documents cannot be borrowed as a test endpoint or proof.

| Required scenario | Genuine replica-set evidence | Final status |
| --- | --- | --- |
| Atomic transaction rollback of financial graph | None; MemoryStore injected rollback only. | NOT VERIFIED |
| Concurrent settlement / duplicate financial transition prevention | None; in-process fixture lock/thread tests only. | NOT VERIFIED |
| Identical authorized duplicate retries on Mongo | None; synthetic application replay evidence only. | NOT VERIFIED |
| Real transaction conflicts, retry bounds and reconciliation | None; adapter/fake-session tests and inspection only. | NOT VERIFIED |
| Conditional receipt/settlement and ledger/mirror consistency | None on a real replica set; fixture consistency tests only. | NOT VERIFIED |
| Primary failover, transient errors and uncertain commit | No actual stepdown/election/acceptance-loss experiment. | NOT VERIFIED |
| Authorized isolated topology identity | No runtime members/primary/version/hello/session/transaction captured; no replica set used in Batch 13. | NOT VERIFIED |

Current code uses snapshot read concern, majority write concern, PRIMARY reads,
sessions/with_transaction and no sequential financial fallback. These are necessary
implementation choices, not acceptance evidence or certification of bounded retry
behavior, durability, cross-worker safety, collection provisioning or failover.

## 6. Consolidated reported test evidence

The following are **reported prior executions**, not tests rerun in Batch 14.
Selections overlap and often grew during a batch; counts must not be added into
a purported unique grand total or used as a final-tree full-suite pass.

| Phase/report | Focused / broader evidence | Boundary or failures |
| --- | --- | --- |
| Initial investigation / Step 1 | Initial 18 isolated characterization assertions; Step 1 documentation only. | No app/Mongo/provider runtime; planning is not completed implementation. |
| Step 2 calculation | 72 focused; 129 selected combined passed, 86 deselected. | 15 older baseline failures reproduced separately; approved rounding rejection/rate scope preserved. |
| Step 3 lifecycle | 45 focused (including 2 mock adapter/session contract cases); 170 selected passed, 86 deselected. | No real transaction acceptance. |
| Step 4 ledger | 51 final focused; 219 earlier selected passed, 86 deselected. | Late malformed-reference focused fixes not equivalent to a fresh entire-suite pass. |
| Step 5 settlement | 68 focused; 293 selected passed, 86 deselected. | Fixture rollback/concurrency; no real payout/provider/Mongo. |
| Step 6 UI | 135 affected backend passes; 397 earlier selected passes, 86 deselected; 27 Node tests, TypeScript/build, 27 synthetic Chromium checks. | 15 baseline failures explicitly rechecked; not live financial UI acceptance. |
| Original final audit | 400 selected backend passes; 15 baseline failures; 27 Node and 27 synthetic browser checks; TS/build. | Independent probes found H1-H5/M1-M4 despite passing selection; historical appendix retains details. |
| Batch 1 | 83 new checks; 87 focused including older deletion tests; 483 selected passes, 86 deselected. | 15 documented failures reproduced; old deletion expectations later superseded intentionally by Batch 10. |
| Batch 2 | 151 focused; 634 selected passes, 86 deselected. | 15 known failures reproduced; date/empty/customer correction evidence. |
| Batch 3 | **Latest reported full backend:** 1,131 passed, 43 failed. Untouched HEAD: 646 passed, 42 failed. Also 486 focused passes. | 42 shared failures matched; additional R7 and separate startup R1 probe. Full run predates Batches 4A-13. It is not a current full-suite result. |
| Batch 4A | 35 new focused passes; 679 passed, 1 failed, 86 deselected. | Receipt-session 401 vs 201 baseline. Separate 17 failures preserved original 15 + receipt failure + then-unfixed R7. |
| Batch 5 | 277 isolated regression passes. | All real Mongo scenarios NOT RUN. |
| Batch 6 | 51 final focused; 563 earlier combined passes. | Original R7 test passed. Broad run included first 41 new cases; remaining cases final-focused only. |
| Batch 7 | 119 final focused; 527 broader passes; 33 Node tests, TS/build, 29 synthetic Chromium checks. | Broader run started before last focused cases/final issuance refinement. No Mongo acceptance. |
| Batch 8 | 62 final focused; 547 broader passes. Compatibility 8 passed/1 known archive-fixture failure. | Broader run predates last focused changes. No real DB durability, provider deduplication or deployment. |
| Batch 9 | 63 final focused; 566 broader passes. | Broader run predates final startup refinements/test additions. Independent metadata bootstrap risk retained. |
| Batch 10 | 23 new cases within 258 final focused passes; 591 broader passes. Payment/cleanup: 10 passes/5 baseline failures. Archive: 5 passes/1 overlapping baseline failure. | Broad run predates last banking/DTO refinements; final focused/payment checks cover those. Three deletion expectations intentionally updated, not misclassified as baseline. |
| Batch 10 frontend | 9 display tests, TS/build. | No Banking browser acceptance. Existing >500 kB warning retained. |
| Batch 11 | Report/diff/preservation validation only. | No new runtime tests. |
| Batch 12 | 8 release-tool tests; 92 isolated Batches 7-10 safeguard tests; **latest all-Node run: 36 passed**, TS/build. | Static YAML/shell/Python checks only; no actionlint, real Docker image pipeline, GitHub run, SSH, readiness or rollback execution. Full backend was not rerun. Mongo gate command correctly blocked, not passed. |
| Batch 13 | Environment/format/diff/preservation assessment only. | Every genuine Mongo scenario NOT RUN; no mock count substituted. |

Latest reported frontend build: 1,606 modules, main bundle 552.34 kB / 144.45 kB
gzip, existing chunk warning. Latest reported synthetic commission browser run:
29 checks in Batch 7; later Banking changes have unit/type/build evidence only.
No deployed HTTPS login, Chrome GPS behavior, production commission action,
bank transfer, WorkDrive retrieval or delivery was validated by these batches.

Baseline debt remains real release work, not permission to ignore red tests.
Batch 3 lists all 42 HEAD baseline failures across auth/session fixtures, retired
customer/catalog and quotation expectations, CRM/profile/invitation/archive paths.
Batch 10 re-observed five auth baseline failures with exact 401 differences:
normal-user allowed receipt creation, roles, role options, working-order deletion
and payment summary. Its separate order-deletion 401 is another documented baseline
case; overlapping selections are not six newly discovered defects. Current final
full-suite failure count is unknown. Do not subtract fixed R7 from 43 and announce
the rest unchanged or passing without a final rerun/comparison.

## 7. Prioritized release blocker register

| Blocker | Severity | Evidence | Required action | Responsible party | Resolvable without production access? | Separate authorization? |
| --- | --- | --- | --- | --- | --- | --- |
| Genuine replica-set financial acceptance absent | Critical mandatory gate | Batches 5/13; no real rollback/conflict/settlement/retry/failover/topology evidence; JSON NOT_VERIFIED. | Provide an explicitly disposable multi-member environment, implement/run real service-path scenarios with before/after DB state and reconciliation, review evidence. No shared/production target. | Infrastructure + developer | Yes, in isolated infrastructure. | Yes for new task/tooling/infrastructure; none is provisioned here. |
| Effective production approval/access protections unknown | Critical mandatory gate | Batch 12 local environment/latch only; reviewers, bypass, secrets, rules and active workflow unverified. | Independently verify/configure production protections and authority, main-only manual release, host identity and deployment enable conditions; do not enable from a name/checkbox alone. | Repository administrator | Yes, without production server access; GitHub administrative access needed. | Yes; settings/secret/enable changes are not authorized here. |
| Trusted target, complete recoverable backup and compatible rollback unproved | High release gate | Historical security/data reports plus Batches 11-13; JSON target/restore/rollback NOT_VERIFIED. No accepted prior artifact or restore rehearsal. | Establish trusted target/current authority, verify consistent DB/document/upload/WorkDrive dependencies, isolated restore, retained original artifacts and cross-version DB/job/key compatibility. | Infrastructure | Partly; restoration tests can be isolated, actual target/backup identity needs separately approved access. | Yes. No current compromise/clearance inferred from old reports. |
| CI/artifact/controller readiness path never executed | High | Batch 12 local static/mocked checks; no real image save/load/transport/controller/cancellation/lock/rollback acceptance. | Exercise exact SHA validation, failure cases, image integrity/platform/target checks, deployment serialization and readiness in an approved nonproduction target; verify actual workflow acceptance. | Developer + infrastructure + repository administrator | Yes initially; production activation is separate. | Yes for workflow/isolated target execution and later activation. |
| No clean final full backend/candidate evidence | High | Latest full run is Batch 3 with 43 failures; later selected suites do not close baseline debt. CI intentionally runs all tests. | Run full isolated checks in intended Python/container environment, compare every failure against baseline, fix actual defects or outdated fixtures without weakening auth; retain source/image-bound evidence. | Developer | Yes. | Yes for further fixes/task; no fixes performed here. |
| Startup/index/configuration partial failure and compatibility acceptance | High | Batch 9 explicitly leaves independent index/seed/schema/catalog/assignment mutation; multiworker startup/old-new coexistence unverified. | Establish approved preflight/maintenance/recovery and compatibility acceptance for target data; verify required failure unready behavior and safe restart/rollback. Do not require or claim one global transaction. | Developer + infrastructure | Most planning/testing yes; actual target data/maintenance needs approved access. | Yes. |
| Operational derived-work recovery not accepted | High operational condition | Batch 8 manual drain, terminal review and lease/provider ambiguity; no actual provider/worker acceptance or owner schedule proved. | Assign recovery ownership/monitoring, test restart/lease/failure handling without financial replay, approve any scheduler/provider tests separately. | Infrastructure + developer | Synthetic behavior yes; live provider/operational configuration needs separate access. | Yes for new automation/provider operations. |
| Historical/customer evidence-resolution holds | High, scoped to affected funds; not permission to enable payouts | Batch 10 unknown liabilities and customer beneficiary/eligibility blockers; no approved resolution process. | Finance must decide original-evidence requirements/authorized corrections if those records are to be released; retain quarantine/customer denial meanwhile. Employee release still requires all mandatory gates above. | Finance/policy owner | Policy can be defined without production access; verifying actual records needs approved evidence access. | Yes for resolution/data/policy changes. |

Full-history projection/transaction load and broad quarantine invalidation also
lack representative acceptance. This is a known operational risk to measure
before the intended workload is signed off, not a reason to invent a balance
cache or relax reconciliation. Bundle size and the preserved unrelated template
edit are separate lower-priority debt, not substitutes for the mandatory blockers.

## 8. Exact next actions and what is not verified

Priority order, proposed only:

1. Keep release prerequisites blocked and customer/ambiguous payouts disabled.
   Define an approved immutable candidate and owners for the register; do not
   silently stage/commit/push this dirty checkout as a release.
2. Obtain separately authorized disposable replica-set capability and genuine
   tests for every Mongo scenario. Report actual topology, commands, retries,
   before/after records and reconciliation. Until then retain NOT_VERIFIED.
3. Close final isolated full-suite/container evidence and triage baseline failures.
   Confirm the tested source is the candidate; preserve all unrelated work.
4. Repository administrator verifies effective environment approvals/authority and
   workflow configuration under separate authorization. Exercise the new manual
   artifact/controller path in an approved isolated target, including negative
   and interruption/lock/readiness cases. Do not deploy production for validation.
5. Infrastructure and developers establish trusted-target/backup/restore,
   startup/data/job/key compatibility and retained-artifact recovery evidence.
   Finance signs off any scoped resolution policy; quarantined/customer funds
   remain blocked in the absence of that signoff.
6. Only after reviewed genuine evidence closes mandatory gates, request a separate
   explicit production release decision. Code completion, metadata PASS flags,
   current health or selected test counts are not that authorization.

Explicitly NOT verified: real Mongo durability/rollback/races/retry/conflicts/
failover/topology; current production host/configuration/data or monetary exposure;
effective GitHub approvals/secrets/settings or workflow activation; real Docker
artifact transport/controller/runtime; compatible application/database rollback;
backup/isolated restore and remote file completeness; actual provider deduplication/
delivery; full final backend outcome; high-volume performance; live access, bank
payment or production browser/login/GPS behavior. No infrastructure/tool was
installed or provisioned to fill these gaps during this audit.

## 9. Final release recommendation and audit validation

Do not release to production on the present evidence. Retain the mandatory Mongo
and release-evidence gates and the existing customer payout/quarantine restrictions.
No additional remediation batch, fix, deploy, commit or push is authorized by this
report. This is the single current verdict stated in section 1.

Batch 14 validation is limited to report format, git diff --check, local
read-only source/config inspection and byte-preservation checks. No application,
backend/frontend test, build, workflow, Docker, service, DB, provider or production
command was run. Reported results above remain attributed to their actual batches.
The only intended changed file is this requested report, with the old report
bytes retained below. Git index remains empty; main and HEAD are unchanged.

Final preservation check: 363 pre-existing versionable files compared by SHA-256; only this report changed, with no added or removed paths. The historical appendix matches the original report byte for byte. Branch `main`, HEAD and the empty Git index are unchanged.

---

<details>
<summary>Historical appendix: original 2026-12-01 audit retained verbatim; not the current assessment</summary>

# Moneda — Final commission system release-readiness audit

Date: 2026-12-01, Asia/Calcutta. Checkout: `W:\Moneda Calculator`, existing `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`.

**Audit and verification only. No fixes were made.** This is the only project file created by this audit. All runtime probes used isolated synthetic MemoryStore records or offline BSON serialization; no production/development database or VPS was accessed.

## A. Executive summary

The new exact calculation, transactional publication, recipient ledger, guarded settlement commands and scoped workspace form a substantial integrated implementation. The selected existing automated suites pass. That does **not** establish release readiness: independent boundary probes reproduced defects outside that coverage.

| Severity | Audit result |
| --- | --- |
| Critical | No confirmed critical payout-authorization bypass or duplicated committed cash debit observed in the inspected/tested paths. This is bounded evidence, not proof of absence. |
| High | H1 cancelled source resurrection through payment rollup; H2 sensitive fields exposed by legacy incentive reads; H3 display-currency/EUR mismatch in Advance finalization gate; H4 Mongo-shaped dates crash a legacy read; H5 transaction-capable runtime acceptance remains outstanding and bundled standalone Mongo cannot satisfy the requirement. |
| Medium | M1 empty-liability orders cannot pass reversal/archive guard; M2 legacy zero-internal-total read marks a customer-only parent PAID and blocks correction; M3 UI silently refreshes tokens after user confirmation; M4 full-history/global financial projections have unverified scale and broad quarantine effects. |
| Low | L1 existing large frontend bundle warning; L2 unrelated quotation-template CSS typo must be excluded/preserved separately. |

Current audit execution: **400 selected backend tests passed**, **15 documented baseline failures reproduced individually**, **27 frontend unit/regression tests passed**, TypeScript passed, production build passed, and **27 Chromium responsive/action checks passed**. Additional targeted probes reproduced the findings below without editing test/application files.

The previous completion reports are evidence of intent and prior execution, not correctness certificates. This audit independently checked source, tests, current HTTP/service behavior and Git preservation. Several high findings originate in unchanged legacy functions reused by the new architecture; they remain relevant release blockers. No real Mongo transaction or production behavior is claimed verified.

## B. Six-step implementation verification

All seven requested documents were cross-referenced: Step 1 audit and plan, followed by Steps 2–6 reports. Approved decisions remain: keep recipient totals and reject ambiguous rounding; preserve existing supported rate scopes; employee/manager settlement requires a verified positive receipt plus the existing 30-day due date.

| Step | Actual source verified | Test evidence | Audit outcome |
| --- | --- | --- | --- |
| 1 — audit/contract | Step 1 audit, implementation plan and current source map | Documentation/source cross-reference; original step was read-only | Financial invariants and approved exceptions are documented. Original proposed remainder redistribution was superseded by the user's explicit rejection policy. |
| 2 — calculation | `finance/calculation.py`; `finance/service.py` calculation/snapshot builders; `services/business_logic.py` strict resolver | 72 calculation tests in current consolidated run, plus relevant business/API tests | Exact new commission arithmetic and EUR master-base selection verified. Compatibility numeric mirrors remain floats; legacy receipt arithmetic is also still float-based and is used by a publication gate (H3). |
| 3 — lifecycle | `finance/publication.py`; `orders/routes.py`; receipt/activation guards in `finance/routes.py` | 45 lifecycle tests, transaction adapter contracts and failure injection | Publication locks/IDs/atomic graph are supported by source and isolated tests. Terminal-state integration remains defective (H1), and real Mongo acceptance is missing (H5). |
| 4 — ledger | `finance/ledger.py`; publication hook | 51 ledger tests | Insert-only canonical accruals, exact snapshot references and read-only reconciliation verified within application scope. No database WORM/ACL guarantee was introduced. |
| 5 — settlements | `finance/settlements.py`; guarded legacy payout/cancellation/void paths | 68 settlement tests | Explicit reservation, payment debit, reversal, recovery and Superadmin authority verified in isolated tests. Zero-liability and legacy-reader interactions remain (M1/M2). |
| 6 — UI/report | `finance/commission_view.py`; workspace view in `finance/routes.py`; frontend commission API/page/display/CSS, configurator and navigation | 16 workspace tests, 27 frontend tests, 27 Chromium checks, TypeScript/build | New scoped workspace uses backend balances and exact strings. Legacy endpoint privacy is not repaired by the new UI (H2); token-confirmation UX and live integration remain limitations. |

The current consolidated 400 consists of the four commission suites (72 + 45 + 51 + 68), 16 workspace tests, 91 Superadmin account-policy tests and 57 relevant existing regression cases. Test counts are not summed across repeated runs.

## C. Complete financial flow

```mermaid
flowchart TD
    O[Persisted working Order and creator context] --> C[One exact fixed-percentage calculation engine]
    C --> P[Superadmin finalization: source lock and Mongo transaction]
    P --> G[Final OC + immutable parent/allocations + ACCRUAL entries]
    R[Positive confirmed receipt] --> A[Activation evidence + existing 30-day due date]
    G --> A
    A --> E{Live evidence, due date, identity and integrity verified?}
    E -->|No / customer beneficiary unverified| U[Accrued and unavailable; reason recorded]
    E -->|Eligible employee/manager| V[Unreserved available balance]
    V --> S[Superadmin approval + RESERVATION]
    S --> F[Recheck eligibility and explicit payment recording]
    F --> D[RESERVATION_RELEASE + SETTLEMENT_DEBIT + payment record]
    S -->|Explicit unpaid cancellation| V
    G --> X[Linked ACCRUAL_REVERSAL]
    D --> X
    X --> K[Separate RECOVERY_OBLIGATION if overpaid]
    G --> Q[Read-only reconciliation and scoped financial workspace]
    D --> Q
    X --> Q
    H1[Legacy payment rollup can revive cancelled source] -. finding H1 .-> O
    H3[Advance gate uses display invoice amount against EUR receipts] -. finding H3 .-> P
```

The graph above describes the inspected implementation and identified weak boundaries; it does not imply production acceptance.

## D. Financial integrity

### Calculation and snapshots

`calculation.decimal_value`, `percentage`, `exact_percentage`, `rounded`, `sum_amounts` and `calculate_lines` form the authoritative new commission arithmetic. Finite decimal values are validated, rates retain existing 0.5% steps, supported currencies have two minor digits, rounding is HALF_UP and allocation is recipient-local. The legacy last-line remainder is retained only when sign-safe; ambiguous/unsafe cases explicitly fail. No remainder is transferred between recipients.

`line_base` prefers persisted EUR master amounts, refusing an unknown non-EUR base. `customer_base` uses EUR-labelled order totals, retaining the existing customer grand-total basis; no fresh FX lookup or pricing engine is introduced. Both internal and customer builders call this exact engine. Float fields remain compatibility mirrors; they are not the canonical ledger authority. The broader receipt rollup still performs float summation and compares display invoice values, so “all monetary calculations throughout the full flow are Decimal” would be an inaccurate claim (H3).

User creators receive their own allocation plus the direct snapshotted manager's separate additive allocation. Manager creators receive creator commission only. Admin/Superadmin creators receive no internal allocation. Customer bearer liability is separate from internal gross. Current rate changes do not rerun calculations for committed snapshots. Missing/invalid/tied configurations fail for new calculation rather than silently inventing a rate. No progressive slabs or employee–manager-pair rate scope was found.

### Publication and ledger

`publish_final` checks persisted gates, locks the source with a conflicting write, uses a deterministic final OC UUID and stable publication operation, and commits the OC, parent, allocations, accruals, activation, source/quote links and audit together. Existing publication is validated and returned without recalculation. Cancellation and inconsistent graph checks exist, but H1 allows a legacy rollup to remove the cancelled state before those checks run.

Ledger ACCRUAL IDs derive from publication/category/recipient/allocation-line identity. Exact amounts/base/rate/configuration references are copied from snapshots; ledger publication does not multiply percentages again. Mongo `_id` uniqueness and existing final-source/parent-order/allocation-key unique indexes support idempotency. `append_accruals` is insert-only within the publication transaction and refuses to backfill a committed graph. `validate_allocations`/`validate_ledger` check set and snapshot consistency. Read-only reconciliation reports inconsistencies and unknown historical precision without repairing records.

### Financial state table

| State/fact | Representation and authorized transition | Retry and amount treatment |
| --- | --- | --- |
| ACCRUED | Immutable ACCRUAL ledger entry, created inside authorized publication | Deterministic identity prevents another committed accrual for the same source allocation. Not automatically payable. |
| ELIGIBLE_FOR_SETTLEMENT | Derived by `settlements.project` from source identity, positive confirmed receipt, matching activation/due evidence and current time at/after +30 days | Recomputed before approval/payment; no separate browser or background approval state. Customer mapping/policy block remains. |
| PENDING_SETTLEMENT | `commission_settlements` pending record plus negative RESERVATION movements from explicit Superadmin approval | Reserved amount excluded from available; same successful key/payload/actor returns recorded result. |
| SETTLED / PARTIALLY_SETTLED | Explicit authorized payment completion, unique normalized payment reference, release and negative cash debit | Original accrued amount retained. Remaining unreserved economic amount can be separately approved. |
| REVERSED | Immutable reversal record plus linked negative ACCRUAL_REVERSAL | Capped by unreversed original amount; reservation conflicts rejected; no deletion of cash facts. |
| RECOVERY_OBLIGATION | Separate linked positive recovery entry and related settlement IDs | Not available cash, not an automatic payroll deduction or offset against another recipient. Collection/discharge remains unimplemented pending policy. |

For a positive accrual, `A` = original accrual, `R` = cumulative reversal magnitude, `S` = confirmed cash settlement magnitude, `P` = outstanding reservation. Economic entitlement = `A − R`; recovery = `max(S − (A − R), 0)`; effective settled = `S − recovery`; available = `max(A − R − S − P, 0)` only while eligible/reconciled. Category, recipient and currency stay separate.

Example verified by existing tests: A=3, approve/pay 2 → S=2, P=0, available=1. Reverse 2 → economic entitlement=1, S=2 preserved, recovery=1, available=0. Accrued/eligible are gross economic facts; they are not extra spendable amounts added to pending/settled. Backend availability excludes both reservations and confirmed cash payments. Partial and reversed status labels do not erase individual bucket facts.

Source locks serialize same-source approval/payment/reversal contenders in a real supported transaction. MemoryStore tests verify serialization/rollback using its global RLock; they do not prove Mongo multiworker behavior. Movement/workflow/audit/reference graph consistency is checked before new spending. H5 remains an explicit acceptance gate.

## E. Security, roles and API compatibility

| Actor | Confirmed new-path behavior | Remaining concern |
| --- | --- | --- |
| Superadmin | Fresh active role reread in settlement commands; explicit approval/payment/reversal; self-approval/self-recording rejected | Runtime transaction acceptance and other findings below still apply. |
| Admin | Existing customer-scoped reads; generic rules only through existing `incentives.manage`; settlement writes denied | Legacy incentive DTO can reveal hidden bearer aliases (H2). No new individual-rate permission was granted. |
| Employee | Workspace entries/accounts restricted to own attributable internal recipient; no usable write token; settlement writes denied | Direct legacy GET exposes hidden exact aggregate and customer aliases (H2); authorized receipt creation can revive cancelled working source (H1). |
| Manager | Workspace follows existing team/self recipient scope and customer visibility settings | Legacy DTO concerns remain independently of new workspace filtering. |

`/commission-settlements/*` and `/commission-reversals` mutations use strict payload schemas, fixed stored recipient/amount allocations, fresh actor authority, token checks and transactional balances. Crafted amount/recipient fields in payment recording are rejected. Customer payouts stay blocked by backend beneficiary/eligibility reasons, not merely hidden UI. POST `/incentives/<id>/pay` returns `LEGACY_PAYOUT_DISABLED`, including both `/api` and `/api/v1` paths; it cannot replace arbitrary parent paid amounts. Managed parent-only credit-note deductions are blocked in favor of explicit linked review; legacy reads remain exposed and therefore must be audited independently (H2/H4/M2).

No external bank-transfer client or automatic payroll deduction was introduced in the inspected changes. Whitelisted workspace responses do not expose bank account numbers, cookies, OTPs or GPS coordinates. Existing bank-detail access code remains separate. This positive result does not extend to the broader legacy incentive response's sensitive commission/customer metadata.

## F. Frontend review

All four workspace sections were traced to the actual APIs:

- **Overview:** scoped server totals grouped by category/currency, with explicit available versus accrued/eligible distinction.
- **Rules:** existing backend resolver/configurator and save APIs; effective saved user/manager matrix; ordinary employees denied; Admin generic rules and Superadmin-only individual configuration remain distinct. Confirmation precedes saves.
- **Allocations:** immutable exact base/rate/amount, source/publication IDs, live financial state/reasons, detail and audit/reversal views. Historical observations are separated and labelled unverified.
- **Settlements:** backend per-recipient balances, pending/recorded records, explicit partial approval, recording/cancellation and reversal actions. Payment form does not supply an editable amount or recipient. Customer payout explanation remains visible.

`commission-display.exactMoney` uses string formatting rather than Number conversion or browser arithmetic. There is no duplicate browser commission/balance engine. Pagination covers entries, settlement records and history separately. Totals cover the entire authorized filtered accrual cohort. Date filtering is accrual-creation cohort filtering, not cash-payment-date reporting; historical rows are separately scoped and explicitly outside the exact-ledger filters.

Loading, empty, error/retry and success states exist. Revision counters prevent an older filter response overwriting a newer one. Mutations disable duplicate submissions, refresh after success, and clear stale displayed records after uncertain failure. M3 remains: the fresh token is acquired after the user has confirmed, without presenting changed financial facts for renewed review.

Existing preview files were checked for existence and opened: `moneda-commission-ui-gOaeyf/overview-1440.png` and `overview-390.png` under the user's local Temp directory. The layout has readable inset spacing, consistent brand colors/buttons, wrapping long references, and usable stacked mobile rows. The current Chromium run independently passed all four sections at 1440/768/390 pixels with no document overflow; confirmation, payload, denial, failure/retry and modal-bound checks passed. The fixtures use the real UI modules with synthetic API responses, not a live Flask/Mongo backend. A small synthetic fixture is not proof of large-data or real-role browser acceptance.

No commission CSV exporter existed in the inspected source; no new export dependency was added. Existing unrelated report/export paths were preserved. The main production bundle remains above Vite's warning threshold (L1).

## G. Tests and baseline comparison

### Current audit execution

| Classification | Check | Current result |
| --- | --- | --- |
| Passed | Consolidated selected backend suites, including final 16 workspace cases and 91 Superadmin-policy cases | **400 passed, 86 deselected**, 134.51 seconds. |
| Previously documented failure | Explicit rerun of the 15 known cases, each compared below | **15 failed, 97 deselected**, 18.50 seconds; all match their recorded original failure. |
| Passed | Frontend exact-display/reason tests + existing mandatory login-location regression | **27 passed**. |
| Passed | Strict TypeScript/no-unused checks | `node node_modules/typescript/bin/tsc --noEmit`, exit 0. |
| Passed with warning | Production build into local Temp, preserving repository dist | Vite: 1,606 modules; main JS 550.29 kB / 143.86 kB gzip. Large-chunk warning retained. |
| Passed | Chromium responsive/action script | **27 checks passed**; current screenshots under `C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-JLebwq`. |
| Newly discovered failing invariants | Inline memory/offline probes, no test files added | H1/H2/H3/H4/M1/M2 reproduced as described below. Existing green suite does not cover these combinations. |
| Not executed | Full unrelated backend suite, real browser-to-Flask financial session, external provider/bank tests | Not claimed passed. No provider calls/bank transfer required or executed. |
| Requires live infrastructure | Real Mongo replica-set transactions, multi-client concurrency, failover/uncertain commit, production-like collection/index/runtime acceptance | Not executed; no production/development DB access. |

Backend test setup disabled dotenv loading, cleared provider/DB settings, used synthetic test secrets and MemoryStore/TestConfig, denied outbound socket connections and redirected document directories into Temp. Pytest's cache provider was disabled for the consolidated/baseline runs. Synthetic application bootstrap can seed/repair its own ephemeral MemoryStore fixtures; no persistent migration/repair was run. Inline probes used the same isolation. Offline BSON encode/decode requires no Mongo server. Browser fixtures intercept API fetches and use no real account/session/provider. Build/browser artifacts stayed in temporary/ignored tooling locations, outside the versionable changeset; final hashes below verify application/configuration/test inputs were untouched.

### Every documented baseline failure checked individually

| Test | Documented original failure | Current audit result |
| --- | --- | --- |
| `test_user_cannot_read_or_modify_incentive_configuration` | 401 vs 403 | Same GET configurator assertion: 401 vs 403. |
| `test_superadmin_can_delete_oc_and_lower_roles_remain_denied` | 401 vs 200 | Same initial listing assertion: 401 vs 200. |
| `test_quotation_sequence_and_snapshot_immutability` | Old quotation-number expectation | Same `MT-MONEDA-001` vs `MT-MONEDA-DEMO-001`. |
| `test_sent_quotation_can_be_resent_without_duplication_and_logs_event` | 422 vs 200 | Same first-send assertion: 422 vs 200. |
| `test_customer_specific_quotation_sequences_are_independent` | 403 vs 200 | Same retired-customer selection: 403 vs 200. |
| `test_user_can_convert_own_authorized_quotation` | 401 | Same configuration assertion: 401 vs 200. |
| `test_user_cannot_convert_another_users_quotation_outside_scope` | 401 | Same denied-request assertion: 401 vs 403. |
| `test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm` | 401 | Same incentive GET: 401 vs 200. |
| `test_authorized_admin_can_view_and_record_payment_but_not_confirm` | 401 | Same incentive GET: 401 vs 200. |
| `test_order_confirmation_configuration_is_server_authoritative` | 403 | Same conversion assertion: 403 vs 201. |
| `test_order_confirmation_rejects_more_than_five_additional_recipients` | 403 | Same conversion assertion: 403 vs 422. |
| `test_order_confirmation_rejects_invalid_additional_recipient` | 403 | Same conversion assertion: 403 vs 422. |
| `test_non_superadmin_cannot_confirm_payment` | 401 | Same confirmation assertion: 401 vs 403. |
| `test_category_incentive_configuration_is_superadmin_only` | 401 | Same configuration assertion: 401 vs 200. |
| `test_india_inr_display_creates_eur_tax_free_quotation` | 403 retired customer | Same customer selection: 403 vs 200. |

These are not passing tests, and no failure was reclassified merely because its status looked similar. The 86 consolidated deselections include the 15 known failures plus unrelated API cases; the baseline-only run's 97 deselections are unrelated to that targeted run. Step 2 previously reported 72 calculation passes, Step 3 45 lifecycle cases, Step 4 51 ledger cases, Step 5 68 settlement cases and Step 6 397 consolidated passes before its final three workspace additions. The current 400 rerun supersedes historical counts for the selected final source. It does not supersede the newly reproduced uncovered failures.

## H. MongoDB transaction and concurrency readiness

| Property | Evidence level | Conclusion |
| --- | --- | --- |
| Session threading through find/list/count/insert/update/upsert/delete/counters | Automated adapter contract tests and source `publication.TransactionStore` | Supported. Every adapter operation accepts the same session. |
| Transaction read/write settings | Automated fail-closed contract test and `publication.atomic:105` | Snapshot read concern, majority write concern, primary preference; no sequential fallback. |
| Synthetic rollback and same-source serialization | Automated MemoryStore RLock/deepcopy rollback, failure injection and concurrent command tests | Verified in memory only. |
| Source lock collisions / driver retries in real Mongo | Source inspection: source revision write, sorted source locks, `with_transaction` | Designed to conflict/retry; actual Mongo behavior not exercised. |
| Duplicate publication/movement/reference constraints | Stable IDs, existing unique final-source/parent-order/allocation-key indexes, Mongo unique `_id` | Code support; real transaction conflict/duplicate/uncertain-commit acceptance outstanding. |
| Runtime topology | `config.py` gets Mongo URI from environment; `store.py` creates MongoClient; `docker-compose.yml:2` runs default `mongo:7` without replica-set initialization | The bundled standalone definition does not provide transaction support. Actual deployed topology was not contacted or established. |
| Timestamp decoding | MongoClient has no explicit `tz_aware=True`; default offline BSON decode returns naive UTC | H4 reproduced; memory-only tests do not model this difference. New settlement `_date` normalizes dates, but legacy reader does not. |
| New collections / indexes / large projections | New workflow collections use `_id`; reconciliation/report traverses full history | Validate provisioning, transaction lifetime and load separately. No indexes/configuration were changed by this audit. |

**No production transaction-readiness claim is justified.** A real isolated transaction-capable acceptance environment, approved separately, is required for multi-connection races, rollback, retries, duplicate reference contention, failover and uncertain commit. No database was created or modified for this audit.

## I. Outstanding issues with evidence and recommended actions

### H1 — High: recording a receipt revives a cancelled working Order

- **Exact path:** POST `/api/v1/payments` (also `/api/payments`), `finance/routes.py:create_payment` → `finance/service.py:sync_order_payment_state:200`; later `publication.py:publish_final:354`. Related working-order status handling is in `orders/routes.py:_update_order`.
- **Evidence:** valid synthetic employee session, own assigned customer, working POD Order with `status=Cancelled`, `lifecycle_state=CANCELLED`, `order_status=CANCELLED`, materials already ready. POST a EUR 1.00 receipt returned **201**; persisted source became **Ready for Dispatch**. Subsequent authorized Superadmin publication returned `created=True`. The rollup unconditionally writes an active working lifecycle based on payment/dispatch gates.
- **Impact:** terminal cancellation is removed by a receipt operation, without an explicit authorized reopening workflow. Superadmin finalization is still required; this is not an employee-to-Superadmin escalation. The new publication guard no longer sees cancellation after the legacy writer erases it.
- **Origin:** `sync_order_payment_state` AST is unchanged from HEAD; this is an existing integration gap retained by the six-stage implementation, not a newly edited function. Passing direct “cancelled source cannot publish” tests does not cover intervening receipt writes.
- **Recommended next action:** under separate fix authorization, preserve terminal states in every rollup/receipt path and test cancelled/deleted sources through actual receipt create/update/submit/void/reject sequences before publication. Define any reopening operation explicitly; do not infer one from payment activity.

### H2 — High: legacy incentive DTO leaks hidden recipient/customer fields

- **Exact path:** GET `/api/v1/incentives/<id>` and compatibility `/api/incentives/<id>`, `finance/routes.py:get_incentive:1330`, `_serialize_incentive_for_actor:235`, `CUSTOMER_INCENTIVE_SNAPSHOT_FIELDS`. Parent construction is `finance/service.py:create_incentive_for_order`.
- **Evidence:** a valid employee session with authorized customer/source returned **200** and only its own EUR 3 allocation in `incentive_lines`, yet response `gross_incentive_amount_decimal` was the full internal **4.00**, while scoped numeric gross was **3.0**. Both `bearer_name_snapshot` and `bearer_designation_snapshot` were nonempty despite customer visibility being disabled. The serializer copies the parent, removes only prefixed customer fields and rewrites only selected numeric aggregates.
- **Impact:** the exact unscoped aggregate reveals hidden manager commission by subtraction; non-prefixed aliases expose restricted customer bearer identity. Hiding customer UI and filtering line arrays do not protect the alternate endpoint.
- **Origin:** bearer alias fields already existed in the HEAD parent builder. The new exact aggregate introduced in Step 2 creates an additional unscoped scalar. The Step 6 workspace uses safer whitelists, but legacy direct access remains reachable.
- **Recommended next action:** define scoped allowlisted legacy DTOs, remove all bearer aliases when visibility is denied, and recompute/omit every exact and numeric aggregate consistently from authorized lines. Add valid-session employee/manager/Admin direct-endpoint privacy tests for nested fields and scalar aliases, not just line arrays.

### H3 — High: Advance finalization compares different monetary units

- **Exact path:** `orders/routes.py` persists selected/display totals as `order_amount` (e.g. conversion around line 1191 and recalculation around line 138). `finance/service.py:payment_rollup:158` compares that value with receipt totals. `publication.py:publish_final` uses that invoice PAID result. Receipt creation and confirmation use EUR.
- **Evidence:** synthetic Advance Order had `currency=INR`, display invoice/order_amount **10,000**, authoritative `eur_totals.grand_total=100` and a confirmed **EUR 100** receipt. `payment_rollup` returned **PARTIALLY_PAID**; publication rejected with **PAYMENT_CONFIRMATION_REQUIRED**. Canonical commission base selection itself correctly uses EUR; the gate does not.
- **Impact:** fully paid master-currency orders may be blocked or incorrectly assessed, and payment state/credit can be misleading. Receipt rollup also retains float summation, so an assertion of Decimal arithmetic across the complete financial gate is unsupported.
- **Origin:** `payment_rollup` AST is unchanged from HEAD; the new transactional publisher still relies on it. This is not a proposal to change the approved full-payment Advance rule or the partial-receipt settlement rule.
- **Recommended next action:** use one authoritative persisted currency/base for invoice-versus-receipt comparisons, with exact arithmetic and no current-FX lookup; reject missing/ambiguous evidence. Add actual USD/INR conversion→receipt→Advance publication tests before release.

### H4 — High: default Mongo-decoded dates break legacy incentive reads

- **Exact path:** `repositories/store.py:MongoStore._connect_and_initialize` around line 391 creates MongoClient without timezone-aware codec settings. `finance/routes.py:get_incentive` calls `finance/service.py:recompute_incentive_totals:818`, comparing aware `utcnow()` with stored `incentive_due_date` directly.
- **Evidence:** offline `BSON.encode(...).decode()` produced a naive UTC due datetime, as PyMongo defaults do. Putting that BSON-shaped due date into an otherwise active synthetic incentive and invoking the actual recomputation raised **TypeError: can't compare offset-naive and offset-aware datetimes**. No Mongo server was contacted. The new settlement `_date` normalizer does not cover this legacy function.
- **Impact:** activated incentives on the default Mongo codec path can return 500 on legacy list/detail operations. In-memory UTC-aware fixtures conceal the mismatch. Actual deployment impact still requires environment acceptance; it is not claimed observed in production.
- **Recommended next action:** establish and consistently enforce the timestamp contract at the storage/read boundary, preserve UTC meaning and add BSON-roundtrip fixtures plus real Mongo acceptance tests. Do not silently shift dates or modify historical DB records during a fix.

### H5 — High readiness gate: runtime transaction support remains unverified

- **Exact path:** `publication.py:atomic`, `config.py` Mongo settings, `repositories/store.py:MongoStore`, `docker-compose.yml:2` default standalone service.
- **Evidence:** snapshot/majority transaction code and mock contracts exist; no real replica-set test ran. Bundled Mongo has no `--replSet`/initialization. Active production URI/topology was intentionally not contacted. Financial mutations fail closed with sanitized 503 if transactions are unsupported.
- **Impact:** the configured deployment could reject all new publication/settlement operations; mocks cannot establish durable rollback, same-source conflict behavior or uncertain-commit idempotency.
- **Recommended next action:** separately authorize a disposable non-production replica-set acceptance environment and verify topology/provisioning, real concurrent clients, failover and retries. Confirm the approved target before any persistent action. No VPS/configuration change is authorized by this report.

### M1 — Medium: a valid empty ledger cannot pass the archive guard

- **Exact path:** `settlements.py:require_reversed:437`, reached by DELETE `/orders/<final_oc_id>` and DELETE `/incentives/<id>` and direct cancellation service.
- **Evidence:** publish a Superadmin-created Order with customer incentive disabled. Approved creator policy produces **zero ledger entries**, zero internal gross and a managed ledger-version parent. `require_reversed` rejects because `not ids`, with **COMMISSION_ADJUSTMENT_REQUIRED**. There is no original accrual to supply to the reversal endpoint.
- **Impact:** an unpaid/no-liability OC is blocked from normal archive/cancellation despite having nothing to reverse. This is a new guard interaction with existing valid creator policy.
- **Recommended next action:** distinguish a verified empty expected accrual set from missing/corrupt required accruals. Add no-internal/no-customer and explicit-zero allocation cases; do not weaken missing-entry detection for positive liabilities.

### M2 — Medium: legacy read creates a false financial lock on customer-only correction

- **Exact path:** GET `/incentives/<id>` → `service.py:recompute_incentive_totals`; `settlements.py:_eligibility` treats parent PAID as unrepresented financial activity; `reverse` then refuses correction.
- **Evidence:** valid customer-only parent, internal gross **0**, customer accrual **4**, matured confirmed receipt, no cash settlement. Before the compatibility read it is ACTIVE with only the two expected customer payout-block reasons. Recompute changes parent status to **PAID**. Projection then adds **UNREPRESENTED_LEGACY_FINANCIAL_ACTIVITY**; a linked customer reversal rejects with “Source facts require review before reversal.”
- **Impact:** opening a legacy read changes mutable parent state and blocks a previously valid linked liability correction without any cash payment. Neither that PAID flag nor internal zero gross proves customer cash settlement.
- **Recommended next action:** make compatibility financial presentation non-mutating or isolate its old lifecycle labels from canonical settlement/correction evidence. Test customer-only, zero-rate, cancelled and fully reversed histories through legacy reads before correction/void/archive.

### M3 — Medium: token refresh happens after user confirmation without renewed review

- **Exact path:** `frontend/src/pages/commission-workspace.ts:action` submit handler, approximately lines 132–141, and the existing balance/settlement GET calls.
- **Evidence:** on submit, the UI fetches a current token and immediately sends it with the earlier reviewed entry/typed amount; it does not render changed balances/state/recovery exposure and ask the user to confirm again. Token freshness is therefore established after, rather than bound to, the displayed review snapshot.
- **Impact:** the backend still enforces identity, authority, eligibility and available balance, so this is not a demonstrated overspend bypass. An otherwise valid action may nevertheless execute against financial facts the operator did not review, including changed reversal/recovery context.
- **Recommended next action:** bind confirmation to a displayed fresh snapshot; if it changes, require renewed confirmation. Keep existing backend checks and idempotency; do not weaken stale-request rejection.

### M4 — Medium: full-history work precedes authorization filtering and pagination

- **Exact path:** `settlements.py:project`, `_specifications`, `_eligibility`; `commission_view.py:commission_view`; `ledger.py:_reconcile`.
- **Evidence:** the global financial graph is loaded and repeatedly validated before scoped workspace filtering/paging. Every page can scan all ledger/workflow records and repeatedly load parent allocations/audit references. Tokens and integrity quarantine are global. No operational indexes for these full projections or volume benchmark was verified.
- **Impact:** even a small employee page can incur organization-wide transaction/query cost; one inconsistent financial movement can block unrelated spending. This is conservative and documented, but scale, timeout behavior and operational isolation are unverified.
- **Recommended next action:** separately benchmark representative history and transaction lifetimes, validate indexes/query plans and design scoped validated projections without introducing a second financial authority or hiding discrepancies. Global quarantine policy should be explicitly accepted.

### L1 — Low: production bundle warning remains

- **Exact path:** eager page imports in `frontend/src/state/store.ts`; Vite build output.
- **Evidence:** current build main JS **550.29 kB**, **143.86 kB gzip**, above the 500 kB warning threshold. No new package dependency was added.
- **Impact:** initial-load/performance cost, especially mobile; not a failed build or financial correctness defect.
- **Recommended next action:** measure and consider a separately scoped route-splitting improvement after correctness/acceptance gates. Do not broaden this audit into an unrelated frontend refactor.

### L2 — Low, unrelated pre-existing modification: quotation header typo

- **Exact path:** `templates/quotation/quotation.html:14`, `.header { display: fl+ex; ... }` instead of `flex` in the current dirty tree.
- **Evidence:** present before all audit actions; confirmed by starting diff and full preservation hash. It is not a commission implementation change.
- **Impact:** quotation/PDF header layout may be affected. Accidentally including every dirty file in a commission commit would include this unrelated edit.
- **Recommended next action:** leave it preserved and exclude it from the commission changeset; request separate review/authorization if the owner wants correction. Do not discard or silently fix it.

## J. Release checklist

### Before authorizing a commit

- [ ] Review H1–H4 and M1–M3; separately authorize targeted fixes with permanent regression coverage. This audit does not authorize or implement them.
- [ ] Recheck all 15 baseline failures and decide explicitly which fixture/expectation repairs or accepted limitations are required. Do not count them as passing.
- [ ] Retain the approved calculation, creator, rate-scope, rounding-rejection and 30-day eligibility policies.
- [ ] Review the exact commission file list, including untracked source/tests/docs; exclude unrelated quotation-template work.
- [ ] Confirm all original work remains intact, diff is clean of whitespace/secrets and index scope is explicit.
- [ ] Decide how to commit only the intended changes on existing `main`; no branch/reset/stash/clean is needed or authorized.

### Before authorizing a push

- [ ] Understand that `.github/workflows/deploy.yml:4–6` triggers its VPS deployment job on **every push to main** and runs `./deploy.sh`. Therefore a push is operationally deployment-coupled in the current repository, even though no manual VPS action is taken.
- [ ] Obtain explicit release/deployment coordination for that existing automation, or separately authorize an appropriate workflow-control change before pushing. Do not assume a non-deploying push exists.
- [ ] Approve the reviewed commit and exact push scope. No push is authorized by this report.

### Before deployment/final acceptance

- [ ] Resolve code findings and rerun financial/privacy/terminal-state/non-EUR/BSON-date acceptance, not just the current green suites.
- [ ] Verify real isolated transaction-capable Mongo behavior, constraints, collection provisioning, concurrent clients, rollback/retry and uncertain commit; address H5.
- [ ] Run real authenticated staging browser→Flask→Mongo workflows for each role and creator type, partial/full settlement, customer restriction, reversal and recovery. Browser mocks are insufficient for this gate.
- [ ] Validate display/report semantics, historical unknowns, realistic pagination/load, UTC behavior and mobile real-data layouts.
- [ ] Keep customer payouts disabled until beneficiary mapping and eligibility policy are approved. Decide recovery collection/discharge and commercial refund allocation separately; no payroll deduction or bank integration is implied.
- [ ] Approve operational rollout/rollback, data preservation and production checks through a separate authorization. This audit did not inspect or certify production infrastructure/security.

## K. Final recommendation

**NOT READY FOR RELEASE.**

Four reproduced high-risk code/integration findings and the unverified transaction runtime prevent release approval. Passing 400 selected tests, a successful build and responsive mocks do not compensate for uncovered privacy, terminal-state, currency-gate and Mongo-date failures. The new core financial controls are materially stronger, but the remaining legacy/edge interactions need explicit remediation and targeted acceptance before commit/push/deployment authorization.

No fixes, code/configuration/dependency changes, database corrections, staging, commit, push, VPS access or production action occurred. Work remains on existing `main` with all original uncommitted changes preserved. Final Git/hash evidence follows after report creation.

### Final Git and file-integrity evidence

- At start: 11 modified tracked files and 28 untracked files (39 dirty paths), empty index, `main` at the HEAD recorded above. The unrelated quotation template was already dirty.
- SHA-256 comparison covered all **330 existing versionable project files**, not only the financial modules. **Zero original files changed or disappeared during this audit.** All 39 original dirty paths remain present with their original contents.
- The sole added versionable file is this report: `docs/audit/moneda-commission-final-release-readiness-report.md`. Final dirty inventory is therefore the same 11 tracked modifications plus 29 untracked files. No new application/test/configuration/dependency file was created.
- Branch, HEAD and empty index remain unchanged. `git diff --check` passed. Existing Git LF→CRLF notices are normalization warnings, not whitespace failures or newly changed source content.
- Changed-file inspection and a limited secret-pattern scan found no private-key blocks, credential-bearing Mongo URIs, AWS access-key patterns or GitHub token patterns in the changeset. Values were not printed. This is a scoped source check, not a certification of external secret stores or host security.
- No persistent database, VPS, production session, external transfer or provider action was used. Temporary test/build/browser artifacts are not part of the Git changeset. No fixes were started after the findings.

**Audit complete. Stop here and obtain separate instructions before remediation or release actions.**

</details>


---

## Final execution and acceptance ? 2026-12-11

### Current verdict: NOT READY

This section supersedes the earlier current assessment where new runtime evidence exists. All preceding audit content is preserved byte for byte. Concrete progress: the missing MongoDB runtime was resolved through a user-local official binary download; actual three-member replica-set transactions, competing settlement, retries and primary election were exercised. No application or financial policy fixes were needed for the successful scenarios. Three stale authentication test helpers were repaired using the established device/session fixture. Mandatory approval, real container release/rollback and a clean full suite remain open.

### Actual MongoDB execution

Downloaded `https://fastdl.mongodb.org/windows/mongodb-windows-x86_64-8.0.17.zip` over HTTPS into a fresh temporary directory (792,260,461 bytes). Archive SHA-256 and repository API evidence are retained in [environment.json](release-acceptance-evidence/environment.json). No installer, service, elevation, Docker or external MongoDB was used.

The retained [inert harness source](release-acceptance-evidence/mongo-harness.py.txt) is the exact final executed source. It starts three `mongod.exe` children with `--bind_ip 127.0.0.1 --replSet monedaAcceptance`, separate disposable dbpaths, 128 MB oplogs and 0.25 GB WiredTiger caches. It initializes actual membership and checks primary readiness. It uses real `MongoStore`, `publication.atomic`, `publish_final`, settlement `approve`/`finish` and ledger reconciliation. Only synthetic fixtures are seeded; publication preparation uses the existing fixture callback, not production PDF/provider generation. Test users receive unique synthetic emails to satisfy the actual index. Initial fixture setup failures were missing indexed emails and a list/dict mismatch; neither was a production defect or counted as a passing scenario.

Run command: `python <temporary-directory>/mongo_acceptance.py` from repository root. Final exit: 0. Exact topology/version/ports and scenario output: [mongo.txt](release-acceptance-evidence/mongo.txt).

| Scenario | Actual result | Evidence boundary |
| --- | --- | --- |
| Atomic rollback | PASS: real publication inside `atomic`, controlled exception after graph creation; original collection records equal before/after, newly created collections contain no records. | Actual server transaction rollback; no sequential compensation. |
| Concurrent same-key settlement | PASS: two calls returned one deterministic settlement identity; exactly one stored settlement. | Actual concurrent service calls and Mongo transactions. |
| Concurrent different-key settlement | PASS: two signed manager requests competed for the same available amount; one succeeded and one rejected. | Prevented double reservation; exact outcomes retained. |
| Duplicate approval/payment | PASS: repeated authorized calls preserved stored results; settled balance and reconciliation consistent. | Real application service paths and Mongo storage. |
| Ledger/receipt/mirror consistency | PASS for exercised publication/payment graph: rollback snapshots, receipt-backed eligibility, no reconciliation discrepancies, original ledger entries unchanged after completion. | Not exhaustive every historical/mirror/schema combination. |
| Natural transaction conflict | PASS: barrier forced two snapshot readers to update the same document; callbacks ran once/twice, final counter 2. | Actual server write conflict through `atomic`, no mocked session. |
| Transient Mongo transaction error | PASS: local test-only `failCommand` returned real error 112 plus TransientTransactionError once; driver reran callback exactly twice, one inserted record. | Controlled server fault injection; not spontaneous infrastructure failure. |
| Primary failover | PASS: actual `replSetStepDown`, a different primary elected, a new transaction committed after election. | Not interruption of an in-flight commit, unknown-commit-result handling or durability after machine loss. |
| Retry exhaustion / commit-response loss | NOT VERIFIED. | No bounded deadline/exhaustion or uncertain-commit experiment was executed. Driver retry behavior on one conflict is not proof of all retry bounds. |

MongoDB acceptance is now **PARTIALLY VERIFIED**, with genuine runtime evidence replacing the previous total absence. The mandatory acceptance gate remains closed pending review of scope and remaining error cases. `moneda-release-gates.json` was not relabeled PASS. All child processes were stopped; only this execution's disposable database resources were used.

### Production approval enforcement

Read-only GitHub API calls found repository permissions `admin=false`, `maintain=false`, `push=true`; the environments list returned `total_count=0`, and production detail returned HTTP 404. This is evidence of missing configured environments visible to this account, not merely an inference from local YAML. No setting was changed. Effective mandatory production approval is **NOT VERIFIED / not configured in the returned environment list**.

The remote `main` deploy workflow was also read through the repository contents API (blob `cf2b5d9ec98eb5052d3eb2443291bcf6de666a11`). It still triggers on push to main, runs the SSH deployment action and has no production environment gate. See [remote-workflow.txt](release-acceptance-evidence/remote-workflow.txt, baseline-comparison.json). The safe manual workflow is local/uncommitted only. **Creating environment protections alone will not guard the legacy remote job.** No Actions run or server was accessed.

Repository administrator action:

0. Disable the legacy Deploy Moneda Calculator workflow via Actions > workflow > menu > Disable workflow, and inspect pending legacy runs before any later authorized push. This task performs neither disabling nor pushing. Coordinate separately authorized delivery of the reviewed manual workflow; only then enable that replacement under the protected environment.

1. Open `https://github.com/Moneda-Technologies/Moneda-Technologies/settings/environments`, create `production`.
2. Enable required reviewers, assign the authorized human release approver/team, enable prevention of self-review, and disable administrator bypass where supported. If the repository plan does not support the required protections, resolve that capability before activation.
3. Restrict deployment branches/tags to the protected `main` branch. Verify an ordinary workflow initiator cannot approve their own release or bypass reviewers. Review who can change workflows and environment protections.
4. Keep production credentials scoped to this protected environment; an administrator must verify their scope without exposing values. Keep deployment enablement off until all gates have actual accepted evidence.
5. After a reviewed candidate is authorized for GitHub delivery, demonstrate a release waiting for a different authorized reviewer before any credential-bearing production job can execute. No production deployment is authorized by this procedure or this task.

Available credentials do not grant administrator access, so this specific configuration remains external to this execution. No production credentials were read.

### Release and rollback acceptance

Both local Docker contexts were tested: `desktop-linux` and `default`. Their respective `dockerDesktopLinuxEngine` and `docker_engine` named pipes are absent. The installed CLI cannot build/run the Linux application images. Safe native MongoDB setup resolved database tests but cannot execute this Linux Docker controller. No ready staging host/SSH access was supplied. Starting host services, installing a virtualized Linux engine or provisioning external infrastructure was not attempted.

Local real tooling unit tests and syntax/config parsing passed; their Docker/image interactions are mocks and are not release acceptance. No artifact associated with an exact committed candidate containing this dirty implementation exists from this execution. No container release, lock contention, readiness or rollback was claimed successful.

Precise dependency: infrastructure must provide an approved disposable Linux Docker/Compose target with bash, flock, curl, Python and sufficient storage, or an available local Linux container engine. It needs synthetic runtime configuration, isolated network/volumes and the controller's fixed `/opt/apps/moneda/calculator` layout, never production mounts/credentials. Candidate source must be explicitly authorized for commit/CI delivery before a SHA can identify these currently uncommitted changes; this task forbids commit/push.

Acceptance procedure for that target: retain two exact SHA-bound CI image bundles and separately trusted manifest hashes; validate file/image identities and reject tampering before execution; provision only synthetic target data; deploy bundle A with the actual controller, verify image IDs and readiness; hold the actual deployment lock and confirm a competing controller fails; deploy B, retain previous-images receipt; restore A using its original verified bundle in a fresh release directory per the Batch 12 runbook; verify exact prior image IDs and post-rollback readiness. Compare financial records before/after and ensure no financial replay, migration or database rollback is invoked. Include startup writes and worker compatibility in that comparison. These steps are unexecuted acceptance requirements, not runtime evidence.

### Tests executed in this execution

| Check | New execution result |
| --- | --- |
| Full offline backend | **1,310 passed, 42 failed in 920.62 seconds**; exit 1. Loaded before fixture corrections; not rerun in full afterward. |
| Failure identity comparison | All 42 failed node IDs appear in the Batch 3 baseline table; R7 legacy OC origin test no longer fails. This is a node comparison, not a fresh untouched-HEAD execution or proof every assertion remained identical. See baseline-comparison.json and full traces. |
| Final focused changed-fixture/authorization checks | 6 passed, 3 failed, 98 deselected, 15.55 seconds; exit 1. |
| All Node unit tests | 36 passed, 0 failed; exit 0. |
| TypeScript and production frontend build | `npm run build` passed; existing >500 kB bundle warning. |
| Synthetic Chromium UI | 29 responsive/action checks passed; actual temporary browser, synthetic APIs, not production. |
| Deployment tooling | 8 unittest cases passed; no actual Docker deployment. |
| Syntax/configuration | Git Bash `bash -n deploy.sh`, both YAML parses, Compose JSON and Python AST parses passed. Parsing does not certify GitHub semantics. |
| Real MongoDB scenarios | Final harness exit 0; scenario table and raw output above. |
| Final source whitespace | `git diff --check` passed (existing LF/CRLF warnings only). |

The 42 full-run failures are not waived: traces include invalid cookie-only sessions, inaccessible/retired customer/catalog fixtures, old quotation/archive expectations, CRM/profile/invitation contracts. Only the narrowly supported session/summary fixture corrections were made. No clean suite is claimed, and no number is extrapolated by subtracting focused fixes from 42. Relevant commission safeguards are included in the full run; no new failure node appeared against the documented baseline.

Raw commands are retained in [commands.txt](release-acceptance-evidence/commands.txt). The complete backend runner clears inherited integration configuration, disables dotenv loading and outbound socket connections, and uses test MemoryStore fixtures. Its results are distinct from the real replica-set run. No previous test counts are reused as a new pass.

### Defects corrected and remaining test findings

Three test-only login helpers previously set only `session["user_id"]`. Production correctly requires a device and session ledger record, so these tests stopped at 401 before testing authorization. The helpers now call existing `auth_helpers.seed_authenticated_session(client.application, client, user_id)`. No application authentication path or bypass was added. The first targeted offline run reported 5 passed / 4 failed / 98 deselected. One remaining summary test intentionally expects known EUR amounts but its synthetic invoices/receipt omitted authoritative currency. That fixture now explicitly supplies EUR basis for both invoices and currency for the confirmed receipt; no application or historical data was changed. Final targeted run: **6 passed, 3 failed, 98 deselected**. Three remain: quotation configuration 403 vs 200 and two legacy incentive detail 403 vs 200. These cases use retired seeded-customer assumptions and parents with no recipient allocations; resolving their old expected access requires contract/fixture reconciliation, not a blanket permission change. Their exact traces are in [focused.txt](release-acceptance-evidence/focused.txt). They are not three newly introduced application defects: the same cases previously stopped earlier at authentication. The original full run loaded tests before these test-only corrections; it is explicitly not a final post-correction full-suite run.


### Changes, preservation and remaining action

No application source, authorization, customer payout, financial policy, historical snapshot or release-gate configuration was modified. Existing controls remain in place and the real balance output continues to show customer beneficiary/eligibility denial. No original ledger entry was edited by the exercised settlement. No ambiguous history was corrected.

Files changed by this execution: `backend/tests/test_api.py` (`_login_as_user` only), `backend/tests/test_payment_state_machine.py` (`_login_as` only), `backend/tests/test_production_cleanup.py` (`_login` plus explicit EUR summary fixture), this existing report plus the evidence files in `docs/audit/release-acceptance-evidence/` (commands.txt, environment.json, mongo-harness.py.txt, mongo.txt, backend.txt, frontend.txt, build.txt, tooling.txt, browser.txt, focused.txt, remote-workflow.txt, baseline-comparison.json). Evidence contains only local metadata and synthetic financial fixtures.

| Remaining blocker | Owner | Exact action |
| --- | --- | --- |
| Remaining transaction acceptance scope | Developer | Extend real isolated testing to retry deadline/exhaustion and commit-response loss/in-flight election; review deployed-version/topology applicability. Do not promote all Mongo scenarios from the partial evidence. |
| Remote legacy push deployment still present; mandatory human approval absent/unverified | Repository administrator | Disable the legacy remote push workflow before any later authorized push, then configure and demonstrate the protected environment with the manual replacement as above; available account lacks admin permission. |
| Real release/rollback acceptance unavailable | Infrastructure + developer | Supply approved Linux engine/target and authorized immutable candidate/artifacts, then execute the actual controller/runbook acceptance including financial before/after state. |
| Full suite failures | Developer; finance/policy owner where old expected contracts conflict | Triage the exact current failures against baseline and approved business contracts; correct fixtures/defects with targeted regression and rerun the full suite. Do not weaken current authorization or guess historical values. |

The final release recommendation remains blocked until mandatory evidence is accepted. No commit, push, production deployment, production server/database/credential access or customer payout activation occurred. Only disposable loopback MongoDB databases were mutated. Repository branch remains main and index remains empty. Existing versionable work is preserved; preservation and final diff validation are recorded below.

Final preservation check: 363 starting versionable files checked; only the three named test files and this report changed. The other 359 match their starting SHA-256 hashes. This report begins with the exact pre-execution report bytes. Git index is empty and branch remains main. No prior change was discarded.

Temporary cleanup limitation: all spawned MongoDB children were terminated and waited for; the browser runner terminates its browser/server in finally. Automatic approval review rejected the scoped directory-removal command with "blocked by policy". No alternate deletion was attempted. Temporary binary/archive/database files remain under `C:/Users/athul/AppData/Local/Temp/moneda-acceptance-t71cxdyu`; the created browser profile remains under `C:/Users/athul/AppData/Local/Temp/moneda-commission-ui-5jd3T7`. These exact execution-owned directories can be removed manually after evidence review. They are not persistent application databases. Runtime output and inert harness source remain in the repository evidence directory.


---

## Focused release execution, 2026-12-11

**NOT READY.** GitHub reports the old production deployment workflow is active. The repository has zero deployment environments. Both local Docker contexts fail engine discovery. Approval enforcement and an actual container release and rollback remain open.

### Financial tests and legacy fixtures

The owner quotation test updated a customer ID absent from the seed. The update matched no record and customer authorization correctly returned 403. The owner and Admin incentive cases had the same customer problem and empty incentive lines. The detail endpoint denies a non-Superadmin with zero visible recipient allocations. Tests now create the assigned customer and explicit creator allocation and preserve the foreign-user denial and Superadmin-only payment confirmation assertions. Orders used for receipt tests specify EUR. All nine focused checks passed (1,343 deselected). No production code or commission policy changed.

Baseline investigation found missing sample customers, obsolete cookie-only logins, pending employee devices, a stale quotation prefix and an archive fixture that tried to delete an order with an ambiguous incentive. The deletion test now proves the held order rejects deletion and exercises successful authorized archival on a separate order with a voided receipt. The quotation resend and revision archive tests now create their customer row. The earlier customer update had matched nothing, preventing recipient resolution and the customer archive call.

Test files edited in this execution: `backend/tests/conftest.py` (explicit opt-in customers), `test_api.py` (quotation, finance, catalog and customer fixtures), `test_business_restructure.py` and `test_order_deletion.py` (real session fixture and archive case), `test_crm_company_wide.py` and `test_user_invitation.py` (customer fixtures), and `test_email_change.py` (approve the synthetic employee device before profile operations). All test paths are under `backend/tests/`. Existing historical evidence is retained. New evidence files are listed below.

All 42 test IDs originate in the prior full backend output. The first targeted replay after fixture changes passed 34 and failed eight. Five of those eight passed on the next replay. The three remaining tests then passed together after their fixture corrections. These selections overlap. Full-suite evidence is recorded at the end of this section.

| Prior failing test | Classification and cause |
| --- | --- |
| `test_api.py::test_customer_creation_assigns_creator_and_me_uses_canonical_access` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_api.py::test_admin_customer_assignment_is_server_enforced_and_idempotent` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_api.py::test_customer_access_migration_promotes_explicit_legacy_user_relationship` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_api.py::test_quotation_sequence_and_snapshot_immutability` | Pre-existing test assumption. Stale expectation for the seeded company quotation prefix. Current prefix is MONEDA. Sequence and snapshot assertions remain. |
| `test_api.py::test_sent_quotation_can_be_resent_without_duplication_and_logs_event` | Pre-existing test assumption. Updating the absent customer left the saved quotation without a delivery email. Test creates the customer before quotation creation. |
| `test_api.py::test_customer_specific_quotation_sequences_are_independent` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_customer_carts_are_isolated_and_persistent` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_customer_code_is_stable_when_customer_name_changes` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_india_price_preview_ignores_legacy_gst_flags` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_price_preview_quantity_ten_keeps_explicit_zero_discount` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_price_preview_discount_options_are_authoritative[0]` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_price_preview_discount_options_are_authoritative[0.5]` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_price_preview_discount_options_are_authoritative[1]` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_price_preview_discount_options_are_authoritative[2.5]` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_order_update_is_noop_for_duplicate_payload_and_archives_each_revision_once` | Pre-existing test assumption. No customer row for the order. The archive service only archives to a customer folder when the customer exists. |
| `test_api.py::test_superadmin_price_lists_use_real_server_assets_and_audit_delivery` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_user_can_convert_own_authorized_quotation` | Pre-existing test assumption. Quotation ownership fixture lacked a real assigned customer and previously lacked an active session. The outsider case now checks a real foreign record. |
| `test_api.py::test_user_cannot_convert_another_users_quotation_outside_scope` | Pre-existing test assumption. Quotation ownership fixture lacked a real assigned customer and previously lacked an active session. The outsider case now checks a real foreign record. |
| `test_api.py::test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm` | Pre-existing test assumption. Missing customer relationship and zero visible recipient allocations in synthetic incentive. Explicit creator allocation and customer establish the intended access. |
| `test_api.py::test_authorized_admin_can_view_and_record_payment_but_not_confirm` | Pre-existing test assumption. Missing customer relationship and zero visible recipient allocations in synthetic incentive. Explicit creator allocation and customer establish the intended access. |
| `test_api.py::test_order_confirmation_configuration_is_server_authoritative` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_order_confirmation_rejects_more_than_five_additional_recipients` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_order_confirmation_rejects_invalid_additional_recipient` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_non_superadmin_cannot_confirm_payment` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_api.py::test_category_incentive_configuration_is_superadmin_only` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_api.py::test_india_inr_display_creates_eur_tax_free_quotation` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_api.py::test_magnum_price_preview_uses_seeded_eur_price_and_exact_area` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_business_restructure.py::test_user_cannot_read_or_modify_incentive_configuration` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_crm_company_wide.py::test_crm_is_company_wide_without_selected_customer_and_resolves_identity` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_crm_company_wide.py::test_crm_customer_filter_and_lead_creation_do_not_require_header_context` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_crm_company_wide.py::test_crm_ignores_header_customer_by_default` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_crm_company_wide.py::test_crm_reminders_ignore_header_customer_by_default` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |
| `test_email_change.py::test_email_change_requires_allowed_domain_and_verification` | Pre-existing test assumption. Successful password authentication left the employee device awaiting approval. Test now completes device approval before testing profile changes. |
| `test_email_change.py::test_email_change_resend_and_cancel_preserve_current_email` | Pre-existing test assumption. Successful password authentication left the employee device awaiting approval. Test now completes device approval before testing profile changes. |
| `test_email_change.py::test_email_change_rejects_duplicate_email` | Pre-existing test assumption. Successful password authentication left the employee device awaiting approval. Test now completes device approval before testing profile changes. |
| `test_order_deletion.py::test_superadmin_can_delete_oc_and_lower_roles_remain_denied` | Pre-existing test assumption. Cookie-only login and incompatible archive expectation for ambiguous historical incentive. Separate eligible and held orders exercise both rules. |
| `test_payment_state_machine.py::test_normal_user_cannot_list_or_create_for_an_unassigned_customer` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_production_cleanup.py::test_roles_endpoints_are_explicitly_superadmin_only` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_production_cleanup.py::test_user_role_options_do_not_expose_permissions` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_production_cleanup.py::test_working_order_delete_is_superadmin_only_and_dependency_safe` | Pre-existing test assumption. Fixture set a user cookie without a device and session record. The authenticated fixture reaches the intended authorization check. |
| `test_production_cleanup.py::test_payment_summary_uses_authorized_final_ocs` | Pre-existing test assumption. Cookie-only login and missing authoritative EUR fields in the positive summary fixture. Both were corrected in the prior execution. |
| `test_user_invitation.py::test_invited_user_uses_existing_customer_assignment_model` | Pre-existing test assumption. Fixture assumed customer-demo-1 or customer-demo-2 existed. The test now creates the rows it uses. |


### Additional MongoDB runtime evidence

MongoDB 8.0.17 ran on three disposable loopback members at ports 63013, 63014 and 63015. The first primary was 63013. The application used MongoStore and publication.atomic. Previously successful settlement, rollback and reconciliation scenarios retain their original evidence.

| New scenario | Observed result |
| --- | --- |
| Ambiguous commit acknowledgement | A one-shot server failpoint on commitTransaction returned write concern error 64 and UnknownTransactionCommitResult during real settlement approval. The approval completed and an identical authorized retry returned the same ID. One settlement existed. This exercises the server error label with an injected acknowledgement failure. |
| Retry exhaustion and abort | Persistent server write conflicts after the transaction's first insert caused 120 callback attempts in 120.45 seconds. The service returned 503. Only the seed record remained, without its proposed update. |
| Election during an open transaction | After an uncommitted insert, an actual stepdown elected port 63015. The transaction callback ran twice and one document committed. All three test processes stopped. |

These results cover the requested scenarios on this local topology. They do not establish durability after machine loss or the behavior of an uninspected production cluster. The retained harness and raw output are [focused-mongo-harness.py.txt](release-acceptance-evidence/focused-mongo-harness.py.txt) and [focused-mongo-runtime.txt](release-acceptance-evidence/focused-mongo-runtime.txt). No production database was used.

### External release controls

The GitHub API returned push permission, admin=false, maintain=false, zero environments and workflow state active. Remote main deploy.yml blob cf2b5d9ec98eb5052d3eb2443291bcf6de666a11 matches the previously retained push-triggered SSH workflow. The local replacement implements manual SHA dispatch. No repository setting changed.

1. Repository administrator opens **Actions ? Deploy Moneda Calculator ? menu ? Disable workflow**, inspects pending runs and confirms the old workflow is disabled before any separately authorized push.
2. In **Settings ? Environments ? New environment**, create **production**. Require an independent release reviewer, prevent self-review, disable administrator bypass and restrict deployment branches to main. Verify plan support, environment credential scope and who may edit release workflows.
3. Under separate delivery authorization, publish the reviewed manual SHA workflow and CI gate. Confirm a request from main for a specific 40-character SHA waits for an independent reviewer before it can obtain deployment credentials. Keep deployment enablement off until acceptance is reviewed.
4. Infrastructure supplies an isolated Linux Docker/Compose engine, synthetic configuration, network and volumes, with the controller's fixed application path. Both local Docker named pipes were absent in this run. No approved SSH staging target or exact committed candidate containing the local work was available.
5. Use two retained SHA-specific bundles and their independently recorded manifest hashes. Reject a modified bundle. Release A, contend for the real server lock, release B, and use A's original artifact in a fresh release directory for rollback. Verify exact running image IDs and backend/frontend readiness at each step. Compare financial records and job state before and after rollback. Container acceptance remains unexecuted.

### Cleanup

The two previously documented temporary directories still exist. Automatic approval review previously blocked recursive removal. The directories were left in place as requested. The new MongoDB processes stopped and the new browser runner exited. For manual cleanup, review the following exact execution-owned paths, confirm their contents and that no process is using them, then run the corresponding PowerShell commands:

```powershell
Remove-Item -LiteralPath 'C:\Users\athul\AppData\Local\Temp\moneda-acceptance-t71cxdyu' -Recurse -Force
Remove-Item -LiteralPath 'C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-5jd3T7' -Recurse -Force
Remove-Item -LiteralPath 'C:\Users\athul\AppData\Local\Temp\moneda-focused-rs-p8ybdz99' -Recurse -Force
Remove-Item -LiteralPath 'C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-dgvFGr' -Recurse -Force
```

### Validation

Frontend unit tests passed 36/36. Chromium passed 29 responsive/action checks using synthetic contracts. TypeScript and the production build passed with the existing chunk size warning. Deployment tooling passed 8/8. Bash syntax, workflow YAML, release Compose JSON and release Python parsing passed. The first offline full-run process was stopped after later fixture corrections superseded its loaded tests. Its partial counts are excluded.


---

## Focused execution closure ? 2026-12-12

**NOT READY**

The financial test and isolated MongoDB blockers are resolved for the exercised local scenarios. Effective GitHub production approval, trusted-target/restore acceptance and actual container release/rollback remain blocked by unavailable administrative access and infrastructure.

### Completed corrections and evidence

The earlier focused execution fixed the three failing positive-access tests through explicit assigned customers, valid device/session fixtures and visible recipient allocations. It retained negative customer-scope and Superadmin-only confirmation assertions. All nine focused checks passed again in this execution, with 1,352 other cases deselected (11.75 seconds).

All 42 historical failures have exact test IDs and causes in the preceding classification table. Their classifications are pre-existing fixture or test-contract assumptions. The completed earlier full run passed **1,352 tests in 593.22 seconds**, retained in [prior-final-backend.txt](release-acceptance-evidence/prior-final-backend.txt). That run predated the catalogue/TDS work. The current full offline run passed **1,361 tests in 724.31 seconds**, zero failures and no exclusions, retained in [current-final-backend.txt](release-acceptance-evidence/current-final-backend.txt). Command was `python backend/release_checks.py`. It clears inherited database/integration configuration and disables outbound sockets. The current run includes financial, authorization, lifecycle, historical record and catalogue/TDS tests. No baseline failures remain in this run. No flaky-test classification or exclusion was used.

Earlier correction files are `backend/tests/conftest.py`, `test_api.py`, `test_business_restructure.py`, `test_crm_company_wide.py`, `test_email_change.py`, `test_order_deletion.py` and `test_user_invitation.py`, all under backend/tests. The previous session/summary corrections in `test_payment_state_machine.py` and `test_production_cleanup.py` also remain. Their exact changes and causes are documented above. The positive summary fixture now explicitly establishes EUR, while ambiguous legacy records remain protected. The separate held-order archive assertion verifies rejection with 409. No financial policy or application authorization was relaxed.

`backend/requirements.txt` also includes the locally validated pypdf version 6.14.2 because PDF tests import it and the Docker dependency list previously omitted it. Its real container build remains unexecuted. `docs/audit/moneda-release-gates.json` records the local MongoDB acceptance as PASS and links this report. Trusted-target/restore and compatible rollback remain NOT_VERIFIED. The release validator continues to reject release at those gates.

### MongoDB acceptance

The genuine prior three-member MongoDB 8.0.17 evidence is retained. The additional run passed UnknownTransactionCommitResult handling during real settlement approval, persistent transient-error retry exhaustion with abort after 120.45 seconds and 120 callbacks, and actual primary election during an open transaction with two callbacks and one committed record. Exact topology, outcomes and source are in [focused-mongo-runtime.txt](release-acceptance-evidence/focused-mongo-runtime.txt) and [focused-mongo-harness.py.txt](release-acceptance-evidence/focused-mongo-harness.py.txt). Server fault injection was used for commit acknowledgement and persistent write conflicts. Primary election was actual. No MongoDB process remains running. These already successful cases were preserved without rerunning them because transaction code has not changed. Production topology and host-loss durability were outside this local validation.

### Other validation in this execution

| Check | Actual result |
| --- | --- |
| Nine focused authorization/payment tests | 9 passed, 1,352 deselected |
| Complete backend suite | 1,361 passed, zero failed, 724.31 seconds |
| Frontend Node suite | 36 passed, zero failed |
| Chromium responsive/action fixture | 29 checks passed |
| TypeScript and production frontend build | Passed, 1,609 modules, existing large-chunk warning |
| Deployment tooling unittest suite | 8 passed |
| Bash/YAML/Compose JSON/release Python syntax | Passed |
| git diff --check | Passed, existing newline warnings only |
| Actual container release and rollback | BLOCKED, both Docker engine named pipes absent |
| GitHub production approval | BLOCKED, zero environments and admin=false |

These are new executions except the explicitly retained MongoDB scenarios and earlier 1,352-test full run. No test result is inferred by adding or subtracting counts.

### Remaining dependencies and responsible parties

| Blocker | Responsible party | Exact required action |
| --- | --- | --- |
| Active legacy push deployment, no protected production environment | Repository administrator | Disable Actions ? Deploy Moneda Calculator before a later authorized push. Inspect queued legacy runs. Create Settings ? Environments ? production with independent required reviewers, prevent self-review, disable bypass where supported, and allow main only. Verify plan capability and environment-scoped credentials. Deliver the reviewed manual SHA workflow only under separate commit/push authorization, then demonstrate mandatory independent approval. |
| Trusted target, restore and compatible rollback | Infrastructure | Supply an approved isolated Linux Docker/Compose target and a recoverable artifact/data setup. Verify synthetic restore and application/database/job compatibility. Existing server trust and production data were not inspected. |
| Actual SHA release/rollback acceptance | Infrastructure and developer | Supply that target and two authorized immutable candidate bundles with independently recorded manifest hashes. Exercise tamper rejection, exact image identity, deployment lock contention, release A then B, and rollback using A's original bundle in a fresh directory. Verify readiness and financial records/job state before and after. No production target is authorized. |
| Temporary resource cleanup | Local workstation owner | Remove only the exact reviewed execution-owned directories listed above. Previous automatic approval review rejected recursive cleanup as blocked by policy, so those paths remain untouched. |

The additional profile from this execution also remains at `C:/Users/athul/AppData/Local/Temp/moneda-commission-ui-fZnBUE`. After verifying the path and that its browser has exited, the exact manual command is:

```powershell
Remove-Item -LiteralPath 'C:\Users\athul\AppData\Local\Temp\moneda-commission-ui-fZnBUE' -Recurse -Force
```

The four earlier named directories were inspected and still exist. No cleanup success is claimed. The current browser runner terminates its browser/server. The earlier automatic approval restriction was respected.

### Repository preservation and recommendation

This follow-up changed this report and added two full-backend evidence files. All 384 pre-existing versionable files matched their starting hashes before this append. The original report bytes are preserved as an exact prefix. Prior tracked and untracked work, including catalogue/TDS changes, is preserved. Branch remains main at 1af03028b1c7784ac428cbc862b485cbb01e5f68. The Git index is empty. No commit, push, production deployment, production access, persistent application database mutation or customer payout activation occurred.

Release remains blocked until the administrator and infrastructure dependencies above have accepted runtime evidence. Financial and test readiness on this local tree no longer depends on resolving the old 42 test failures.


---

## Safe commission validation completion - 2026-12-12

**NOT READY** for release. Commission validation passes. Actual isolated release/rollback and trusted-target/restore acceptance remain unverified. The live VPS remains off-limits.

### Current fixes and baseline disposition

The three focused failures were corrected in the prior focused execution. Their root causes were synthetic quotations referencing a missing customer and incentive fixtures with missing customer relationships and zero visible recipient allocations. Explicit assigned customers, valid device/session evidence and creator allocations restored the intended positive tests. Foreign-user denial, financial review requirements and Superadmin-only receipt confirmation assertions remain exercised.

The exact 42 historical test IDs and fixture/test-contract causes are in the preceding table. The corrected full suite already passed 1,361 cases in 724.31 seconds. Its raw evidence is retained in current-final-backend.txt. Source SHA-256 comparisons found no backend, frontend, scripts, data, Docker or workflow changes since that validated tree. No source or test correction was necessary during this execution. All 42 formerly failing tests passed again in the new selection. There are zero baseline failures or newly introduced regressions in this run. No tests were skipped or weakened.

Earlier corrections remain in the test files and dependency list named above. The local MongoDB gate stays PASS. Trusted-target/restore and compatible rollback gates stay NOT_VERIFIED. No financial rates, beneficiary rules, eligibility, settlement policy, historical snapshots or payout controls changed.

### Tests and evidence

| Validation | Evidence status and actual result |
| --- | --- |
| Commission backend tests and all 42 prior failures | NEW execution, 706 passed, zero failed, 241.32 seconds. Offline release runner selected every backend/tests/test_commission*.py and each exact test node in baseline-comparison.json. The three focused failures are included. |
| Complete backend suite | RETAINED execution, 1,361 passed, zero failed. Full suite was not repeated this time because source hashes match. The new 706-case run reconfirms applicable financial and baseline behavior. |
| Frontend Node suite | NEW execution, 36 passed, zero failed |
| Chromium commission responsive/action checks | NEW execution, 29 passed against synthetic APIs |
| TypeScript and production build | NEW execution, passed with existing large-bundle warning |
| Deployment tooling | NEW execution, 8 unittest cases passed, without deployment |
| Syntax/configuration | NEW execution, Bash syntax, workflow YAML, release Compose JSON and release Python parsing passed |
| Git diff whitespace | Passed under repository Git settings, existing newline-conversion warnings only |
| Real replica-set scenarios | RETAINED runtime evidence, unchanged transaction code, no unnecessary repetition |

New backend output is [safe-commission-validation.txt](release-acceptance-evidence/safe-commission-validation.txt). The runner disables dotenv loading, clears inherited integration/database configuration and blocks outbound socket connections. This execution used no persistent database.

The retained actual three-member MongoDB 8.0.17 runs cover financial publication rollback, competing same/different-key settlements, identical authorized approval/payment retries, ledger reconciliation and original-entry preservation, natural write conflicts, server-injected transient errors, unknown commit acknowledgement handling, retry exhaustion with abort, and actual primary elections including an open transaction. Persistent transient errors caused 120 callback attempts over 120.45 seconds, then a sanitized 503 with no partial writes. An in-flight election retried the callback and committed one record. Exact output and harness sources remain in mongo.txt and focused-mongo-runtime.txt and their corresponding harness files. Fault injection and actual elections remain identified separately. Production topology, machine-loss durability and live provider behavior remain unverified. Financial transaction source has not changed since these tests.

### Deployment protection confirmation

The user's supplied protection status was confirmed through read-only GitHub API calls. Workflow state is disabled_manually. Required reviewers are Moneda-Technologies and ADCY245. The custom allowed deployment branch is main. can_admins_bypass is false. Exact reduced API evidence is [safe-deployment-configuration.json](release-acceptance-evidence/safe-deployment-configuration.json). Settings, secrets and workflow state were not modified. No Actions run or deployment was triggered.

The API additionally reports prevent_self_review=false. Thus the configuration requires approval from a configured reviewer but permits self-review. It does not establish independent two-person approval, nor does listing two reviewers establish that both must approve. The repository owner can decide whether independent review is required before enabling any future release. No new review policy was imposed here.

The remote legacy workflow remains disabled. The local manual SHA-targeted controller and CI changes remain uncommitted. No candidate delivery or approval execution was attempted.

### Remaining material blockers and concrete actions

| Blocker | Responsible party | Concrete action |
| --- | --- | --- |
| Real isolated container release/rollback acceptance | Infrastructure and developer | Supply an approved nonproduction Linux Docker/Compose engine or staging target with synthetic data, two exact SHA-bound artifacts, independently trusted manifest hashes and the controller's required layout. Execute the existing controller/runbook checks for integrity rejection, exact image identity, lock contention, readiness and rollback to the original prior bundle, including financial before/after comparison. Both local Docker contexts still fail because their engine pipes are absent. No approved staging access was supplied. |
| Trusted target, recoverable restore and compatible rollback evidence | Infrastructure | Verify an isolated synthetic restore, retained artifact access, application/database/job compatibility and required target trust evidence under separate authorized infrastructure access. These release gates cannot be certified from unit tests. Production remains prohibited. |

The previously missing GitHub configuration is now confirmed, and the prior 42 test failures are resolved. No additional generic audit or numbered remediation batch is required by this report. The existing practical container acceptance procedure remains applicable when an approved isolated target becomes available.

### Files changed and safety

This execution appends only this report and adds safe-commission-validation.txt and safe-deployment-configuration.json. All starting versionable files matched their initial SHA-256 hashes before the append. Existing audit bytes are retained as an exact prefix. All prior source, test, catalogue/TDS, tracked and untracked work is preserved.

Branch remains main, HEAD 1af03028b1c7784ac428cbc862b485cbb01e5f68, and the Git index is empty. No commit, push, production access, customer payout, persistent database change or VPS deployment occurred. The deployment workflow remains disabled. Temporary files left after the earlier automatic cleanup rejection remain governed by the exact manual cleanup instructions above. The new Chromium fixture profile is C:/Users/athul/AppData/Local/Temp/moneda-commission-ui-mCzoSM; its browser/server exited. No cleanup success is claimed.
