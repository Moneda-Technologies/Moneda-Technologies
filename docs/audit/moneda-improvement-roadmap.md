# Moneda prioritized improvement blueprint

28 November 2026. Assessment only. This register supplies the required problem/current implementation, proposed solution, business/technical impact, risk, dependency, complexity, priority and file/module scope for the recommendations throughout the audit. No item is approved for implementation by this document.

## Executive decisions

Retain the commercial rules and stack. Repair trust and recoverability first, then create explicit migration/transaction boundaries, then standardize the UI and optimize measured bottlenecks. Do not delay immediate security regression coverage until Phase E; E establishes broader operational maturity while every earlier change carries focused checks.

### Ten most important problems

1. **Confirmed local privilege escalation:** Admin can promote another account to Superadmin through user PATCH (A2).
2. **Dated confirmed host-root deployment authority:** coding-agent-accessible account could control rootful Docker and change host Nginx; current host trust remains unresolved (A1/A10).
3. **Dated overbroad Atlas principal:** `atlasAdmin` increases blast radius despite Atlas independence (A10).
4. **Incomplete demonstrated recovery:** backup policy/restore unverified; local signature required and logo/card/photo originals missing in prior inventory (A8/A10/D6).
5. **Signing/encryption key coupling:** naive `SECRET_KEY` rotation strands Zoho Mail and WorkDrive grants (A8).
6. **Privileged user and session boundaries:** copied cookie/session revocation and protected-role transitions need server guarantees (A2/A3).
7. **Startup modifies business data and indexes:** ordinary release/start is also a migration, complicating least privilege and rollback (B1).
8. **Financial finalization is multi-step:** local lock and compensating writes do not provide cross-process transaction atomicity (B3).
9. **Reports can silently cap datasets:** 10k/100k loads and per-record lookups threaten both correctness and latency (D1).
10. **Regression and interface consistency gaps:** 25 backend failures, narrow frontend tests, many independent page behaviors and no authenticated visual verification (C1–C4/E1/E2).

Other identified risks—OTP consume race, CSRF policy gaps, proof validation, CSV formula injection, PII logs, stale FX and job replay—are detailed in the security/architecture/performance documents; they are not dismissed by this top-ten ranking.

### Ten highest-value improvements

1. Enforce Superadmin role transitions in the backend with adversarial regression checks.
2. Preserve incident evidence and remove unrestricted production control through an independent recovery process.
3. Prove DB/file/key recovery before rebuilding; reconcile missing originals rather than copying sync flags.
4. Build a clean dedicated runtime with app-only DB authority and restricted digest-based deployment.
5. Separate integration encryption and session-signing keys through migration/reconsent, not replacement alone.
6. Remove automatic production repairs from web startup and make migrations explicit, reviewable jobs.
7. Commit financial transitions and job creation atomically, with post-commit provider dispatch.
8. Make report totals complete and query cost bounded with aggregation/projections.
9. Apply one design system/shared table/form/dialog/navigation contract to priority workflows.
10. Establish a trustworthy baseline, role/object matrix, synthetic E2E, restore drills and observed deployment gates.

## Sequencing, effort and ownership

Complexity is relative engineering effort, **not an estimate of elapsed calendar time**: Small = localized policy/component/config change; Medium = several modules with migration/compatibility/testing; Large = coordinated workflow/data/infrastructure migration. Individual items may need incident administrator, app/backend/frontend engineer, QA and Atlas/integration owner. Discovery gates can change estimates.

```mermaid
flowchart LR
 A[Phase A: trust + data protection] --> B[Phase B: explicit boundaries]
 B --> C[Phase C: design system + workflows]
 B --> D[Phase D: correctness + performance]
 A --> E[Phase E: baseline + operations]
 B --> E
 C --> E
 D --> E
```

C foundation tokens can be designed while A proceeds, but no UI delivery should bypass security/recovery gates. E1 baseline triage and focused regression start immediately. Production migration depends on accepted recovery, compatibility and smoke tests, not simply completion of a phase label.

