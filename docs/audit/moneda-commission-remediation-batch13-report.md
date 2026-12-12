# Moneda Calculator Batch 13: isolated replica-set transaction validation

Date: 2026-12-11 (Asia/Calcutta). Existing main, HEAD
`1af03028b1c7784ac428cbc862b485cbb01e5f68`.

## Executive verdict: NOT VERIFIED

**Actual MongoDB transaction safety cannot now be considered verified.**
No safe, available isolated replica set was identified. Runtime validation
stopped at the environment gate as requested. No standalone, mock, MemoryStore,
successful build or code inspection is counted as replica-set evidence.

Exact blocker: Docker CLI is installed, but its local Docker Desktop engine
named pipe is unavailable. MongoDB server/shell/tools are not on PATH; no server
binary was found in the standard installation directory or the bounded portable
test-cache locations checked. The repo contains no ready isolated replica-set
integration harness/endpoint configuration. No installation, engine/service
start, container creation or alternative shared-database connection was attempted.

## Environment and topology assessment

| Item | Observed evidence and limitation |
| --- | --- |
| Docker CLI | Present under the user's Docker Desktop resources/bin directory. Presence does not imply a running engine. |
| Selected context | desktop-linux, endpoint npipe:////./pipe/dockerDesktopLinuxEngine; verified local before querying engine. No remote Docker endpoint was contacted. |
| Engine query | docker info --format '{{.ServerVersion}}' failed: named pipe not found / "The system cannot find the file specified." No server version obtained. |
| Native binaries/tools | Get-Command mongod,mongosh,mongo,mongodump returned none. Standard Program Files/MongoDB directory absent. No claim that every drive/file was searched. |
| Portable caches | User .cache/mongodb-binaries, LocalAppData/mongodb-binaries, and workspace node_modules/.cache/mongodb-memory-server all absent. |
| Processes/listeners | No mongod/mongosh/mongo process or listener at 27017-27019 was returned by read-only metadata queries. This is not proof that no service exists at any other port/location or an authorization to borrow an unidentified database. No connection was made. |
| Dedicated test configuration | No process-environment variable name matching isolated/test/replica Mongo patterns was returned. No variable values or environment files were printed/read. Repository search found mocked startup tests and application config, not a declared disposable test replica set. Other uninspected configurations remain unknown. |
| Repository Compose | mongo:7, named persistent volume, ping healthcheck, no --replSet/init. This is a standalone definition, unsuitable for this acceptance test; it was not started or repurposed. |
| Existing tests | test_mongo_startup.py uses FakeClient; lifecycle tests use MemoryStore/MagicMock for adapter behavior. They are not actual replica-set infrastructure. |
| Installed driver | PyMongo **4.15.1**, read through package metadata only. No MongoClient was instantiated. |
| Actual runtime topology used | **None.** No members, primary, election, server version, hello result, session or transaction was observed. Replica set used: **NO**. |

Batch 5's original environment blocker was independently rechecked rather than
assumed unchanged. Historical production Atlas reports are not an available
isolated test environment and were not used as a target. Application Mongo URI
configuration was not borrowed or probed: a configured URI is not proof of
disposability or authorization for integration writes.

## Exact read-only assessment commands

```powershell
git status --short --branch
Get-Command mongod,mongosh,mongo,mongodump,docker -ErrorAction SilentlyContinue
docker context show
docker context inspect --format '{{.Endpoints.docker.Host}}'
# Executed only after confirming a local npipe/unix endpoint:
docker info --format '{{.ServerVersion}}'
Get-Process mongod,mongosh,mongo -ErrorAction SilentlyContinue
Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
  Where-Object { $_.LocalPort -in 27017,27018,27019 }
python -c "import pymongo; print('Installed PyMongo:',pymongo.version)"
```

Also checked the bounded installation/cache paths above with Test-Path and
conditional Get-ChildItem, inspected only test-variable **names**, and searched
backend/scripts/docker/.github/Compose files for replicaSet, replSet, TEST_MONGO,
MONGO_TEST and MongoMemoryReplSet/mongodb-memory-server configuration. No .env
file, credential value, URI secret, production evidence payload or process
command line was inspected. Those commands establish availability only, not
database correctness.

## Scenario results and genuine-runtime evidence

All scenarios below: topology **none**, replica set **not used**, test command
**not executed because environment gate failed**, database state verification
**not performed**. There is no simulated result presented as runtime validation.

