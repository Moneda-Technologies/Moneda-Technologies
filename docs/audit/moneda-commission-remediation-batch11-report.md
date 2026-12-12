# Moneda Calculator Batch 11: deployment safeguards and release workflow audit

Date: 2026-12-11 (Asia/Calcutta). Checkout: `W:\Moneda Calculator`.
Existing branch `main`, HEAD `1af03028b1c7784ac428cbc862b485cbb01e5f68`.

## 1. Executive verdict

**NOT READY. Audit only; no deployment changes implemented.**

The sole repository workflow deploys on every push to main with no test job,
approval environment, concurrency guard or commit-bound release artifact.
The remote script hard-resets the server checkout to the latest origin/main,
builds there, starts Compose detached and prints container status. It does not
prove application readiness, run commission acceptance or implement rollback.
Documentation-only pushes can trigger this exact deployment path.

Local remediation tests are useful engineering evidence; they are not enforced
release gates. Real MongoDB transaction/rollback/concurrent settlement/retry/
failover validation remains **NOT VERIFIED**. Startup can independently mutate
configuration/index metadata, and backward data compatibility/backup restoration
has not been demonstrated. Production host trust and recovery concerns in the
historical security reports are not cleared by application health or this audit.

## 2. Deployment architecture and triggers

Verified from `.github/workflows/deploy.yml` (the only workflow found):

| Question | Actual repository behavior |
| --- | --- |
| Event | push, restricted to branch main. |
| Does main push deploy? | Yes, the workflow attempts SSH deployment on every main push, subject to externally enabled Actions, available secrets and successful SSH. No workflow condition distinguishes code from documentation. |
| Pull requests | No pull_request or pull_request_target trigger. A merge/push onto main triggers the push path. |
| Manual deployment | No workflow_dispatch input/trigger. GitHub rerun of an existing run is a separate capability, not an approval mechanism or release interface defined here. A shell operator can also execute deploy.sh; no repository-enforced validation gate protects that path. |
| Docs-only changes | Deploy, because no paths/paths-ignore filter or change classifier exists. This report would also be in scope of a main push. Nothing was pushed. |
| Jobs | One ubuntu-latest job, one appleboy/ssh-action@v1.2.2 step. No checkout/build/test job on the Actions runner. |
| Target | Secret-referenced VPS_HOST/VPS_USER/VPS_SSH_KEY; fixed remote path /opt/apps/moneda/calculator. No staging/production input, environment name or separate credentials reference. Actual secret values/target were not retrieved. |
| Manual approval | No environment or approval dependency is referenced by this job. No manual approval control is enforced by this YAML. External repository/organization restrictions are unknown, not assumed absent. |
| Concurrency | No workflow/job concurrency key, deployment lock or script-side flock. Overlapping runs/operators can fetch/reset/build/recreate the same checkout/project. |
| Supersession | No cancellation policy. There is no proven safe cancellation boundary, drain or abort/recovery procedure. Killing an SSH/Actions run is not proof that remote commands stop or data rolls back. |

Execution chain: Actions SSH step -> existing server checkout's deploy.sh ->
git fetch origin main -> git reset --hard origin/main -> docker compose build ->
docker compose up -d -> docker compose ps. The reset is a **finding**, not an
operation performed in this audit. It discards tracked server edits and conflicts
with the project's preservation rule; it does not remove untracked server files.
Such untracked files could also influence a server-side Docker build.

The workflow executes the server's already-present script; it does not first
retrieve a verified script for the triggering commit. That script then fetches
the latest branch tip rather than github.sha. A rerun of an older Actions event
can therefore deploy newer code, and server script/origin drift is not checked.
No deployment receipt records exact source SHA, image digests and manifest.

Compose describes a frontend nginx container, Gunicorn backend (2 workers,
4 threads each), Mongo 7 and Redis 8, with named Mongo/Redis/PDF/upload volumes.
Frontend/backend ports bind to loopback 3005/5005. Repository nginx expects TLS
termination at a host ingress; that ingress and live HTTPS were not accessed.
Mongo URI is externally configured; Compose's local Mongo service does not prove
the backend uses it. Frontend proxies /api to backend:5005.

