# Moneda commission Batch 5: isolated MongoDB transaction validation

Date: 2026-12-11 (Asia/Calcutta). Checkout: `W:\Moneda Calculator`.
Branch: existing `main`. HEAD: `1af03028b1c7784ac428cbc862b485cbb01e5f68`.

## Verdict

**Transaction safety release gate: NOT VERIFIED.**

Real replica-set integration execution stopped at the environment assessment,
as explicitly required by the request. Docker CLI exists but its local engine
named pipe is absent; neither `mongod` nor `mongosh` is on PATH. No disposable
replica set was established. No real rollback, concurrency, retry, failover,
settlement, reversal or startup-repair database acceptance is claimed.

This is validation/reporting only. No application, configuration or test source
was changed. The OC read regression and other release gaps were not remediated.

## Sources inspected and topology established

Read the Batch 3 release validation and Batch 4A startup repair reports, relevant
Step 3 lifecycle, Step 4 ledger and Step 5 settlement reports, and current
`publication.py`, MongoStore initialization/index configuration and existing
lifecycle, settlement, startup-repair and Mongo-startup tests. The optional
`moneda-commission-remediation-batch4b-report.md` is absent.

| Requirement | Repository/local evidence |
| --- | --- |
| Transaction-capable topology | `backend/app/finance/publication.py:atomic` requires Mongo sessions and multi-document transactions. A replica set or transaction-capable sharded cluster is required; standalone cannot satisfy the financial boundary. |
| Repository server declaration | `docker-compose.yml` declares `mongo:7`, a named persistent volume and ping healthcheck. It has no replica-set command or initiation. This is a standalone definition, not proof of the intended production topology. |
| Driver requirement | `backend/requirements.txt`: `pymongo>=4.14.1,<5`. Installed driver: **4.15.1**, local constants minimum server **4.2**, minimum wire version **8**. These are compatibility floors, not a deployment recommendation. |
| Transaction options | `client.start_session()` / `session.with_transaction`, `ReadConcern("snapshot")`, `WriteConcern("majority")`, `ReadPreference.PRIMARY`. Nested TransactionStore calls join the existing session. |
| Store connection | retryReads/retryWrites true; selection timeout 10 seconds, connect 5 seconds, socket 10 seconds. Startup pings and prepares indexes; ping does not establish transaction readiness. |
| Conflict/duplicate assumptions | Source lifecycle revision writes coordinate conflicting financial commands. Session-bearing adapter forwards database operations in one transaction. Deterministic IDs and unique source/allocation/parent constraints protect repeated identities; real Mongo conflict/index behavior is unverified here. |
| Failure behavior | PyMongo errors map to sanitized 503 `COMMISSION_TRANSACTION_FAILED`; no sequential-write fallback. Unknown commit results require retry/reconciliation of the same operation, not an assumption of rollback. |
| Unknown deployment details | Actual production server patch version, topology, member count, election settings, FCV, authentication/transaction privileges, index readiness, majority availability and resource limits were not inspected and are unknown. Compose leaves the backend URI externally configured; it does not establish the actual backend target. |

## Isolated environment assessment

Read-only commands executed from the checkout:

```powershell
Get-Command docker,mongod,mongosh -ErrorAction SilentlyContinue | Select-Object Name,Source
docker context show
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker --context desktop-linux info --format '{{.ServerVersion}}'
python -c "import pymongo; from pymongo.common import MIN_SUPPORTED_SERVER_VERSION,MIN_SUPPORTED_WIRE_VERSION; print('PyMongo',pymongo.version,'minimum server',MIN_SUPPORTED_SERVER_VERSION,'minimum wire',MIN_SUPPORTED_WIRE_VERSION)"
```

Observed:

- Docker CLI: `C:\Users\athul\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe`.
- Selected context: `desktop-linux`; endpoint: `npipe:////./pipe/dockerDesktopLinuxEngine`.
- Engine query failed: named pipe not found, "The system cannot find the file specified."
- No `mongod` or `mongosh` command resolved on PATH. This does not assert no binaries exist anywhere on the machine.
- No running Mongo server version was obtained; `mongo:7` is only the repository image declaration.

Missing prerequisite: an available ordinary local development container engine,
or available local MongoDB server tooling, with a disposable synthetic replica
set independent of configured application/shared databases. Controlled election
testing also needs an electable multi-member disposable topology; a one-member
set cannot prove primary failover to another member. Target deployment details
must be established before topology parity can be claimed.

No engine/service was started or installed, and no container/volume/database was
created or changed. No host mounts, privileged containers, host namespaces,
security overrides or alternate host-access mechanism was used. No configured
Mongo URI, credentials or production data were read to seek a substitute.

## Scenario evidence matrix

Every real-server row is **NOT RUN**; no actual Mongo database before/after
state was verified. The regression evidence below is explicitly MemoryStore or
mock evidence and cannot satisfy the release gate.

