# Moneda production data dependencies before VPS replacement

Verified 27 November 2026, 12:40–12:44 UTC (18:10–18:14 IST), using read-only checks from the existing production backend and host account. No workstation database connection was opened. No production data/configuration was modified, no container was created, and no services were restarted. No credentials, tokens, cookie values, private keys or document contents appear in this report.

## Decision

**Confirmed: the active production MongoDB is external to the VPS and can remain in place during a VPS replacement. Replacing the VPS does not itself remove that database or the quotation/order PDFs stored in it.** The replacement application still needs working network access, the correct database/principal and the required secrets.

**A safe-survival signoff for all persistent data is not yet possible.** Three referenced files are already absent locally: a customer logo, a visiting card and a profile photo. All have WorkDrive references/sync markers, but remote file existence, downloadability and completeness were not verified. A complete production backup and an isolated restore have also not been verified. Preserve the old host/volumes until these gaps are resolved through separately approved work.

This is a dependency verification, not host-security clearance or rebuild authorization. The earlier incident assessment remains applicable. Statements below distinguish Confirmed, Likely, Not observed and Unable to verify.

## 1. Exact active production database

| Item | Classification | Observation |
|---|---|---|
| Configured application database | Confirmed | `moneda`, obtained from the running production backend's environment, not localhost configuration |
| MongoDB service | Confirmed from service DNS/topology | MongoDB Atlas endpoint `cluster0.k4ykyhi.mongodb.net`; SRV connection scheme `mongodb+srv`; no URI/user/password printed |
| Logical deployment type | Confirmed | Three-member replica set, `atlas-2bv514-shard-0`; hello did not identify a mongos router |
| Members | Confirmed | `ac-pvk5zb3-shard-00-00.k4ykyhi.mongodb.net`, `ac-pvk5zb3-shard-00-01.k4ykyhi.mongodb.net`, `ac-pvk5zb3-shard-00-02.k4ykyhi.mongodb.net`, port 27017 |
| Resolved member addresses | Confirmed snapshot | `159.41.182.243`, `159.41.183.8`, `159.41.182.252`; all differ from VPS `187.127.175.69` |
| Server version | Confirmed | `8.0.39-patch-a3d00565977` |
| Connectivity/authentication | Confirmed | New PyMongo connection from production backend passed ping, hello, authenticated metadata reads, collection listing and document queries; one authenticated principal reported |
| Principal role | Confirmed | `atlasAdmin` on `admin`; much broader than a single application database. No role changes made |
| Cloud vendor, region, Atlas project/tier/billing and backup settings | Unable to verify | These require the Atlas control plane/account owner; replica-set name and server version do not establish the subscription tier |
| Independence from VPS-local MongoDB | Confirmed | The running backend connects to the external SRV deployment. Its active URI does not target Compose `mongo` or loopback |

MongoDB's `hello` reports replica-set members/roles; its output was used for topology identification, not as proof of backups or server trust. [MongoDB hello reference](https://www.mongodb.com/docs/manual/reference/command/hello/)

