# Moneda performance and reliability assessment

28 November 2026. This is a **source-based bottleneck assessment**, not a load benchmark. No production timings, browser Core Web Vitals, heap profiles or Mongo execution plans were collected. Targets below are proposals requiring an agreed baseline. Full recommendation metadata appears in the [roadmap](moneda-improvement-roadmap.md).

## Findings and measurable improvements

| ID | Current implementation / evidence | Expected failure mode | Proposed change and measurement |
|---|---|---|---|
| D1 | `reports/routes.py:dashboard` loads up to 10,000 quotations/orders/leads/reminders and validates conversions per quotation; summary loads up to 100,000 orders | High memory/latency and N+1 lookups; silent cap can produce incorrect totals, not just slow screens | Scoped Mongo aggregations and projected queries, batch link validation, explicit pagination/completeness; benchmark 10k/100k commercial rows and compare full reference totals |
| D1 | Order/finance row enrichers perform repeated lookups; frontend payment rendering repeatedly calls `orders.find` | Request count grows with rows; UI filtering can become quadratic | Batch `$in` retrieval/projected joins and keyed maps; measure database queries per list and CPU time for 50/500/5k rows |
| D1 | `MongoStore.list` counts then fetches full documents with skip/limit; versions include PDF/signature binary | Extra count latency, deep skip cost and overfetch of large documents | Add projection and optional count/cursor pagination; never fetch binary content for table/list/diff summaries; compare payload and scan counts |
| D2 | PDF generation, version archival and external WorkDrive requests occur inside document/order HTTP paths | Synchronous CPU/network stalls exhaust 2×4 Gunicorn request capacity; retries can duplicate effects | Commit snapshot/job atomically, serve saved authoritative PDF, separate bounded worker and retry queue; measure generation p50/p95, queue age, memory and provider outage behavior |
| D2 | `finalize_order` catches PDF/archive errors after financial writes and can still finalize | Operational success may lack usable documents | Explicit document-ready/failed status, durable recovery task and reconciliation alert. Do not roll back valid confirmed financial history merely due to provider failure |
| D2 | Security outbox already has Mongo TTL, lease/claim, attempts and backoff; daemon worker per web process | Process restarts/worker churn; crash after provider accept before local sent update can duplicate mail | Retain claim semantics, run independently, track queue/lease/dead-letter metrics; dedupe/reconcile uncertain submissions; existing in-memory multi-worker test is not cross-process proof |
| D3 | Eager page imports in state/router; Chart.js and Lucide chunks exist in Vite config | Many unrelated page factories are loaded/parsed early despite vendor chunking | Lazy page imports; measure actual compressed initial transfer/parse time before selecting a bundle budget. Import only used icons where supported and measured |
| D3 | Dashboard fetches metrics+FX via `Promise.all`; shell also has rate/notification responsibilities | One dependency can blank a useful panel; duplicate refreshes | Per-panel recovery and shared in-flight cache; cancel stale navigations; measure requests in one initial load and one customer switch |
| D3 | Route revision protects final DOM replace, but factory callbacks/timers/subscriptions lack a universal disposal contract | Old pages can continue work after navigation; Chart instance not explicitly disposed on dashboard route exit | Page lifecycle with AbortController, unsubscribe/timer/Chart cleanup; navigate 100 times and compare listeners, request counts and heap retention |
| D3 | Device pending polls every 12s and catches errors silently | Overlap under slow network, invisible failure, lingering poll on replaced view | Schedule next poll after completion, pause on hidden/disposed pages, show last checked/retry; assert no requests after signout/navigation |
| D4 | FX has 6-hour Mongo cache, process lock, 8s provider timeout, bounded retry cooldown and stored fallback | Refreshes across workers can stampede; valid stored rate may be arbitrarily old | Distributed lease/scheduled refresh, age indicator and approved maximum staleness policy; test slow provider and multi-process refresh |
| D4 | OAuth tokens/locks are per-process; WorkDrive calls can take bounded but substantial time | Concurrent refreshes and provider throttling; long repeated calls | Measured refresh coordination, retry-after/jitter and provider circuit state; no blind retries for non-idempotent sends |
| D5 | Startup does scans, data/index migration and provider status; Compose waits for local Mongo even when Atlas is active | Slow/unavailable app startup from unrelated dependency; simultaneous workers execute repair paths | B1 migration separation, read-only readiness, remove unnecessary dependency only after ownership check; measure cold start and dependency outage scenarios |
| D5 | Compose has Mongo healthcheck but no backend/frontend/Redis healthcheck; deploy prints `compose ps` only | Deployment reports success before serving valid requests; no automated rollback | Liveness/readiness checks, release smoke gate and previous-digest rollback; ensure health probe does not refresh grants/migrate state |
| D5 | Mutable image tags and on-host builds; no resource limits or container log rotation configured in Compose | Memory/disk pressure, nondeterministic release and host downtime | Immutable artifacts, CPU/memory/PID bounds, bounded logs, disk/volume alerts; tune using representative load rather than guessing limits |
| D6 | Named upload volumes; PDFs stored as BSON binary/base64 in document collections | DB document-size/egress pressure; missing local asset despite metadata | Inventory sizes/hashes; keep historical authority; consider private object storage only after measured threshold and approved migration. Base64 canonical documents add ~33% encoding overhead |
| D6 | Nginx sets immutable cache for extension-matched assets for 7 days, including potentially unhashed brand assets | Stale logos/static replacements; HTML/API cache consistency | Hash versioned assets, use immutable only for content-addressed names, revalidate mutable brand/reference assets; verify production response headers |