| Scenario | Expected real-server acceptance | Current evidence and limitation |
| --- | --- | --- |
| Atomic rollback | Inject after intermediate writes; all receipts, accruals, ledger, reservations, settlements, links, audits and counters revert together | NOT RUN on Mongo. Existing lifecycle/ledger/settlement tests exercise synthetic rollback and fixture state. |
| Concurrent publication/financial changes | Conflict/retry or reject safely; one valid graph and exactly reconciled balances | NOT RUN on Mongo. MemoryStore thread tests serialize with an in-process lock; they do not prove server conflicts or cross-process safety. |
| Transient transaction retries | Driver abort/retry produces one committed financial effect | NOT RUN on Mongo. No real transient fault was injected. Batch 3 fake-session driver-algorithm evidence remains historical mock evidence, not rerun or promoted to integration acceptance. |
| Application idempotency | Repeating a committed operation returns original facts without duplicate accrual, reservation, cash debit or reversal | NOT RUN on Mongo. Existing synthetic lifecycle/settlement retry cases test application replay separately from driver retry. |
| Primary failover/uncertain commit | Interrupt transaction, elect another primary, recover and reconcile without duplicate effects | NOT RUN. No replica set or election occurred; no commit-acknowledgement loss experiment. |
| Settlement/reversal integrity | Atomic reservation, approval, payment recording, reversal and recovery; terminal/idempotency guards intact | NOT RUN on Mongo. Existing synthetic settlement tests exercise exact balances and injected failures. No bank transfer or provider call. |
| Batch 4A repair | Reject invalid batches before any write; apply valid batch atomically; repeat without changes | NOT RUN on Mongo. The 35 existing focused tests exercise MemoryStore snapshots, writer spies, failure injection, concurrency and mocked unsupported storage. These are not durable server rollback proof. |

## Local regression validation

No new integration test file was added or falsely marked as skipped/passing:
the explicit environment gate stopped integration execution before setup.
Existing isolated suites were selected for relevant commission and repair
regression evidence:

```python
pytest.main([
    'backend/tests/test_commission_calculation.py',
    'backend/tests/test_commission_lifecycle.py',
    'backend/tests/test_commission_ledger.py',
    'backend/tests/test_commission_settlements.py',
    'backend/tests/test_commission_remediation_batch4a.py',
    'backend/tests/test_mongo_startup.py',
    '-q', '--tb=short', '--show-capture=no', '-p', 'no:cacheprovider'
])
```

The command was passed to `python -` via a PowerShell single-quoted here-string
with this isolation prelude (followed by `import pytest` and the invocation above):

```python
import os, sys, tempfile, socket, dotenv
from pathlib import Path
dotenv.load_dotenv = lambda *a, **k: False
for key in list(os.environ):
    if key.startswith(('ZOHO_', 'MAIL_', 'MONGODB_', 'SUPERADMIN_', 'IP_GEO_',
                       'GPS_', 'EXCHANGE_RATE_', 'FLASK_')) or key in {
        'SECRET_KEY', 'INTEGRATION_ENCRYPTION_KEY', 'RATELIMIT_STORAGE_URI',
        'DEMO_MODE', 'AUTO_SEED', 'DEV_AUTH_BYPASS'}:
        os.environ.pop(key, None)
os.environ.update(SECRET_KEY='isolated-test-only',
                  INTEGRATION_ENCRYPTION_KEY='isolated-test-only', MONGODB_URI='',
                  RATELIMIT_STORAGE_URI='memory://', AUTO_SEED='false', DEMO_MODE='false')
sys.path.insert(0, os.path.abspath('backend'))
from app.config import Config, TestConfig
folder = Path(tempfile.mkdtemp(prefix='moneda-batch5-regression-'))
for config in (Config, TestConfig):
    config.PDF_DIRECTORY = folder / 'pdf'
    config.UPLOAD_DIRECTORY = folder / 'uploads'
def denied(*a, **k):
    raise RuntimeError('Outbound network disabled during isolated tests')
socket.socket.connect = denied
socket.create_connection = denied
```

**Result: 277 passed in 29.78 seconds, exit 0.** No failures, skips or
deselections were reported. The 35 Batch 4A cases are included in this total.
These suites use synthetic MemoryStore and mocks; `test_mongo_startup.py`
uses fake clients and does not connect to MongoDB.

The selected suites passed in the documented Batch 3/4A baseline and still
pass. The broader baseline failures (including receipt-session authorization
and legacy OC reads) are outside this selection and were not rerun or claimed
fixed. No new failure occurred requiring baseline classification.

`git diff --check` passed. Existing LF/CRLF normalization warnings are not
whitespace failures. The added report was also checked for trailing whitespace.

Final preservation comparison: **all 340 pre-existing versionable files remain
byte-identical, none missing**. Exactly one new file was added: this report.
Branch remains `main`, HEAD unchanged, index empty. Existing tracked/untracked
commission, frontend, tests, reports and unrelated template work remain intact.
No branch creation/switch or history/discard operation occurred.

## Remaining release limitations

Real rollback, concurrent uniqueness/conflicts, transaction retry, uncertain
commit, election recovery, settlement/reversal and startup repair acceptance
remain outstanding. Full-history repair size and transaction duration were not
benchmarked. Neither the unavailable environment nor passing synthetic tests
establishes production correctness. No unrelated release finding was fixed.

No production/shared database access, production credentials, persistent database
changes, migrations, deployment, VPS action, staging, commit or push occurred.
Synthetic MemoryStore writes and Temp test document artifacts only were used.