## Phase A — Security and data protection

### A1. Independent incident containment and evidence preservation

- **Problem/current:** dated rootful Docker/SSH authority crossed host boundary; host is shared and protected evidence incomplete. **Solution:** independent-admin access/evidence inventory; approved workflow/key/socket/session containment; preserve old host and coordinate other owners.
- **Business impact:** limits continued unauthorized authority without accidental shared-service lockout. **Technical impact:** establishes a defensible recovery starting point.
- **Risk:** loss of access/evidence or peer-app outage if revoked blindly. **Dependencies:** independent console/admin custody and owner/key map. **Complexity:** Large. **Priority:** Critical.
- **Files/modules:** `docs/security/*`, `.github/workflows/deploy.yml`, `deploy.sh`; external SSH/Docker/host policy. **Acceptance:** evidence manifest retained; new independent access proven; old relevant authority denied including existing sessions/open sockets. No claim that one removed key clears the host.

### A2. Enforce protected role and account transitions

- **Problem/current:** reproduced Admin→other-user Superadmin promotion; UI filtering is the only role-option restriction. **Solution:** one actor/target transition policy, Superadmin-only protected changes, transaction-safe last-authority guard and explicit Admin allowlist.
- **Business impact:** prevents takeover of financial/security administration. **Technical impact:** consistent API-level boundaries.
- **Risk:** denying legitimate delegated admin operations; characterize allowed changes first. **Dependencies:** existing role policy and synthetic test accounts. **Complexity:** Medium (the immediate promotion guard is a smaller first slice). **Priority:** Critical.
- **Files/modules:** `backend/app/admin/routes.py`, `middleware/access.py`, `services/seed.py`, `tests/test_access_management_security.py`, `tests/test_user_deletion.py`. **Acceptance:** direct crafted PATCH denied to Admin; allowed Superadmin transition succeeds; self/last-active authority protected under simultaneous actions.

### A3. Session revocation and privileged reauthentication policy

- **Problem/current:** signed 30-day refreshed sessions; account reload blocks inactive/deleted users but copied valid cookies lack global session revocation. Privileged device exemption is intentional. **Solution:** server-side session registry or epoch checked per request; idle/absolute expiry; revoke on security changes; propose privileged reauthentication/MFA for approval.
- **Business impact:** contains stolen sessions and sensitive mistakes. **Technical impact:** enforceable incident logout across workers.
- **Risk:** user lockout/session continuity; do not silently change approved device exception. **Dependencies:** A2, approved authentication policy. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `auth/routes.py`, `middleware/access.py`, `devices/service.py`, `config.py`, login/profile UI. **Acceptance:** stolen old cookie denied after revocation/password reset, expected ordinary sessions survive nonsecurity profile edits.

### A4. Atomic OTP/challenge handling

- **Problem/current:** separate challenge read/hash-check/attempt-used writes; race is code-based risk. **Solution:** atomic consume/preconditions and incremented attempt counters, bounded verification and distributed identifier+IP throttles.
- **Business impact:** stronger account recovery/login integrity. **Technical impact:** safe simultaneous submissions across processes.
- **Risk:** consuming a valid OTP on provider/network retry; design replay response intentionally. **Dependencies:** real Mongo integration fixture, existing auth policy. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `auth/service.py`, `auth/routes.py`, `repositories/store.py`, auth tests. **Acceptance:** one successful consume under simultaneous correct submissions; max attempts cannot be raced; no plaintext code in storage/logs.

### A5. CSRF and object-authorization contract