## 3. CI/CD and release gates

| Gate | Enforced by deployment? | Evidence |
| --- | --- | --- |
| Backend pytest / startup / commission regressions | No | No test command or needs dependency in workflow/script/Dockerfile. Installing pytest is not running it. |
| Frontend unit/browser tests | No | npm run build does not run node --test or Chromium fixtures. |
| TypeScript | Indirectly during image build | Frontend Dockerfile runs npm ci then npm run build; package script is tsc --noEmit && vite build. Type failure stops that Docker build. |
| Production frontend build | During remote image build only | docker compose build invokes frontend Dockerfile. Not a separately tested, retained artifact promoted through environments. |
| Backend image build/dependency install | During deployment | Python image installs requirements. No backend syntax/compileall/lint/test command. |
| Lint / formatting / diff checks | No | No configured workflow gate for these. Local checks do not become mandatory CI. |
| Required workflow success | No repository-defined dependency | Only deploy job. Branch/ruleset required checks, bypass permissions and deployment restrictions were not queried. |
| Dependency/security checks | None observed in workflow/config | No CodeQL, dependency review/audit, secret scan, image scan, SBOM or attestation step/config found in reviewed deployment files. Account-level security services remain unknown. |
| Health/smoke acceptance | No application readiness gate | Only Compose Mongo ping healthcheck. Backend/frontend have no declared healthcheck. depends_on for frontend only requires backend service start. deploy.sh does not use up --wait, curl health/API, or inspect app error/reconciliation state. |
| Mongo transaction acceptance | No | Neither deploy nor health verifies financial transactions/topology or required scenario evidence. |