| Scenario | Existing Moneda path requiring real validation | Expected acceptance / observed result |
| --- | --- | --- |
| A. Atomic rollback | publication.atomic; publication/confirm_receipt/settlement command callbacks | Inject an intermediate write failure, compare every source/receipt/ledger/mirror/settlement/audit/counter before/after and prove no partial commit. **NOT RUN; NOT VERIFIED.** |
| B. Concurrent settlement | signed approval/payment -> source locks -> current projection/conditional lifecycle update | Competing requests must produce one authorized transition or safe conflict/retry, never double reservation/debit/payout. **NOT RUN; NOT VERIFIED.** |
| C. Identical authorized retry | approve/finish request identity and stored committed results | Same actor/key/payload must preserve original result with no extra movements. **NOT RUN; NOT VERIFIED on Mongo.** Earlier unit evidence is not substituted. |
| D. Real transaction conflict | same-source concurrent Mongo writes, ClientSession.with_transaction | Produce an actual server conflict, record retry attempts/outcome/time bounds and reconcile the final graph. **NOT RUN; NOT VERIFIED.** No bounded retry guarantee inferred from code alone. |
| E. Receipt and ledger consistency | confirm_receipt, conditional finish, append-only movements and reconciliation | Verify valid updates and rejected stale/invalid updates, unchanged original accruals, exact liabilities/reservations/recovery. **NOT RUN; NOT VERIFIED.** |
| F. Failover/transient errors | real primary stepdown/election in disposable multi-member topology, existing driver/application retry paths | Capture interruption/recovery/uncertain outcome and prove no duplicate financial effects. **NOT RUN; NOT VERIFIED.** No fake stepdown or simulated session counts as failover. |

Relevant code was inspected only to identify the future acceptance paths:
publication.atomic uses start_session/with_transaction with snapshot read concern,
majority write concern and PRIMARY preference, and has no sequential financial
fallback. These are implementation properties, not evidence that this deployment
has passed the scenarios. No failure injection or financial command ran here.

## Defects, fixes and release gate

No runtime defect was discovered because runtime execution was unavailable.
No application, workflow, test, infrastructure or financial-policy correction
was made. No regression tests were added solely to produce simulated acceptance.
The existing release-gate JSON remains unchanged with
mongodb_replica_set_acceptance **NOT_VERIFIED**; no gate was waived.

No backend/unit/mock or build suite was rerun for this report-only batch. Those
would not resolve this blocker. Validation consisted of current environment
assessment, report formatting, git diff --check and byte-preservation checks.
No passing test count is offered for any required Mongo scenario.

## Required next step and remaining risks

Provide an existing **explicitly disposable, isolated** local replica set with
synthetic data and a test-only endpoint, or separately authorize ordinary local
tool/engine setup. System package installation, starting/modifying host services,
privileged containers and external provisioning were not authorized and were
not used. Do not point tests at production Atlas, an application database or an
unidentified localhost service.

Before execution, establish ownership/isolation, loopback/test-network binding,
unique disposable database names and test-only privileges, compatible server/
driver settings and actual replica-set identity. Record sanitized hello/topology
evidence from that authorized target. A safe multi-member set with another
electable primary is needed for genuine failover; a single-member replica set
cannot prove election to a different member. Match the separately approved
intended topology as closely as possible without assuming production details.

Then exercise the actual service/transaction code with isolated fixtures, record
before/after database state, retry counts and reconciliation evidence, and clean
up only the explicitly owned disposable resources under that authorization.
No exact nonexistent integration-test filename/command is claimed in this report;
the current mocks require a real isolated harness before runtime acceptance.
Until required scenarios pass, retain NOT_VERIFIED and keep release blocked.

Customer payouts and all commission, beneficiary, currency, quarantine, startup,
signature and recovery policies are unchanged. No production/shared database
access, persistent application DB mutation, migration, deployment, workflow
trigger, commit, push, branch switch/creation, reset, stash, clean or discard
operation occurred. No resources were created that require DB/container cleanup.

Final branch/index/worktree and preservation evidence follows below.
**Stop after Batch 13; do not begin Batch 14.**

## Final validation and preservation

Report Markdown fences/whitespace and `git diff --check` passed. Existing Git
LF/CRLF notices are normalization warnings. Pre-batch manifest contained
**362 versionable files: all remain byte-identical, none missing**. Exactly one
new file was added: this report. All prior tracked/untracked implementation,
tests, deployment safeguards, reports and unrelated work remain preserved.

Final branch **main**, HEAD unchanged, index empty. No staging, commit, push,
deployment or persistent database operation occurred. **Batch 13 stopped with
MongoDB transaction safety NOT VERIFIED.**