- **Problem/current:** Origin-only conditional guard plus scattered scope checks; complete IDOR coverage unverified. **Solution:** tested CSRF token/Fetch Metadata/origin policy and central action+object scopes; generate role/resource negative cases for both API prefixes.
- **Business impact:** protects customer/financial data and browser actions. **Technical impact:** predictable 401/403/404 without relying on frontend navigation.
- **Risk:** breaking provider callbacks, legacy clients or embedded PDF behavior. **Dependencies:** endpoint inventory, callback exception design. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `app/__init__.py`, `middleware/access.py`, domain routes, `frontend/src/api/client.ts`, security tests. **Acceptance:** cross-site writes rejected; intentional callbacks work; IDs from another customer/team denied for data/files/history/retries.

### A6. PII-aware logs, location and audit retention

- **Problem/current:** redaction exists but provider bodies/messages and precise location in notification payloads need systematic treatment; DB audit is app-writable. **Solution:** field allowlists, safe diagnostics, access/retention policy, off-host protected audit export; review precise-GPS recipients and purpose.
- **Business impact:** reduces secondary privacy exposure and improves investigation. **Technical impact:** searchable correlated evidence without secrets/content.
- **Risk:** losing useful diagnostics; preserve safe diagnostic IDs/categories. **Dependencies:** retention/recipient owner decision and log destination. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `services/audit.py`, `document_archive.py`, `workdrive.py`, `auth/login_location.py`, `devices/service.py`, outbox. **Acceptance:** synthetic canary secrets/PII absent from exported logs; expiry/access policy and incident preservation exceptions tested.

### A7. Upload, DOM and export hardening

- **Problem/current:** payment proof trusts encoded bytes/type/declared size more than image asset validation; CSV does not neutralize formulas; many HTML template sinks. **Solution:** shared decode/sniff/size checks, parser limits/quarantine, safe spreadsheet export and sink review/CSP with compatibility tests.
- **Business impact:** protects operators opening documents/exports. **Technical impact:** consistent private-file contract.
- **Risk:** rejecting valid legacy files or changing CSV semantics. **Dependencies:** synthetic valid/malformed fixtures, E2E PDF requirements. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `finance/routes.py`, `customers/assets.py`, `account/signature.py`, `reports/routes.py`, frontend template/DOM helpers, proxy. **Acceptance:** malformed/base64/type/oversize payloads rejected regardless of workflow; formula-like text exports inert; unauthorized retrieval denied.

### A8. Key/grant recovery and safe separation

- **Problem/current:** encryption falls back to `SECRET_KEY`; dated Mail/WorkDrive ciphertext depends on it. **Solution:** independent encrypted recovery package, dedicated versioned integration key, resumable old-read/new-write migration or approved reconsent, deliberate session invalidation.
- **Business impact:** avoids mail/archive outage during necessary credential recovery. **Technical impact:** independently rotatable secrets with key IDs and rollback pair.
- **Risk:** irreversible token loss/old grants remain exposed. **Dependencies:** independently held old key, token inventory, integration owners, A1. **Complexity:** Medium. **Priority:** Critical.
- **Files/modules:** `config.py`, `communication/zoho.py`, `services/workdrive.py`, integration records/provisioning runbook. **Acceptance:** both grants decrypt with intended new key, provider validity checked without unintended send, ciphertext/key rollback tested; old support removed only after complete reconciliation.

### A9. Fail-closed configuration and minimal public diagnostics

- **Problem/current:** dev signing fallback, broad public health metadata and inconsistent production-header locations (Vite vs deployed Nginx). **Solution:** production invariant validation, protected detailed readiness, minimal public liveness, reviewed CSP/TLS/security headers at real ingress.
- **Business impact:** fewer insecure deployments and avoidable information leaks. **Technical impact:** deterministic startup configuration.
- **Risk:** refusing production start with legacy settings; preflight separately before cutover. **Dependencies:** B7, proxy topology and OAuth/PDF requirements. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** `config.py`, `api/system.py`, `app/__init__.py`, `docker/nginx.conf`, `frontend/vite.config.ts`, ingress config. **Acceptance:** missing/dev key fails safe; no secret/internal IDs exposed publicly; actual HTTPS/cookie/headers tested.