`set -e` in deploy.sh stops when an executed command fails; it does not undo a
reset/build/recreation or wait for Gunicorn startup to succeed. The outer SSH
script contains no explicit fail-fast/cwd verification. `docker compose ps` is
a status listing, not a readiness assertion. Detached startup can be reported
successful while the application later fails initialization/restarts.
Docker documents a separate readiness wait option; none is used here.
[Docker Compose up reference](https://docs.docker.com/reference/cli/docker/compose/up/).

Bypass paths include direct main pushes, docs-only pushes, reruns against a
moving branch tip and direct server execution. A hypothetical required CI check
before merging would not itself prove these paths deploy the validated SHA.

## 4. Environment, secrets and authority

Verified: SSH credentials are referenced using Actions secrets, not embedded
literal values in YAML. Workflow/script contain no explicit echo of key values,
set -x or environment dump. .gitignore excludes environment/credential-like local
files and generated assets; .dockerignore filters .env and selected generated/
dependency paths. Runtime .env supplies backend configuration. These controls
do not prove the complete Docker context or downstream logs are secret-free.
No secret values, environment files, cookies, keys or production credentials
were requested or inspected for this audit.

Gaps/unknowns:

- No job environment; environment-scoped secret release/required reviewers are
  not attached to the deployment job. Repository versus organization secret
  source, access policies and actual protection settings are unverified.
- GITHUB_TOKEN permissions are unspecified. Effective inherited permissions are
  unknown; do not assume write-all or contents-read. No explicit token is needed
  by this YAML's SSH script, but actions can access the job token context.
- Third-party SSH action is pinned to a movable version tag, not immutable commit
  SHA. No explicit host fingerprint pin is supplied in workflow inputs. The
  transitive action implementation/defaults and runner/server identity were not
  verified; a public tagged-action page fetch failed and was not substituted
  with claims about unseen code.
- No OIDC/short-lived deployment credential, restricted server controller or
  forced-command boundary is established by these files. Actual SSH account
  privileges, remote origin, key restrictions and Docker authority are unknown.
- Server images are rebuilt from mutable source/dependencies. Frontend npm ci
  uses its lockfile, but Python requirements use version ranges without hashes.
  Base images use tags (python:3.12-slim, node:22-alpine, nginx:1.27-alpine,
  mongo:7, redis:8-alpine), not digests. No trusted registry retention, signature,
  SBOM or artifact provenance verification is in this chain.
- No USER directive in runtime Dockerfiles; default root inside these images
  is not reduced. Compose does not request privileged containers, host mounts,
  host PID/network namespaces or mount the Docker socket. Docker administration
  still has significant host authority, which cannot be certified from YAML.

Recommended explicit least-privilege permissions, immutable action pins and
careful secret/log handling follow GitHub's documented hardening guidance.
[GitHub secure-use reference](https://docs.github.com/en/actions/reference/security/secure-use).

Historical local security reports from 27 November document unresolved host
trust/recovery concerns and broad database authority at that time. They also
describe external Atlas metadata and missing file/restore verification. These
are **dated evidence**, not a current production access result. No present-day
host clearance, rotation, containment, principal privilege or backup status is
verified here. Do not use the old compromised/untrusted environment as proof
of a safe release target without an independently approved assessment.

## 5. Database deployment/startup safety

There is no distinct migration/preflight stage, schema compatibility declaration,
backup checkpoint or migration approval in deploy.sh. Restarting Gunicorn imports
backend/run.py -> create_app. With two workers and without --preload, application
construction can occur in multiple worker processes; restart loops repeat it.

Batch 9 inventory applies: store index DDL/configuration metadata preparation,
opt-in seed, schema/catalog/assignment synchronization, quotation preflight,
receipt transaction, quotation transaction, OAuth status credential migration,
device-limit initialization and optional login worker setup. Startup is not
globally atomic. Some independent bootstrap/index/config writes can survive a
later failed startup. Old and new processes may overlap during partial deployment;
there is no coordinated writer/job quiescence or demonstrated cross-version
compatibility acceptance.

Batch 4A receipt and Batch 9 quotation repairs preflight/revalidate/apply through
the existing transaction helper; ambiguous evidence fails closed rather than
inventing amounts/currency. They do not make all bootstraps atomic. Health ping/
index readiness does not establish multi-document transaction capability.
The bundled Mongo definition is standalone (no replSet/init), insufficient for
the transaction boundary if used. Historical reports of an external replica set
do not replace isolated rollback/race/failover proof or today's target verification.

Batch 5 remains NOT VERIFIED: no new isolated replica-set evidence was found in
the reviewed later reports. No application startup, migration, repair, seed,
index creation or persistent DB probe was executed in Batch 11. The normal
recovery CLI also constructs the app; its startup side effects must be included
in an approved operational recovery plan.

## 6. Rollback and recovery assessment

**No demonstrated executable rollback exists in the release path.**

The repository has historical incident recovery/data-dependency plans and Git
history, but no retained known-good image manifest, registry retention policy,
rollback command, traffic-switch strategy or restore rehearsal integrated into
deployment. Old Docker images might remain on a host; availability/digests were
not inspected and cannot be relied on. Rebuilding an older commit with floating
dependencies is not reproducing its original artifact.

If reset/build fails, remote checkout may already have changed while old
containers continue. If up partially succeeds, services can be mixed-version or
unready while other components have restarted. set -e stops further script
commands but supplies no compensating rollout or database rollback. Named volumes
persist across container recreation; persistence is not a consistent backup.
The script has no volume deletion command, but none of these facts establishes
recoverability.

An older application may not understand new exact ledger/movement/version fields,
conditional settlements, authorization signatures, quarantines or durable jobs.
Rolling back code can reintroduce bypasses while keeping new financial data.
Forward writes, index changes and independent startup mutations are not undone
by selecting older code. No safe down-migration/data restore strategy is proved.

Batch 8 jobs have stable identity, conditional claims, leases and a manual drain
CLI; no periodic commission recovery schedule is installed in repo deployment.
An old release may leave jobs unprocessed or fail to enqueue new work. Multiple
versions/workers can overlap. Stale-lease/provider acceptance ambiguity still
permits duplicate mail/uploads, although recovery does not replay financial
commands. Do not attempt to fix missing artifacts by re-finalizing/re-paying.
Unknown commit outcomes require same-operation review/idempotent recovery, not
an assumption of rollback. Backups must cover Mongo plus uploads and required
document/WorkDrive dependencies; restore and remote file availability remain
unverified. Secret rotation must preserve/recover integration-token encryption
and intentionally handle session/signature invalidation.

## 7. Commission release gate assessment

| Gate/control | Status at audit |
| --- | --- |
| Real isolated replica-set transaction acceptance | **NOT VERIFIED** (Batch 5). |
| Mongo rollback / transaction-conflict / concurrent settlement | **NOT VERIFIED**; synthetic lock/rollback tests are not server evidence. |
| Driver retry, uncertain commit, primary failover | **NOT VERIFIED** against actual replica set. |
| Customer payouts | **Blocked in current source** by beneficiary/eligibility restrictions; not a production verification. |
| Historical quarantine | Batch 10 computed review state, nullable unknown balances and archive guards present; no real historical inventory/resolution/migration performed. |
| Fresh action authorization | Batch 7 signed actor/action/state authorization and conditional transitions present; no deployment-time acceptance gate. |
| Side-effect recovery | Batch 8 durable records/CLI present; manual drain/terminal review still required; no provider exactly-once guarantee. |
| Startup safety | Batch 9 local boundaries/diagnostics present; independent bootstrap/index partial-mutation and real-Mongo gates remain. |
| Automated CI/release acceptance | **Not enforced** by this repository deployment workflow. |
| Production backup/restore, trusted target, rollback compatibility | **UNVERIFIED**. |

Previous test counts are historical phase evidence (for example Batch 10's
258 focused passes and 591 broader passes, plus documented baseline failures).
They were not rerun by this audit or converted into a clean full-suite claim.
The uncommitted/untracked remediation work is not a deployable approved release
artifact merely because it is present in this checkout.

## 8. Prioritized safeguards proposed for separate approval

| Priority | Proposed safeguard and acceptance evidence |
| --- | --- |
| P0 | Separate code push from production release authorization. Retain main-only development; run CI on main, require explicit approved production promotion of an already validated SHA/digest. Docs-only pushes must not deploy production. Demonstrate a main push/doc-only change cannot reach deployment. |
| P0 | Close real Mongo acceptance and target identity/topology/privilege gates using an approved disposable environment, then separately approved staging validation. Cover rollback, concurrent approval/payment/reversal, retries, uncertain commit, failover and startup repairs. No financial release before required scenarios pass. |
| P0 | Independently establish a trusted deployment target and verified consistent backup/isolated restore with document/upload dependencies. Address historical security concerns via separate approved work, not blanket host access or unsafe Docker workarounds. |
| P1 | Add enforceable backend/commission/access/startup/recovery/quarantine and frontend unit/TypeScript/build/security checks. Triage known failing baseline explicitly; do not silently skip failures. Validate the production Python/container environment as well as development tests. |
| P1 | Bind deployment to a tested immutable main commit and retained image digests/manifest. Build once, promote same artifacts; verify provenance/signatures and authorized remote target/controller. Remove destructive checkout reset; fail on unexpected server state. |
| P1 | Attach production environment approvals, separate staging/production secrets and least privilege. Verify plan/visibility supports required reviewers, prevent inappropriate bypass/self-approval, and inspect settings through separately authorized read-only review. |
| P1 | Serialize deployments at both workflow and remote controller. Queue an already-mutating rollout rather than blindly cancelling it; test failure/cancellation boundaries and prevent concurrent manual execution. |
| P1 | Add explicit readiness, version/manifest and financial safe-read smoke acceptance, bounded timeout and observable failure. A health ping alone is insufficient. Provide a tested rollback to retained compatible artifact or forward-recovery procedure, with writer/job coordination. |
| P1 | Separate/approve schema/index maintenance and validate expand/contract compatibility and partial failure. Ensure rollback cannot run unsafe legacy startup over newly published financial graphs. |
| P2 | Pin action SHAs/base image digests, lock Python dependency resolution/hashes, minimize runtime privileges/tools, audit Docker context and logs, define explicit job-token permissions and SSH host/controller identity verification. |
| P2 | Monitor financial transaction conflicts/errors, quarantine count, side-effect backlog/leases/terminal jobs and worker availability; assign/manual recovery ownership before installing any separately approved automation. |

GitHub environment and concurrency controls require explicit workflow references
and separately configured protections; account/plan availability is not assumed.
[Deployment controls](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/control-deployments),
[environment management](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

## 9. Exact workflow/configuration reviewed

Only workflow: `.github/workflows/deploy.yml` (tracked and present on disk).
No other workflow/CI/security automation file was found under .github.

Supporting sources: `deploy.sh`, `docker-compose.yml`, `docker/backend.Dockerfile`,
`docker/frontend.Dockerfile`, `docker/nginx.conf`, `.dockerignore`, `.gitignore`,
`backend/requirements.txt`, `frontend/package.json`, `frontend/package-lock.json`
(lockfile presence/build consumption), `backend/run.py`, `backend/app/config.py`,
`backend/app/__init__.py`, `backend/app/startup.py`, finance transaction/settlement/
review/effects code, relevant Batch 3-10 reports, README/architecture and historical
security incident/data-dependency reports. No runtime environment file was read.

## 10. Evidence limits and validation

Verified: local workflow/script/config/source content and the documented prior
test/evidence boundaries. Unknown: GitHub settings/rulesets/Actions enablement,
approval availability, secret scope/values, workflow run outcomes, current host
contents/privileges, actual target topology, live backups/images/ingress and
deployed behavior. No connector/account/VPS/database access was used to fill
those gaps. Public GitHub/Docker documentation was consulted only for semantics
and recommendations; it does not certify repository settings or infrastructure.

Audit-only: no pytest, application import/startup, build, Docker, SSH, provider,
migration, restore, workflow dispatch/rerun or production probe was executed.
Validation is report structure/whitespace, git diff --check and byte-preservation
manifest comparison. No implementation/configuration change was made.

## 11. Proposed separately approved remediation plan

1. Review this report and authorize a precise release-workflow design while
   retaining main-only development. Prepare concrete YAML/script/controller
   changes locally, including commit-bound CI/promotion and preservation behavior.
2. Independently authorize the required GitHub settings/credentials/controller
   review; document before/after protections and effective permissions. No settings
   are changed by this report.
3. Establish disposable Mongo acceptance and trusted staging/backup/restore
   evidence. Validate negative deployment, stale SHA, concurrency, missing approval,
   failed startup, recovery backlog and rollback scenarios without production writes.
4. Present the exact reviewed artifacts, settings changes, test evidence, data
   compatibility/rollback procedure and remaining risks for approval. Commit/push
   requires separate authorization; existing workflow means a push can deploy.
5. Production release/cutover is another explicit authorization after gates close.
   No production command, deployment change or next batch is started here.

Final preservation/format validation follows below. **Stop after Batch 11.**

### Final validation and preservation

- Report has all eleven required sections, balanced Markdown fences and no
  trailing whitespace. `git diff --check` passed; existing LF/CRLF notices are
  normalization warnings.
- Pre-audit manifest: **354 existing versionable files, all byte-identical,
  none missing**. Exactly one new file: this report. Workflow, deployment script,
  all implementation/tests and prior tracked/untracked work remain unchanged.
- Branch remains **main**, HEAD unchanged, Git index empty. No staging, commit,
  push, reset, branch operation, cleanup, deployment or persistent database
  operation occurred. No GitHub settings/secrets/environments were changed and
  no workflow was triggered.

**Audit complete. NOT READY. Stopped after Batch 11 without implementation.**
