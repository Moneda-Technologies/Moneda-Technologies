# Moneda Calculator Batch 12: deployment safeguards implementation

Date: 2026-12-11 (Asia/Calcutta). Existing `main`, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`. No commit/push/deployment.

## Outcome

Implemented repository deployment controls only. **Financial release readiness
remains NOT READY.** Ordinary push/PR validation is separated from manual
production release. Releases require a full immutable SHA, successful checks,
reviewed release evidence, an enable variable and a production environment.
The server consumes validated image bytes rather than rebuilding a branch tip.

These are **uncommitted local changes**. They have not changed the workflow
installed on GitHub, any queued run, server script or production system. Until
separately authorized delivery/activation, the earlier deployed workflow may
still be present. No claim that automatic deployment has already stopped on the
real repository/server is made.

Read the complete Batch 11 report and inspected the sole original workflow,
deploy.sh, Compose/Docker/nginx architecture, frontend scripts/lockfile, backend
requirements, existing offline test harness and startup/financial release gates.
The existing architecture is GitHub Actions -> SSH -> VPS Docker Compose. Actual
hosting provider, target configuration/architecture, staging and approval settings
remain unverified; none was assumed or accessed.

## Old versus new triggers and enforced checks

| Control | Old | New local definition |
| --- | --- | --- |
| Main push, including docs | Production deployment attempt | CI validation only; deploy.yml has no push trigger. |
| Pull request | No CI/deploy trigger | CI checks, no production job/secrets. No PR branches were created by this task. |
| Production release | Implicit latest origin/main | workflow_dispatch on main only, required full lowercase 40-character source_sha, exact checkout and main ancestry check. |
| Backend validation | Not run | Built backend image runs **all** backend tests using offline release_checks.py; no exclusions/skips/continue-on-error added. |
| Frontend validation | TypeScript/build during remote rebuild | Unit tests, TypeScript and Vite production build in CI image build. |
| Syntax/tooling | No gate | Release unit tests, compileall, bash -n, git diff --check in CI. No existing configured lint script was removed or bypassed. |
| Artifact | Built remotely from mutable branch/dependencies | Same-run validated Docker image export, exact image IDs, SHA-256 file manifest and separately passed trusted manifest checksum. |
| Release evidence | Not enforced | Mandatory gate job; Mongo replica-set acceptance, trusted target/restore and DB-compatible rollback all currently NOT_VERIFIED. |
| Production approval | No environment reference | production environment reference plus separate repository enable latch; actual reviewer enforcement remains unverified. |
| Concurrency | None | Workflow group moneda-production, cancel-in-progress:false; remote nonblocking flock serializes controller mutation. |
| Readiness | Compose ps listing | Bounded backend healthy JSON/frontend login checks plus loaded/running image identity verification; not financial acceptance. |

`.github/workflows/ci.yml` serves push/PR validation and workflow_call from the
manual release workflow. Automatic runs cannot invoke production. Manual calls
checkout the requested SHA, reject branch names/abbreviations/different HEADs,
and verify it belongs to main history. No mutable latest ref is deployed.
The workflow itself must be dispatched from main. All used Actions are pinned
to full SHAs; tag-to-SHA identities were checked with read-only public ls-remote.
No local branch checkout/switch was performed.

Backend tests run inside the exact built backend image with Docker network none,
dotenv/provider/Mongo settings cleared, synthetic keys and MemoryStore fixtures.
The new backend entry point reuses the established isolation method but selects
the whole test directory. It does not connect to configured databases, run
production bootstrap or suppress known failing cases. Frontend build still uses
npm ci and the existing tsc --noEmit && vite build script; the Docker build stage
now first runs node --test tests/*.test.mjs. Frontend validation is attempted even
if an earlier backend step fails; no artifact packaging/upload occurs unless all
required steps succeed. No check is relabeled successful if it was not run.

Known backend baseline failures are expected to make this full CI gate red until
separately resolved/reviewed. This batch does not hide those failures to enable a
release. Artifact creation and production remain blocked if validation fails.

## Immutable artifact and transport chain

1. Build backend/frontend with immutable source-SHA tags and revision labels in
   the same validation job. Run backend tests in its built image and frontend
   tests/type/build in its build stage.
2. Only on success, docker save the two images into images.tar.gz. Package the
   fixed controller, verifier, runtime Compose definition and release-gate status
   file. Manifest records source SHA, both exact image IDs/tags and SHA-256 of each
   transferred support/archive file.
3. Upload under a unique SHA/run/attempt artifact name, retention requested at
   30 days. Source SHA, artifact name and manifest hash are outputs of that exact
   validation job, not user-chosen deployment references.
4. Production job downloads only its validation job's artifact. It verifies the
   manifest against the separate output hash, then verifies file hashes BEFORE
   executing the bundled verifier/controller. No Actions digest warning is used
   as a substitute for these fail-closed checks.
5. Native SSH/SCP uses a required explicit known_hosts secret, strict host-key
   checking and a temporary private key file. Target/project fields are restricted
   to safe character patterns; source/hash arguments require exact hex lengths.
   A fresh release directory is created without overwriting an existing one.
6. Controller repeats integrity/status checks, acquires the deployment lock,
   records prior image IDs, loads the archive and verifies exact loaded IDs and
   image/target platform agreement before changing app containers. Compose uses
   --no-build --pull never --no-deps for backend/frontend only. Running image IDs
   must match the manifest before deployed.json is written.

No server Git fetch/reset/pull, source rebuild, new registry, privileged container,
host filesystem mount, infrastructure service replacement or database rollback
is introduced. Existing Mongo/Redis are not recreated by the release controller.
The runtime Compose file uses the reviewed existing project/network, explicitly
existing PDF/upload volumes and existing runtime .env. It refuses missing target
services/volumes/network rather than creating empty substitutes. The old remote
checkout and user work are not reset or overwritten.

Integrity here is tied to trusted same-run GitHub outputs and SSH host identity,
not an independent signature/attestation or proof that a runner/host is trusted.
Building once does not make floating base images/Python requirements reproducible
across future builds. The retained image bytes/IDs are the deployment artifact;
rebuilding an older SHA is not the rollback artifact. Real Docker build/load/
Compose/transport acceptance has **not** been run locally or against a server.

## Approval and configuration requiring separate authorization

**Approval enforcement is NOT VERIFIED. No GitHub settings were changed.**
An environment reference alone can create/use an unprotected environment.
The new production job also requires repository-level
PRODUCTION_DEPLOYMENT_ENABLED exactly true; absent/other values leave it skipped.
That latch is an administrative enable switch, not proof of required review.
Configure/verify the following only through separately authorized work:

- production environment with required reviewers, suitable self-review/bypass
  restrictions and deployment branch policy for main; verify account/plan support.
- Production-scoped VPS_HOST, VPS_USER, VPS_SSH_KEY and VPS_KNOWN_HOSTS; no values
  were retrieved or printed. Host keys must come from an independently verified
  source, not an unauthenticated deployment-time keyscan.
- VPS_COMPOSE_PROJECT for the actual existing project; the code does not guess
  calculator or inspect a live target. Runtime network/volume naming must match
  its reviewed existing deployment; incompatible names must stop deployment.
- The repository enable variable only after controls/evidence are approved. It
  must be repository/organization scoped for job-if evaluation, not solely a late
  environment variable.
- Confirm the SSH target is trusted and has the required restricted authority,
  existing /opt/apps/moneda/calculator/.env and releases parent directory,
  Bash/Python3/Docker Compose/flock/curl/sha256sum, compatible image platform,
  original network/volumes and one existing backend/frontend service each.
- Review old queued runs, remote legacy deploy.sh/direct SSH/other automation and
  retire unsafe deployment entry points through an approved operational change.
  New local YAML cannot revoke old server credentials or cancel already-running
  legacy scripts. No such actions were performed here.
- Set appropriate required checks/rulesets if approved. All checks in the new
  manual path are explicit needs dependencies regardless of current branch rules.

GitHub documents environment approval and concurrency as configured controls,
not implications of a name alone:
[deployment controls](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments).

## Mandatory financial release gates

`docs/audit/moneda-release-gates.json` deliberately records all three prerequisite
gates as NOT_VERIFIED with no evidence reference. The manual release's gate job
rejects any non-PASS status, missing/empty evidence file or evidence path escaping
the audit directory. A future reviewed evidence document and explicit approved
status change are required; the existence of a file/status is not independent
proof that its claims are true. These settings must never be changed merely to
make the workflow green. The remote controller independently rejects non-PASS
packaged status/schema before container changes.

The actual current gate command was exercised locally and exited 1 with
mongodb_replica_set_acceptance not verified, as intended. This is a verified
blocking control, **not successful Mongo validation**. No replica-set acceptance,
trusted-host clearance, restore or rollback rehearsal was invented or performed.
Customer payouts, rates, eligibility, currency, beneficiary mapping, snapshots,
ledger, Batch 7 signatures, Batch 8 recovery, Batch 9 startup and Batch 10
quarantine code remain unchanged. Financial readiness is not established by
deployment improvements or healthy HTTP endpoints.

## Readiness, failure and practical rollback procedure

Controller requires matching images/platform, known target services and external
network/volumes. It records previous-images.json using exclusive creation, then
updates only app services. It attempts up to 30 bounded health/login probes and
verifies running image IDs before writing an exclusive deployed.json receipt.
A failure stops the command and retains its release directory/prior identities;
there is **no automatic code/database rollback**. Mixed app state or earlier
startup mutations can remain. Cancellation/SSH timeout does not prove remote
execution stopped; the server lock prevents a second controller applying at once.
No claim is made about uncoordinated privileged operators bypassing that lock.

Proposed rollback runbook (requires separate approval, never executed here):

1. Identify the last accepted release's source SHA, same-run artifact name,
   trusted manifest hash and deployed receipt. Compare previous image IDs with
   the current failed release's prior-image receipt. Preserve logs/jobs/evidence.
2. Obtain that **retained original image bundle**, not a rebuild/branch reset.
   Verify its original trusted hash, file hashes and image IDs. If the artifact
   expired/is unavailable, stop; image-ID text alone is not a recoverable release.
3. Prove old/new database schema/index/snapshot/job/secret compatibility and decide
   whether forward recovery is safer. Coordinate all writers, startup repair and
   recovery workers. Confirm backups/restore and target configuration. Do not
   infer financial rollback from changing containers or replay financial commands.
4. After explicit authorization, prepare a fresh release directory containing
   only the original verified bundle files/manifest and use its reviewed controller
   with the original SHA/hash and existing project. A fresh directory avoids
   overwriting prior receipts. Apply the same lock, integrity and readiness checks.
   This is an approved operator recovery procedure, not an implemented rollback
   workflow or automatic re-dispatch/rebuild of the old SHA.
5. Reconcile financial state and durable job outcomes. Do not execute database
   down migrations, restore over production, repeat settlement/publication or
   erase financial history as part of application rollback.

No pre-existing immutable known-good bundle has been verified. Retention beyond
30 days, artifact access, runtime secret compatibility, rollback financial safety
and worker/provider uncertain outcomes remain operational acceptance dependencies.
The current NOT_VERIFIED rollback gate prevents release on assumed recoverability.

## Exact files changed

1. `.github/workflows/deploy.yml` - convert the actual automatic SSH workflow to
   manual SHA validation, required checks/evidence, protected environment reference,
   serialized verified-artifact transfer/controller execution.
2. `.github/workflows/ci.yml` - new ordinary/reusable validation and bundle workflow.
3. `deploy.sh` - replace branch-reset/rebuild controller with immutable-bundle consumer.
4. `docker/frontend.Dockerfile` - run existing frontend unit tests before build.
5. `backend/release_checks.py` - isolated full-backend validation entry point.
6. `scripts/release.py` - SHA/evidence gate and file/image manifest verification.
7. `scripts/tests/test_release.py` - isolated gate/integrity tests (mock image inspection).
8. `docker/release.compose.json` - runtime-only image/services/existing-volume definition.
9. `docs/audit/moneda-release-gates.json` - explicit blocked prerequisite statuses.
10. `docs/audit/moneda-commission-remediation-batch12-report.md` - this report/runbook.

This is the smallest complete local chain for the existing SSH/Compose architecture:
no provider migration, registry/service, production setting or commission feature
was added. The old workflow had only one unguarded SSH step, so separating checks
and replacing its destructive transport command was necessary rather than adding
a cosmetic approval name around the existing reset/rebuild behavior.

## Local validation and remaining blockers

- Release tooling unittest: **8 passed** (0.189 seconds on final tooling). Covers
  full-SHA rejection, default blocked gates, missing/escaping evidence, manifest
  source mismatch, tampering with each bundled file, image tag/path corruption,
  manual-only trigger/control presence and no server branch/build path.
- Git Bash `bash -n deploy.sh`: passed. Extracted all **9 workflow run blocks**
  and checked with bash -n; embedded Python heredocs syntax checked without execution.
- PyYAML BaseLoader parsed both workflows; static graph checks verified manual-only
  production event, CI push/PR/reusable events, required needs, environment,
  cancel-in-progress:false and full Action SHA pins. Python AST and JSON parsing passed.
- `python scripts/release.py gates docs/audit/moneda-release-gates.json`: expected
  exit 1; deployment blocked because actual Mongo evidence is NOT_VERIFIED.
- Existing Batches 7/8/9/10 isolated tests: **92 passed**, 16.60 seconds; financial
  application files were not changed. Same offline prelude as prior reports.
- Frontend all Node tests: **36 passed**; TypeScript and Vite build passed, output
  in Temp. Existing >500 kB bundle warning retained (main 552.34 kB / 144.45 kB gzip).
- Full backend suite was NOT rerun locally. CI selects every test and will expose
  existing baseline failures; no exclusions or fake pass were added. Earlier
  baseline failures remain separate release blockers, not newly fixed cases.
- actionlint is not installed; GitHub server-side workflow acceptance and actual
  Actions runs were NOT tested. Static YAML/shell checks are not a successful CI run.
- No Docker engine/image build/load, SSH/SCP, production readiness, deployment,
  rollback, Mongo access, migration or persistent DB operation was performed.
  Artifact integrity tests mock Docker image IDs; no real image acceptance claim.

Remaining release blockers: required real Mongo scenarios; baseline test debt;
verified trusted target/backup/restore; reviewed compatibility and retained-artifact
rollback rehearsal; environment approvals/enablement/secrets/host key verification;
existing-project/runtime preflight acceptance; actual isolated workflow/artifact/
controller failure testing. These are not waived. Batch 11's financial NOT READY
verdict is not changed to READY by this implementation.

Final diff/preservation validation follows below. **Stop after Batch 12.**

### Final preservation and stop evidence

- Full diff for the three existing deployment files was reviewed along with all
  new workflow/tool/runtime files. No automatic production event, branch reset,
  server build, inline credential or unrelated financial edit was added.
- Pre-batch manifest: **355 existing versionable files**. None missing;
  **352 remain byte-identical**. Only deploy.yml, deploy.sh and the frontend
  Dockerfile changed. Seven new paths are exactly those in the inventory above.
  All previous tracked/untracked commission work, tests, frontend, reports and
  unrelated template work remain present and byte-identical.
- `git diff --check`, new-file whitespace, report formatting, Python/JSON/YAML and
  shell/heredoc syntax checks passed. Existing LF/CRLF notices are normalization
  warnings, not failures.
- Final branch **main**, HEAD unchanged, index empty. No staging, commit, push,
  branch change, reset, stash, clean, deployment, workflow trigger, GitHub setting
  change, production access or persistent database operation occurred.

**Batch 12 local implementation complete. Deployment remains disabled/blocked
pending separate evidence, configuration, validation and authorization. Stopped.**