### A10. Clean dedicated runtime, recoverability and least privilege

- **Problem/current:** untrusted shared host, unrestricted deploy account, dated Atlas-admin principal, incomplete backup proof. **Solution:** verified restore first; clean dedicated host, app-only Atlas credential, isolated staging, immutable digest releases through nonwritable restricted controller, hardened non-root containers and private storage; preserve old evidence.
- **Business impact:** reduces broad incident blast radius and downtime risk. **Technical impact:** clear administration/deploy/runtime/migration boundaries.
- **Risk:** data/key/file gaps, wrong DB or startup mutation, duplicate workers, DNS rollback to untrusted host. **Dependencies:** A1/A8, B1 migration preflight, E1/E2/E4 gates, file recovery. **Complexity:** Large. **Priority:** Critical.
- **Files/modules:** Compose/Dockerfiles/workflow/deploy scripts; Atlas role/allowlist, backups, uploads, ingress/TLS and independent controller. **Acceptance:** DB identity/restore+file manifests, denied host-control attempts, valid TLS/proxy/cookie/GPS, correct mail identities, rollback rehearsal and approved cutover; no production DB relocation required.

## Phase B — Architecture and code quality

### B1. Move migrations/repairs out of web startup

- **Problem/current:** create_app and index initialization write business records and change indexes despite AUTO_SEED off. **Solution:** versioned dry-run/checkpoint migration runner under separate identity; read-only web readiness.
- **Business/technical impact:** predictable rollout, rollback and narrower runtime DB role. **Risk:** canonical catalogue updates omitted without explicit release checklist. **Dependencies:** inventory every startup sync/repair and snapshot invariants. **Complexity:** Large. **Priority:** High (cutover prerequisite).
- **Files/modules:** `app/__init__.py`, `repositories/store.py`, `services/seed.py`, finance/quotation repairs, `manage.py`. **Acceptance:** start two workers twice against isolated fixture and observe zero data/index changes; explicit migrations converge and report counts.

### B2. Extract domain application services incrementally

- **Problem/current:** overloaded admin/order/finance routes contain most orchestration. **Solution:** one command service at a time with pure calculations, policy and typed repository boundaries; keep HTTP compatibility adapters.
- **Business/technical impact:** safer maintenance and smaller review scope. **Risk:** subtle pricing/history behavior drift. **Dependencies:** E1 characterization and B4 contracts. **Complexity:** Large. **Priority:** High.
- **Files/modules:** `admin/routes.py`, `orders/routes.py`, `finance/routes.py`, quotations/services/business logic. **Acceptance:** unchanged approved example totals/statuses/recipients and route responses under characterization suite.

### B3. Transactional financial commands and outbox

- **Problem/current:** unique indexes help idempotency but multi-document finalization/payment/credit transitions use sequential writes/compensation. **Solution:** explicit UoW, revision preconditions, payload-bound idempotency and committed jobs.
- **Business/technical impact:** avoids mismatched payments/orders/incentives and lost notifications. **Risk:** transaction retries/duration, external effects repeated. **Dependencies:** B2/B6, real replica-set tests; external effects after commit. **Complexity:** Large. **Priority:** High.
- **Files/modules:** orders/finance/quotations routes+services, store, document archive/outbox. **Acceptance:** injected failure at each write and concurrent worker replay yield one consistent aggregate and deduped/reconciled job.

### B4. Canonical DTOs, money and status vocabulary

- **Problem/current:** aliases, float serialization, partial Pydantic and multiple statuses/actor fields. **Solution:** versioned request/response/money/status contracts; retain semantic actor distinctions and legacy adapters; schema-versioned audited backfill.
- **Business/technical impact:** fewer contradictory totals/statuses and clearer integrations. **Risk:** precision loss or falsely merged historical fields. **Dependencies:** approved mapping examples and discrepancy report. **Complexity:** Large. **Priority:** High.
- **Files/modules:** `models/schemas.py`, domain routes, `pricing/engine.py`, finance/business logic, frontend domain types/API. **Acceptance:** alias conflicts reported, finite-value validation, unchanged MPack/FX/rounding/historic snapshots.