Authorized database names returned by the production credential: **`admin`, `local`, `moneda`, `sample_mflix`**. Only **`moneda`** is confirmed as the active Moneda application database. `admin`/`local` are database-service namespaces; Atlas's `local` is not the separate localhost development database. `sample_mflix` is not configured as the application's database, and its contents were not inspected. No `moneda_db` appeared in this production listing. Authorized database listing is permission-scoped, not an inventory of other endpoints or Atlas projects. [MongoDB listDatabases behavior](https://www.mongodb.com/docs/manual/reference/command/listDatabases/)

Do not copy the workstation database into production, merge identically named databases, migrate the VPS-local Mongo volume as though it were the active production database, or restore anything over `moneda`.

## 2. Production document and upload storage

The inspected deployed configuration resolves relative data paths against **`/app`**, as defined by `/app/backend/app/config.py`'s `PROJECT_ROOT`, not against `/app/backend`. Runtime roots are `/app/uploads`, `/app/generated/quotations`, and `/app/data`.

| Data | Physical/logical storage | Verified state | Replacement requirement |
|---|---|---|---|
| Business records: users/customers/devices/GPS/consent/quotes/orders/pricing/configuration | Remote Atlas `moneda`, 55 collections listed below | Confirmed readable | Leave remote DB intact; reconnect the replacement app to the exact namespace |
| Saved quotation-version PDFs | `moneda.quotation_versions.pdf` as BSON binary | 8 records; all 8 nonempty, PDF-header and EOF-marker checks passed; 4,206,658 bytes total | Remain in Atlas; include binaries and version/signature snapshots in any later backup |
| Saved order-version PDFs | `moneda.order_versions.pdf` as BSON binary | 5 records; all 5 nonempty, header/EOF checks passed; 2,793,329 bytes | Remain in Atlas |
| Canonical order documents | `moneda.order_documents.content_base64` | 2 records; both decoded and passed header/EOF checks; 51,362 decoded bytes (68,484 encoded bytes) | Remain in Atlas; do not replace with empty filesystem directories |
| Embedded document signature snapshots | Binary content inside version documents | Present in 6 quotation-version and 4 order-version records | Remain in Atlas; distinct from the current editable signature file |
| Customer visiting card and logo originals | DB metadata in `company_assets`; expected local files below `/app/uploads/company-assets/`; WorkDrive IDs also present | 2 asset records: 1 logo, 1 visiting card; both physical local originals missing; neither has a thumbnail reference. Both marked `SYNCED` with WorkDrive resource IDs | Existing data gap. Verify remote copies/approved recovery before signoff; copying current upload volume alone cannot recover these files |
| Current profile signature | `/app/uploads/signatures/`, backed by `calculator_moneda_uploads` | 1 referenced file present, 637,155 bytes; stable SHA-256 read | Must export/transfer and verify on new host unless separately restored from a verified remote copy |
| Current profile photo | Expected `/app/uploads/profile-photos/`; metadata in `users` | 1 photo reference missing locally; WorkDrive resource ID and `SYNCED` marker present | Existing gap; independently verify/recover remote copy |
| Other uploads/company documents | Same upload volume and `company_assets` metadata | No additional records/files observed in these inspected paths; upload volume contained only the signature | Preserve whole volume and re-inventory at cutover; do not assume current snapshot predicts future uploads |
| Filesystem quotation-PDF output/cache | `/app/generated/quotations`, backed by `calculator_moneda_pdfs` | Directory exists; zero regular files observed | Preserve if populated before cutover. Empty cache does not imply missing saved PDFs: authoritative saved PDFs are in Atlas |
| Catalogue/source data, static price lists, templates/brand | `/app/data`, `/app/templates`, `/app/frontend/public/brand`, built into backend image from reviewed source | `/app/data`: 23 files; templates: 1 file; brand: 1 file | Rebuild from validated release/source and compare hashes; preserve untracked overrides if found. These are not a production DB backup |
| WorkDrive archives/profile/company assets | External Zoho WorkDrive plus metadata in users/customers/version/mapping collections | Only local sync metadata verified, not current remote objects | Can remain external, conditional on intact grant/key/folder identities and verified reads |
| Redis state | VPS Docker volume `calculator_moneda_redis` | App configuration uses Redis for rate limiting | Preserve or explicitly plan/accept rate-limit-state reset; not identified as authoritative business-record storage |

PDF checks are byte-level signature/EOF/checksum checks, not a complete PDF parser/render validation, semantic document reconciliation or a restored-backup test. Payload checksums and opaque record-ID hashes were saved without document contents. Reads were taken on a live database across multiple operations, not one consistent backup snapshot.

**Important behavior:** current customer-asset download code returns unavailable if the local original is missing; it does not automatically serve WorkDrive content in that route. Therefore a `SYNCED` flag is not enough to certify current visiting-card/logo availability. No download endpoint or synchronization helper was called, because those paths may log events, refresh grants or write recovery state. Current editable signature/photo files are separate from immutable signatures embedded in saved PDFs.

WorkDrive status snapshots: quotation versions comprise 3 user-only `SYNCED`, 2 user/company `SYNCED`, and 3 user/company `FAILED` records. All 5 order versions report user/company `SYNCED`. There are 9 WorkDrive document-version mapping records. These are metadata observations; failures do not remove the intact PDFs in MongoDB, and success markers do not prove a complete external backup.

## 3. Persistent Docker volumes and host paths

| Volume | Host backing directory | Container mount/use | Transfer decision |
|---|---|---|---|
| `calculator_moneda_uploads` | `/var/lib/docker/volumes/calculator_moneda_uploads/_data` | Backend `/app/uploads` | Transfer approved contents with file hashes/ownership; currently one signature. New named volume may have a different host prefix/name |
| `calculator_moneda_pdfs` | `/var/lib/docker/volumes/calculator_moneda_pdfs/_data` | Backend `/app/generated/quotations` | Currently empty; retain/recheck before cutover rather than assuming permanently empty |
| `calculator_moneda_redis` | `/var/lib/docker/volumes/calculator_moneda_redis/_data` | Redis `/data` | Preserve or explicitly accept security-state reset; raw running Redis files are not automatically a consistent snapshot |
| `calculator_moneda_mongo` | `/var/lib/docker/volumes/calculator_moneda_mongo/_data` | VPS Mongo `/data/db` | Not the active production Moneda DB. Preserve until independent consumer/data ownership is established; no deletion/migration performed |
| Anonymous Mongo config volume `9163ac18058e5ec0e1906972b85e50f705964c25d34c9b659923035589cd80be` | `/var/lib/docker/volumes/9163ac18058e5ec0e1906972b85e50f705964c25d34c9b659923035589cd80be/_data` | VPS Mongo `/data/configdb` | Same ownership/dependency hold; not evidence that production Atlas resides on VPS |

All four named calculator volumes report local Docker driver and creation date 9 September 2026. Local-driver volumes survive container replacement on that disk but not destruction/replacement of the VPS disk unless separately transferred or snapshotted. Mount sources were read from Docker metadata; no privileged helper or host-root filesystem mount was used.

Host `/opt/apps/moneda/calculator/uploads` and `/opt/apps/moneda/calculator/generated` each contain only one 1-byte file. They are **not** the active named-volume directories. Copying only the Git checkout's uploads/generated folders would miss the live signature. The checkout's `data`/`templates` match the observed source layout and are distinct from remote runtime records.

Preserve the reviewed deployment configuration, `/opt/apps/moneda/calculator/.env` via an independently controlled encrypted secret export, root-owned host Nginx site and relevant TLS/ACME configuration as evidence/configuration references. Do not blindly import old executable/admin files or old private keys into a trusted replacement host. Fresh credentials/TLS remain a separately approved incident-recovery decision.

## 4. Secrets and identifiers needed for functional recovery

No secret values were exported by this task. This inventory identifies what an authorized operator must securely provision; it is not itself a secret-recovery package.

| Material | Confirmed state / dependency | Recovery requirement |
|---|---|---|
| `MONGODB_URI` and `MONGODB_DATABASE=moneda` | Credentialed remote URI works; current principal reports atlasAdmin | Provision correct endpoint/database and authorized principal via protected secret delivery; approve any later least-privilege principal replacement separately. Add replacement egress to Atlas allowlist if required; do not open access globally |
| `SECRET_KEY` | Nonempty; signs Flask sessions and currently supplies integration encryption | Retain securely for existing token decryption or carry out an explicitly approved migration. Merely recreating this key breaks existing session signatures and stored token decryption |
| `INTEGRATION_ENCRYPTION_KEY` | Empty; fallback to `SECRET_KEY` | Do not invent a new value during rebuild without reencryption/reconsent. A dedicated replacement key is desirable only through approved migration |
| `FLASK_SECRET_KEY` | Empty alias | No independent active key to transfer here |
| Zoho Mail client configuration | `ZOHO_CLIENT_ID`, `ZOHO_CLIENT_SECRET` populated; region/accounts URL, redirect URI, sender/recipient policy required | Provision same intended client/region/redirect/sender behavior, or a separately approved replacement grant/client |
| Zoho Mail refresh token | `integrations[_id=zoho_mail].refresh_token_encrypted` present; status connected; environment refresh variable empty | Database record plus correct encryption key are required. In-memory decryption succeeded with current `SECRET_KEY`; no token printed/refreshed and provider acceptance not tested |
| WorkDrive client configuration | `ZOHO_WORKDRIVE_CLIENT_ID`, `ZOHO_WORKDRIVE_CLIENT_SECRET` populated; feature enabled | Preserve correct accounts/API region, redirect URI, team/root folder identities and stored resource mappings, or use approved migration |
| WorkDrive refresh token | `integrations[_id=zoho_workdrive].refresh_token_encrypted` present; connected; environment refresh variable empty | In-memory decryption succeeded with current `SECRET_KEY`; grant validity/permissions and remote file availability remain unverified |
| Access tokens | No stored access_token field present in those two integration rows | Normal app can obtain new short-lived tokens from valid grants; do not attempt to copy process caches. No refresh call performed here |
| `EXCHANGE_RATE_API_KEY` | Populated | Securely provision/replace with provider owner approval; retain provider behavior/quota |
| Optional IP geolocation/WhatsApp/SMTP/JWT | IP_GEO_API_KEY and WHATSAPP_API_TOKEN not populated in runtime probe; no separate Moneda JWT/SMTP secret identified in inspected source/environment | Do not invent dependencies. Recheck any added integrations at cutover; Moneda Mail uses OAuth API |
| Device/OTP/session continuity | Device token hashes, approvals and OTP state reside in remote collections; Flask session signing depends on SECRET_KEY | Preserve data and decide session invalidation explicitly during incident recovery. Device cookies cannot be recreated from hashes; don't copy user cookies or tokens into reports |
| Deployment and administration | GitHub `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`; host TLS/ACME ownership and independently controlled admin identity | Update to approved replacement host/restricted deployment mechanism only after authorization. Old SSH private keys are not application business data and should not be blindly transferred |
| Other configuration | Domain/origins, secure cookie policy, proxy trust/hop topology, sender aliases/BCC/Reply-To, GPS policy/retention, WorkDrive folder mappings | Rebuild from validated configuration; don't copy old container IPs blindly or enable AUTO_SEED/DEMO_MODE |

The encryption check used direct cryptography primitives and read-only token-record queries, avoiding application helpers that can migrate plaintext tokens/update DB. Tokens were decrypted only in process memory to a success/failure result, never stored or printed. This proves key compatibility with the saved ciphertext; it does not prove the grant has not been revoked or that provider files exist.

## 5. Backup existence, dates and completeness

| Candidate | Classification and date | Completeness conclusion |
|---|---|---|
| Atlas snapshots/PITR | Unable to verify: no Atlas project backup inventory/account access available | Need project owner to provide enabled policy, latest successful snapshot timestamp, retention, coverage and isolated restore evidence. Atlas service alone does not prove backups are enabled; backup features depend on tier/configuration. [Atlas backup documentation](https://www.mongodb.com/docs/atlas/backup/cloud-backup/overview/) |
| Production checkout `backups/` | Not observed; directory absent | No backup established there |
| Accessible standard host locations and schedules | No Moneda backup identified in inspected `/var/backups`, `/home/athul/backups`, checkout `.env*` candidates, athul crontab or Mongo-related `/etc/cron.d` entries | Bounded search only. Root-only stores, root crontab, provider snapshots/off-host storage are unverified |
| `/opt/backups/rk-mongodb/` | Confirmed directories dated 8 October 2026: `12-29-39`, `12-38-05`, `13-50-46-pre-product-cleanup` | RK-labeled backup candidates; not verified as this production Atlas database. No peer database contents read or restores attempted. Do not use as a Moneda recovery source without provenance/namespace verification |
| Workstation `backups/transactional_reset_20260917_074135` | Confirmed 17 September 2026, manifest created `07:41:36.031977Z`; 15 collection JSON files plus manifest | All 16 JSON files parsed successfully and hashes were recorded. Partial development/reset artifact, not a verified production snapshot. It lacks 40 of the current 55 collection names, including users/customers/integrations/company_assets/version PDFs. Same database name `moneda` does not establish same endpoint/provenance |
| Remote `moneda.repair_backups` | Confirmed one record created 17 September 2026 at `11:17:31.407` (DB datetime) | Record shape captures specific incentive/allocation repair state. Not a complete database/files/secrets backup |
| WorkDrive files | Sync markers and encrypted grant confirmed; live objects unverified | External archive/sync destination, not a proven consistent independent backup of all DB/files/secrets; quotation failures exist |
| Current DB/file checksums | Confirmed byte checks for saved PDFs and existing signature | Verification inventory only; no data dump or transferable file archive was created. Checksums are not backups |

**No complete current production recovery set has been verified.** No new MongoDB dump, file archive or provider snapshot was created. No restore ran: a concrete isolated target and explicit authorization to write restored data there were not supplied. The existing broad database credential is not evidence of authorization to create a test database on production infrastructure.

## 6. Migration checklist: move versus leave intact

| Dependency | Action on approved replacement | What can remain untouched | Required acceptance |
|---|---|---|---|
| Atlas deployment and `moneda` | Reconnect from new VPS using approved credentials/network policy | Existing remote DB and its 55 collections; no DB relocation required merely to replace VPS | Read-only identity/connectivity check from new host, exact namespace and expected inventory; later approved functional fixture tests |
| Saved PDF/version/order history and embedded signatures | No filesystem copying needed for the confirmed payloads if reusing Atlas | Remote document payloads/version records | Compare saved payload hashes and version/reference integrity; don't regenerate/overwrite history |
| Active upload volume | Securely export current complete volume, verify manifest and restore into approved new named volume | Existing source volume must be retained until accepted | Signature byte hash equals `df74c1a626a700b114df9feb4c502e5f6a3a5d17f271136e173b97e44beb4f68`; final re-inventory for new uploads |
| Missing logo/card/photo | Independently verify WorkDrive objects/grants and arrange explicitly approved recovery or owner re-upload if necessary | Remote metadata/resource IDs; preserve evidence of current gap | Each referenced original downloadable and usable locally; do not mark complete from SYNCED alone |
| PDF output/cache volume | Re-inventory and preserve any files appearing before cutover | Remote canonical PDFs | Directory mounted at correct path; no unaccounted cache-only documents |
| Redis | Plan approved consistent migration or explicitly accepted rate-limit reset | Remote business data and outbox records | No mistaken session/business-data assumptions; no duplicate background mail or lock behavior |
| VPS-local Mongo volumes | Retain on old host/evidence until ownership/consumers independently established | Atlas production DB; workstation development DB | No auto-delete, raw live DB copy or assertion that these are production backups |
| Source/images/static datasets/templates/brand | Build validated immutable release off-host; bring required reviewed config/static assets | Git history/source remote repository | Correct source version/dependency review and rendered-feature tests; no bootstrap/reseed surprises |
| `.env`/secrets | Independent encrypted export/provision of required values or separately approved replacement; preserve original encryption key for token migration | DB encrypted tokens and folder mapping records | Both grants decrypt with intended key, provider validity verified, correct sender/config policies; never store secrets in Git |
| Nginx/TLS/DNS/deployment | Recreate reviewed config with correct domain/new topology and fresh approved access/TLS plan | External domain registration and Atlas service | HTTPS/cookie/proxy/IP verification and separately approved DNS cutover; keep old routing until acceptance |
| Backups | Obtain verified Atlas recovery point and uploads/config recovery package before retiring host | Original evidence/backups retained | Isolated restore and record/file reconciliation; backup date, consistency point, retention and actual restore result documented |

Suggested order, all execution pending authorization:

1. Preserve old host evidence, current `.env` under independent encrypted custody and all relevant named volumes. Do not destroy old VPS/disks.
2. Obtain Atlas backup-policy/snapshot evidence and WorkDrive file-existence/download verification from authorized owners. Resolve the three local missing-file gaps before acceptance.
3. Approve a specific isolated restore environment, namespace, credentials and access controls. Prefer a separate non-production deployment with a unique database name, not the live `moneda` namespace or the user's unrelated localhost data.
4. Use an approved consistent backup appropriate to the Atlas topology/tier; preserve BSON binaries, indexes, validators/TTL and all 55 collections plus local file/config dependencies. Do not assume an ordinary live logical dump is transactionally consistent.
5. Restore only into that isolated target, with no production URI in the restore destination, no --drop against production and no automatic seeding. Prevent outbound emails/provider jobs and contain employee/customer/GPS data. This requires explicit authorization; no restore command was prepared for a guessed target.
6. Reconcile collection counts/IDs/relationships, indexes/TTL, PDF payload hashes, token ciphertext/decryption capability and upload checksum/reference coverage. A successful restore exit code alone is insufficient. Audit artifacts here are a baseline snapshot, not final cutover counts.
7. Prepare the clean VPS to reuse the existing external DB; migrate only approved local assets/configuration. Maintain one active production writer/job set and a deliberate cutover/rollback plan.
8. After explicit approval and final rechecks, switch application routing. Do not delete the old VPS/volumes until data, mail/GPS/device/login/IP behavior and backup restoration have been accepted. If the new application has already written to the shared remote DB, rollback source/config must remain compatible; do not restore an old DB snapshot merely to roll back an application release.

## 7. Verification limits and evidence

Read operations were ping/hello/buildInfo/connectionStatus/listDatabases/listCollections/index metadata, estimated counts, find and aggregation without output/merge stages, filesystem metadata/content hashing, Docker inspection and bounded backup metadata checks. No insert/update/delete, schema/index changes, token refresh/reconsent, provider writes, application factory import, filesystem recovery, backup creation, container lifecycle change, restart, credential rotation or DNS change occurred. Normal query/auth/audit logs and filesystem access times may change as a consequence of read activity.

Evidence: [read-only MongoDB probe](../../output/production-data-dependencies-20261127/remote-mongodb.json), [corrected storage reconciliation](../../output/production-data-dependencies-20261127/storage-corrected.json), [volumes and host directories](../../output/production-data-dependencies-20261127/volumes-and-host-backups.json), [secret compatibility and PDF checks](../../output/production-data-dependencies-20261127/secrets-and-payload-integrity.json), [workstation backup structural check](../../output/production-data-dependencies-20261127/workstation-backup-check.json), [backup access limits](../../output/production-data-dependencies-20261127/backup-access-limits.json), and [SHA-256 manifest](../../output/production-data-dependencies-20261127/SHA256.json).

An initial probe incorrectly resolved relative storage paths against `/app/backend`. Its database topology/collection/PDF/token-presence observations remain valid, but its filesystem roots/reconciliation and initially guessed profile WorkDrive field names are superseded by `storage-corrected.json` and `secrets-and-payload-integrity.json`. The error was corrected against deployed configuration source before conclusions; the original evidence was retained rather than overwritten. The corrected result confirms the signature exists and still confirms the logo/card/photo gaps.

Independent administrators/owners must still verify Atlas backup/tier/project and network policy; WorkDrive live objects and grants; root/provider/off-host backup locations; local Mongo consumers; and a restore into an approved isolated target. No clean-host/data-completeness claim is made from absent files or inaccessible logs.

## 8. Full production collection inventory

The following list contains all 55 collections returned in `moneda`. Counts are metadata estimates from the live service, not backup counts, exact reconciliation totals or a single transaction snapshot. Index names are in the JSON evidence. Internal/time-limited records can change during normal operation.

| Collection | Estimated documents |
|---|---:|
| `app_settings` | 1 |
| `audit_logs` | 891 |
| `blanket_bars` | 6 |
| `blanket_categories` | 7 |
| `cart_items` | 7 |
| `carts` | 10 |
| `catalog_options` | 3 |
| `categories` | 3 |
| `chemical_categories` | 4 |
| `communication_logs` | 63 |
| `companies` | 1 |
| `company_assets` | 2 |
| `credit_notes` | 0 |
| `customers` | 5 |
| `devices` | 25 |
| `email_logs` | 74 |
| `email_routing_recipients` | 4 |
| `exchange_rates` | 2 |
| `incentive_adjustments` | 0 |
| `incentive_allocations` | 4 |
| `incentive_configurations` | 6 |
| `incentive_rules` | 36 |
| `incentives` | 2 |
| `integrations` | 2 |
| `leads` | 9 |
| `location_geocode_cache` | 0 |
| `login_approvals` | 0 |
| `login_events` | 2 |
| `machines` | 62 |
| `mpack_types` | 1 |
| `notifications` | 81 |
| `oauth_states` | 0 |
| `order_confirmations` | 0 |
| `order_documents` | 2 |
| `order_versions` | 5 |
| `orders` | 4 |
| `otp_challenges` | 0 |
| `payments` | 0 |
| `pending_signups` | 0 |
| `permissions` | 91 |
| `price_history` | 4 |
| `pricing_configurations` | 1 |
| `products` | 41 |
| `quotation_counters` | 7 |
| `quotation_versions` | 8 |
| `quotations` | 8 |
| `reminders` | 9 |
| `repair_backups` | 1 |
| `roles` | 4 |
| `security_email_outbox` | 1 |
| `system_migrations` | 8 |
| `user_bank_details` | 0 |
| `users` | 4 |
| `whatsapp_logs` | 2 |
| `workdrive_document_versions` | 9 |