## Reliability and observability design

Capture request ID, route template, status, duration, actor class (not raw PII), dependency timing and safe error category. Never log credentials, request bodies, precise GPS, proof contents or full provider responses. Track HTTP p50/p95/p99, exceptions, worker restarts, process RSS, database scan/query time, pool saturation, PDF duration/size, queue age/attempts/failures, duplicate dispatch indicators, WorkDrive missing/failed objects, FX age/fallback and backup age/restore result.

Separate liveness (process serves) from readiness (required dependencies and migration compatibility) and provider capability (email connected/alias valid). `/health` returning 200 does not prove authenticated workflows, delivery, safe proxy IP capture or document availability. Alert on mismatched commercial links/rollups with an operator review queue; do not automatically rewrite records from monitoring.

Durable job envelope proposal: aggregate ID, immutable version ID, purpose, payload reference/hash, idempotency key, state, attempts, next-attempt, lease/claim and safe diagnostics. Store provider message/file ID when available. At-least-once processing requires replay-safe handlers; it does not establish exactly-once external delivery. Financial commits and jobs should share a Mongo transaction; actual sending is after commit.

## Proposed acceptance budgets

Measure isolated staging with representative synthetic data and publish hardware, concurrency, payload and network conditions. These are starting targets, not claims about current performance:

| Operation | Initial target | Validation |
|---|---|---|
| Login API excluding user GPS/OTP interaction | p95 ≤750ms without synchronous mail; separate OTP-send latency | Mock slow/unavailable mail/geocoder; preserve server-side security evidence |
| 50-row scoped list/filter | p95 ≤500ms; no embedded PDF/proof data; ≤500KB response initially | 10k then 100k records; query count bounded rather than proportional to row count |
| Dashboard/report summary | p95 ≤1s; exact full filtered totals | Compare authoritative totals above former caps; empty and cross-scope cases |
| Common calculator interaction | UI response ≤200ms after necessary server response | Blanket/MPack/chemical configurations; verify same rounding/totals |
| Saved PDF download | p95 ≤500ms locally served snapshot | Correct version/hash and permission scope; no regeneration on repeat view |
| New 1/20/100-line document | p95 generation ≤3s for ordinary documents; large document async if necessary | Peak RSS and correct pagination/signatures/total layout |
| Browser UX | p75 LCP ≤2.5s, INP ≤200ms, CLS ≤0.1 on agreed device/network | Staging browser measurement then privacy-safe field telemetry; no current score asserted |
| Jobs | 95% of ordinary archive jobs start within 30s; terminal failure alerts within 5min | Simulate timeout/429/500/restart/accepted-but-unacknowledged send |
| Recovery | Initial RPO ≤24h / RTO ≤4h subject to business approval | Timed isolated restore of data, files, keys/config and matching release |

## Safe profiling sequence

1. Establish read-only configuration and isolated datastore/provider guards before any runtime measurement.
2. Record initial browser network/bundle sizes and backend query/latency baseline; no optimization without a reproducible scenario.
3. Generate synthetic scale fixtures with realistic line/version/file sizes and distinct permission scopes.
4. Optimize reports/projections/batch lookups first, preserving totals and scoping; test beyond old caps.
5. Move archive work off the request path only after transactional state/outbox and replay tests exist.
6. Tune limits/caching/chunks based on traces, then run concurrency/outage/restart tests and confirm no duplicate money/notifications.