### B5. Canonical frontend routing/context/lifecycle

- **Problem/current:** duplicated route guards and customer aliases; factories/timers lack common teardown. **Solution:** single route manifest, typed customer context, lazy factories and dispose/abort contract.
- **Business/technical impact:** fewer wrong-customer/stale-view errors and faster startup. **Risk:** legacy URLs/back navigation regressions. **Dependencies:** route inventory and UI regression fixtures. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** main/router/state/guards/shell/API client and page factories. **Acceptance:** deep links, back/forward, rapid customer changes and aborts show correct data; no post-disposal requests.

### B6. Typed data access and integrity reconciliation

- **Problem/current:** generic full-document reads, flexible aliases and no database foreign keys. **Solution:** scoped/projection repositories, integrity report, approved schema validators and query-driven indexes.
- **Business/technical impact:** protects data ownership and reduces query/PII overfetch. **Risk:** rejecting legitimate legacy rows/index build impact. **Dependencies:** isolated realistic dataset, B4 and explain plans. **Complexity:** Large. **Priority:** High.
- **Files/modules:** store, middleware access, domain repositories/routes, Mongo validators/index definitions. **Acceptance:** all relationship/alias conflicts classified; historical deleted creators tolerated by policy; indexes tested on Mongo, not only MemoryStore.

### B7. Typed configuration and reproducible dependencies

- **Problem/current:** scattered environment parsing and Python ranges/mutable bases. **Solution:** grouped validated settings, prod invariants, lock/constraints and image digests with upgrade workflow/SBOM.
- **Business/technical impact:** reproducible recovery and fewer configuration incidents. **Risk:** platform/native PDF dependency incompatibility. **Dependencies:** target runtime image and no-secret config catalog. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** config, requirements, frontend lock/package, Dockerfiles, ignore rules. **Acceptance:** repeat build provenance, dependency scan, synthetic missing/invalid settings and native PDF fixture succeed.

### B8. Documented API compatibility contract

- **Problem/current:** duplicate API prefixes and incomplete typed OpenAPI. **Solution:** document schemas/errors/scope/idempotency, contract tests, legacy usage telemetry and staged deprecation only if justified.
- **Business/technical impact:** reliable frontend/integration changes. **Risk:** silently removing used old clients. **Dependencies:** B4/endpoint inventory. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** `api/system.py`, `responses.py`, factory registration, `docs/API.md`, frontend API/types. **Acceptance:** both prefixes enforce identical security; schema drift fails CI; deprecation has measured usage and owner approval.

### B9. Explicit integration probe/migrate/send boundaries

- **Problem/current:** status/registry helpers can migrate credentials/routing; archive and sends span services. **Solution:** separate safe status, authorized reconciliation, consent/connect and explicit-send commands; central sender/recipient adapter tests.
- **Business/technical impact:** fewer accidental side effects and preserved email identity. **Risk:** dropping legacy token or CC/BCC behavior. **Dependencies:** A8 and snapshot recipient fixtures. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** communication email/zoho, integrations routes, WorkDrive/archive, price-list routes. **Acceptance:** probes do not send or mutate; explicit sends preserve purpose identities and To/CC/BCC/Reply-To.

### B10. Dependency/caller map and legacy review

- **Problem/current:** cross-imported router/pages/state and exported legacy factories; no proven dead-code inventory. **Solution:** automated import/cycle/unused-export reports plus caller/telemetry review before removal; type-only import discipline.
- **Business/technical impact:** reduces maintenance risk without deleting working compatibility. **Risk:** dynamic caller false positives. **Dependencies:** route manifest and operator/integration knowledge. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** frontend router/state/pages, backend service imports and utility/repair scripts. **Acceptance:** ownership/caller map; each removal separately justified/tested, no age-based deletion.

## Phase C — Design system and UI/UX

### C1. Formalize existing visual tokens and accessible primitives

- **Problem/current:** usable tokens exist, but literal overrides, low primary-red text contrast and many breakpoints dilute adoption. **Solution:** apply unified palette/type/spacing/radius/shadow/control/responsive standards in UI audit; focus/contrast/reduced-motion verification.
- **Business/technical impact:** coherent enterprise appearance and reusable implementation. **Risk:** broad CSS regressions. **Dependencies:** baseline screenshots and shared component inventory. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** tokens/base/layout/pages CSS, page/modal/toast/password/icon components. **Acceptance:** agreed viewport/zoom/contrast/keyboard snapshots, no calculation or permission change.

### C2. Standard forms, tables, dialogs and feedback

- **Problem/current:** native prompts, long forms, independent filters/empty/error behaviors. **Solution:** shared field error/toolbar/table/modal/confirmation standards, persistent failures, reason capture and typed destructive controls.
- **Business/technical impact:** fewer operator errors and faster common tasks. **Risk:** changing confirmation semantics. **Dependencies:** C1/A2 policy. **Complexity:** Medium. **Priority:** High for destructive/financial screens.
- **Files/modules:** components, management/customers/finance/orders/access-management/quotations pages. **Acceptance:** preserved DELETE/history warnings and reasons, keyboard flow, retained failed form values, one primary action per task.

### C3. Priority page workflow redesign

- **Problem/current:** matrices/configurators/users/payment/calculator/customer/order/quote/device/CRM complexity. **Solution:** implement ranked ten-page proposals incrementally using shared system; explicit commercial/lifecycle context and responsive alternatives.
- **Business/technical impact:** less backtracking and clearer blockers/statuses. **Risk:** hidden business inputs or changed rule interpretation. **Dependencies:** C1/C2, baseline workflows and B4 vocabulary. **Complexity:** Large. **Priority:** Medium.
- **Files/modules:** ten source groups listed in UI ranking. **Acceptance:** complete desktop/tablet/mobile/role/state walkthrough per page; measured repeat-task time improvement, zero historical-total drift.

### C4. Navigation and accessible workflow consistency

- **Problem/current:** aliases/customer-company vocabulary, shell flyouts, modal/popup focus and chart alternatives need validation. **Solution:** consistent nav groups/title/breadcrumb/context, URL-backed filters, keyboard/mobile behavior and screen-reader coverage across every page family.
- **Business/technical impact:** users understand location, scope and next action. **Risk:** breaking bookmarks and habitual routes. **Dependencies:** B5/C1 and full route fixtures. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** shell/router/main, all routed pages, PDF viewer and viewport menus. **Acceptance:** no stranded route/state, focus restored, no page-body overflow at target widths, equivalent chart text.

## Phase D — Performance and workflow optimization

### D1. Correct and scale reporting/list queries

- **Problem/current:** capped 10k/100k loads, N+1 enrichment, full binary documents and skip/count. **Solution:** scoped aggregates/projections/batch joins/cursor histories; complete totals and explicit result semantics.
- **Business/technical impact:** trustworthy reports and bounded latency/memory. **Risk:** scope/FX/status aggregation errors. **Dependencies:** B4/B6 and reference totals. **Complexity:** Large. **Priority:** High.
- **Files/modules:** reports/orders/finance routes, store/repositories, dashboard/reports/finance UI. **Acceptance:** totals match above old caps; authorization preserved; agreed p95/query-count budgets.

### D2. Durable document and communication processing

- **Problem/current:** synchronous PDF/WorkDrive/business mail, per-web-process security workers and uncertain-delivery window. **Solution:** separate worker, transactional outbox, bounded retry/reconciliation, explicit document/archive status and dead letters.
- **Business/technical impact:** responsive operations and recoverable failures. **Risk:** duplicate sends or lost canonical document identity. **Dependencies:** B3/B9; authoritative saved bytes. **Complexity:** Large. **Priority:** High.
- **Files/modules:** security_outbox, archive/workdrive, quotations/pdf/routes, orders/finance and email adapters. **Acceptance:** provider outage/restart/lease/accepted-but-unacknowledged cases recover without duplicate commercial state; uncertain sends reconciled.

### D3. Frontend loading and lifecycle optimization

- **Problem/current:** eager imports, duplicated requests, shared dashboard failure and incomplete teardown. **Solution:** lazy feature imports, shared in-flight cache, partial-panel recovery and disposal/abort.
- **Business/technical impact:** faster navigation and fewer stale-context errors. **Risk:** chunk-load failures and cache leakage across users/customers. **Dependencies:** B5 and measured baseline. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** Vite config, main/router/state/API/shell/dashboard/device pending. **Acceptance:** measured initial-transfer/interaction improvement; no cross-scope cache reuse or listeners/polls after disposal.

### D4. Provider/FX freshness and backpressure

- **Problem/current:** process-local refresh locks, fallback age not capped by business policy. **Solution:** shared refresh lease, age/health display, approved maximum staleness and retry-after/jitter/circuit policy.
- **Business/technical impact:** predictable quotations and fewer provider stalls. **Risk:** blocking sales if threshold is too strict. **Dependencies:** approved FX policy and provider quotas. **Complexity:** Medium. **Priority:** Medium.
- **Files/modules:** exchange_rates, zoho/workdrive adapters, shell/dashboard/quote conversion display. **Acceptance:** multi-process outages/freshness scenarios preserve explicit stored rate metadata and commercial snapshots.

### D5. Startup/release/runtime reliability

- **Problem/current:** local Mongo dependency despite Atlas, no app healthchecks/limits/log rotation, on-host build and `compose ps` success gate. **Solution:** explicit dependency graph, liveness/readiness, resource bounds, immutable release checks and compatible rollback.
- **Business/technical impact:** fewer bad releases and runaway resource incidents. **Risk:** health loops or limits terminating valid PDF work. **Dependencies:** A10/B1/B7 and measured resource profile. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** Compose/Dockerfiles/deploy/workflow, health/config. **Acceptance:** broken API/dependency smoke blocks release; tested rollback and no unintended production mutations/provider actions.

### D6. File/large-document integrity and cache policy

- **Problem/current:** missing local originals, embedded binary/base64 versions and immutable caching of unhashed assets. **Solution:** reconciled local/remote manifests, private file authority model, measured size thresholds and correct cache headers; object-storage migration only if justified.
- **Business/technical impact:** recoverable documents and less stale/broken asset display. **Risk:** orphaning DB metadata or historic signatures during migration. **Dependencies:** A8/A10/B6 and remote-object verification. **Complexity:** Medium. **Priority:** High (storage optimization follows missing-original recovery).
- **Files/modules:** account/customer assets, document archive/pdf, order_documents/versions, Nginx/static assets. **Acceptance:** each referenced original verified/recovered or explicitly recorded unrecoverable; saved PDF hashes unchanged; mutable assets revalidate.

## Phase E — Testing and operational maturity

### E1. Trustworthy regression baseline

- **Problem/current:** current isolated run 455 pass/25 fail; stale fixture and policy expectations mixed with possible defects. **Solution:** classify every failure, use self-contained fixtures, approve behavior expectations and repair tests or product in separate scoped changes; no blanket skips.
- **Business/technical impact:** credible release confidence and faster changes. **Risk:** changing tests to hide real regressions. **Dependencies:** business-owner expectation decisions for mismatches. **Complexity:** Medium. **Priority:** High, starts immediately.
- **Files/modules:** backend/tests/conftest + failing suites, frontend tests, CI. **Acceptance:** every failure has owner/cause/evidence; no unresolved critical workflow regressions; any quarantine separately justified and time-bound.

### E2. Real boundaries, browser E2E and security QA

- **Problem/current:** MemoryStore/mock-heavy tests and only focused frontend location tests; no complete rendered route audit. **Solution:** isolated replica-set integration, multiple workers, synthetic role/object E2E, viewport/accessibility/PDF and security cases from matrix.
- **Business/technical impact:** finds failures mocks cannot represent. **Risk:** accidental production/provider use. **Dependencies:** isolated DB/keys, provider deny-by-default harness and route fixtures. **Complexity:** Large. **Priority:** High.
- **Files/modules:** backend/frontend tests, browser configuration, CI, all feature acceptance rows. **Acceptance:** exact target identity guards; zero real sends; role/device/GPS/financial/history/file workflows and concurrent failures pass.

### E3. Monitoring, audit and operator runbooks

- **Problem/current:** useful diagnostic logs exist, but no repo-defined complete metrics/alert/incident system. **Solution:** safe request/dependency traces, queue/document/FX/integrity/backup alerts, off-host audit, ownership and recovery playbooks.
- **Business/technical impact:** earlier detection and accountable recovery. **Risk:** PII leakage or noisy alerts. **Dependencies:** A6/D2 and operator destinations. **Complexity:** Medium. **Priority:** High.
- **Files/modules:** logging/middleware/health/jobs, infrastructure monitoring and docs. **Acceptance:** synthetic failures trigger actionable alert without secrets; operator follows tested response/runbook.

### E4. Release, restore and rollback drills

- **Problem/current:** main push deploys without checked-in test/approval/readiness gates; no proven full recovery. **Solution:** protected CI/environment approvals, fixed artifact controller, staging smoke, scheduled backup/restore and release compatibility drills.
- **Business/technical impact:** reproducible releases and bounded recovery time. **Risk:** restoring wrong namespace or trusting compromised rollback host. **Dependencies:** A10/B1/B7/E1/E2, Atlas/operations owners. **Complexity:** Large. **Priority:** High.
- **Files/modules:** workflow/deploy/Docker/backup manifests, staging and docs runbooks. **Acceptance:** timed isolated restore reconciles DB/files/PDF/key pairs; deploy failure returns to verified compatible digest; no production write during drill.

## First five implementation tasks recommended

These are proposed work orders; no implementation has started:

1. **A2 immediate backend guard:** close Admin promotion/demotion of protected roles, add direct-request regression and last-authority tests, review related user-update fields.
2. **A1 independent containment work order:** inventory/preserve evidence and key/socket/workflow authority; independently prove replacement access; approve specific revocations/session termination with shared owners.
3. **A8/A10 recovery proof:** obtain Atlas backup/isolated restore evidence; reconcile upload/remote originals; preserve matching encrypted grants and keys under independent custody.
4. **B1 startup migration inventory/preflight:** enumerate exact startup writes/index DDL and produce dry-run migration/compatibility plan before first replacement production startup.
5. **A10 restricted replacement staging release:** clean dedicated host and immutable digest controller with app-only DB identity, denied host-control checks and synthetic smoke/rollback; production cutover is a separate approval gate after recovery/security acceptance.

E1 failure triage and focused checks accompany these tasks from the start. Wider visual changes follow accepted shared standards and a rendered baseline.

## Risks of doing nothing

An Admin could obtain Superadmin authority; unrestricted deployment authority can again bypass host ownership controls; overbroad database credentials extend exposure beyond one application. A VPS failure or hurried rebuild could lose the only current signature and leave missing originals unrecovered, while naive key rotation disables Mail/WorkDrive. Partial finalization/payment writes and unvalidated reports can create financial disagreements. Failed regressions and unverified UI behavior make every subsequent change harder to trust. These are reasons to act in a controlled order, not evidence that every potential exploit or data-loss scenario has occurred.
