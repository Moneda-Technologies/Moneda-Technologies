# Moneda security and incident recovery assessment

28 November 2026. Scope: local code, isolated synthetic reproduction and existing dated evidence. No production access, credential changes, host probing or remediation occurred. [Evidence labels](moneda-system-overview.md#reading-guide-and-evidence-limits); [full recommendation register](moneda-improvement-roadmap.md).

## Security verdict

Two separate trust boundaries require priority attention: **application Admin/Superadmin separation** and **deployment-account/host-root separation**. The application flaw below was reproduced locally. The host incident is confirmed by the existing 27 November assessment and its retained evidence, not newly investigated here. Neither establishes malicious intent or proves exfiltration. Absence of observed persistence does not re-establish host trust.

## Confirmed application finding: A2, Admin can create Superadmin authority

**Severity: Critical; locally verified in MemoryStore.**

`backend/app/admin/routes.py:update_user` is protected by `permission_required("users.update")`. The seeded Admin has this permission (`services/seed.py:ROLE_PERMISSIONS`). The allowed changes include `role_id`. The handler permits Admin or Superadmin to manage the hierarchy, prevents changing one's own role, and verifies that the requested role exists. It does not restrict assigning `superadmin` to another account. The safe role-options endpoint hides Superadmin for Admin, but that does not restrict a crafted API request.

Reproduction performed in this audit:

1. Create app with `TestConfig`, synthetic keys, recording email, temporary files and MemoryStore; no MongoDB connection.
2. Insert synthetic active Admin actor and ordinary target; authenticate the test-client session as that Admin.
3. `PATCH /api/v1/admin/users/audit-target` with `{"role_id":"superadmin"}`.
4. **Observed: HTTP 200; saved target `role_id=superadmin`.** No real user or production record was changed.

This lets an Admin promote an accomplice/controlled existing account or another account whose credentials they possess into protected authority. It does not prove any production account has done so. If deployment permissions have been customized to remove `users.update`, that actor cannot invoke this path; deployed role state was not refreshed here.

Recommended fix: require canonical Superadmin authority for promotion/demotion involving Superadmin and protected account actions; validate target/actor/role transition in one backend policy. Guard last-active-Superadmin on both deactivation and demotion under concurrent updates. Explicitly enumerate which Admin changes remain allowed. Regression acceptance: direct crafted role PATCH returns 403 for Admin, permitted Superadmin changes succeed, self/last-authority invariants hold and audit records describe old/new role without credentials.

## Security control assessment

| Area | Existing control / evidence | Remaining issue or verification |
|---|---|---|
| Passwords | **C:** Werkzeug hashes; supported scrypt/PBKDF2 checks; active-user check; signup policy; Superadmin password management | Password-change timestamp is not shown as a global session invalidation boundary. Define session epoch/revocation after reset, sensitive permission changes and incident recovery (A3) |
| OTP | **C:** six digits, hashed, 10-minute expiry, 60-second resend, five attempts; endpoint rate limits | Verification reads challenge then updates attempts/used separately. Concurrent valid submissions can both pass absent atomic consume; local concurrency proof not performed. Use conditional consume and atomic attempt increments; unique active-challenge model (A4) |
| Sessions/cookies | **C:** signed Flask sessions, HttpOnly, SameSite=Lax, production Secure enforcement, 30-day default lifetime and refresh; current user reloaded from DB | Signing is not server-side revocation. Logout clears current cookie but does not invalidate a copied valid cookie globally. Device exemption must remain intentional; implement server session registry/epoch and idle/absolute bounds (A3) |
| CSRF | **C:** authenticated mutation guard rejects mismatched Origin when present; CORS restricts configured origin | Missing Origin accepted; unauthenticated state transitions/login need explicit policy. SameSite and JSON constraints help but are not proof of complete CSRF coverage. Add token/Fetch Metadata/origin+referer policy with tested non-browser exceptions (A5) |
| Throttling | **C:** login/OTP/emergency route limits; Compose Redis | Validate trusted-IP key and identifier controls, resend/verification concurrency, multi-worker behavior and Redis failure mode. No live brute-force attempt performed |
| Device approval | **C:** server-enforced device state; hashed tokens; pending/revoked isolation; Admin/Superadmin exemption | Preserve role exception; do not claim devices gate privileged accounts. Risk decision: stronger privileged reauthentication/MFA through explicit policy approval (A3) |
| GPS/IP | **C:** consent policy version, freshness/accuracy/finite bounds, fingerprint format, replay query, TTL; explicit trusted proxies | Browser-reported signals can be spoofed and are not presence attestation. Reconfirm live proxy topology, denial UX and retention expiry. Minimize exact GPS in email/logs (A6) |
| RBAC | **C/V:** capabilities + server-side scope; Superadmin-only sensitive endpoints; confirmed role promotion flaw | Centralize actor/target/scope policies; decorator bypasses differ; test custom roles and protected identities (A2) |
| Object references | **C:** quotation scope helper, order/finance ownership checks, private proof/PDF/asset endpoints | Full IDOR exploit coverage unverified. Test every ID endpoint including histories/retry/restore/files/cross-customer and query aliases; do not claim no IDOR exists (A5/E2) |
| User deletion | **C:** Superadmin only, typed confirmation, self/last guard, transaction/no fallback, preserved business history | Last-authority concurrency across different actors and filesystem/remote assets retention need additional tests; do not equate account deletion with complete PII erasure |
| Uploads | **C:** 10MB request bound, image content validation, path confinement and PDF rendering in customer asset path | Payment proof path accepts declared data/type/size; MIME check is conditional on banking workflow, bytes are not decoded/content-validated there. Centralize decoding, real size/type/signature limits and quarantine; parser resource limits (A7) |
| PDF/archive | **C:** authorization and framing exceptions for embedded PDFs; Mongo saved binary versions | Test cross-customer/history/legacy-route retrieval and size/resource limits; never expose upload filesystem as public static root |
| OAuth/secrets | **C:** authenticated Fernet encryption, PKCE/state and server-side tokens | Dedicated key falls back to signing key; dev secret fallback and diagnostic redaction need production validation. Separate key migration/reconsent plan (A8) |
| Health/public config | **C:** unauthed health includes DB name/collection count and integration readiness; root health adds account ID | Split minimal liveness from protected detailed readiness; avoid identifier/topology disclosure (A9) |
| CSV | **C:** `reports/routes.py:quotations_csv` writes customer/name fields through `csv.writer` | CSV quoting does not neutralize spreadsheet formulas. Formula-prefixed user text needs export protection; no live formula execution attempted (A7) |
| DOM/XSS | **C:** shared escapeHtml used widely; many HTML template sinks | Not a proven absence of stored/DOM XSS. Trace user-controlled fields to all HTML/URL sinks, avoid raw HTML where feasible, add CSP after testing PDF/frame needs (A7) |
| Logging/audit | **C:** OAuth log filter and sanitized auth diagnostics; app audit records | WorkDrive logs include provider message/body; exact GPS appears in security-email HTML. Need field allowlists, PII retention, restricted access and off-host tamper-resistant logs (A6/E3) |

## Infrastructure incident and trust implications

**D:** [existing incident assessment](../security/moneda-production-incident-assessment.md) records a deployment account in Docker/sudo groups, rootful Docker socket access, unrestricted SSH keys, host filesystem/PID-sharing helpers, a root-owned Nginx site modification and an AppArmor-unconfined helper. The recovered helper commands did not require the literal `--privileged` flag. Current-container privilege flags therefore cannot establish that the deployment identity lacks host-root authority.

Docker explicitly warns that daemon access is powerful and the Docker group grants root-level privileges. Container AppArmor/capability hardening is defense in depth; it cannot constrain a caller allowed to request arbitrary new containers or disable profiles. [Docker daemon security](https://docs.docker.com/engine/security/), [Docker group permissions](https://docs.docker.com/engine/install/linux-postinstall/).

The dated host is shared with other applications and credentials. Root-only logs, complete persistence, firewall policy, historic outbound access and full integrity were not established. Recover Moneda onto a clean dedicated system; coordinate shared-host containment with other owners. Do not treat a package verification result, successful HTTPS response or clean running-container list as a forensic clearance.

## Proposed secure deployment authority (A1/A10)

```mermaid
flowchart TD
  Agent[Coding agent / local workspace only] --> PR[Reviewed change]
  PR --> CI[Isolated CI build + tests + scan + provenance]
  CI --> Registry[Immutable image digest / signed release manifest]
  Human[Independent human production approval] --> Release[Restricted release request]
  Registry --> Release
  Release --> Controller[Root-owned fixed deployment controller]
  Controller --> Rootless[Dedicated unprivileged Moneda runtime]
  Rootless --> App[Non-root API + worker + static web]
  App --> Atlas[Atlas app-only principal / restricted egress]
  App --> Private[Private uploads / backup destination]
  Admin[Independent administrator / console + separate SSH key] --> Host[OS / firewall / Nginx / TLS]
```

Production deployment identity has **no sudo, no rootful Docker group/socket/ACL, no arbitrary shell, no forwarding, no writable host Nginx/systemd/deploy script/Compose, and no namespace/mount authority**. Prefer a forced-command release endpoint/controller accepting only an approved release ID/digest from an allowlisted registry. Validate signature/provenance, repository, digest syntax and expected configuration. Do not interpolate caller input into shell commands. Root-owned wrapper, parent directories and fixed Compose file must be outside writable checkout; do not allow arbitrary Compose path, mount/env/command overrides, hooks, archive paths or `docker compose run`.

Use a dedicated rootless runtime account where feasible, but do not give the coding agent unrestricted access to that account or its socket: rootless Docker reduces host-root impact, not application data/secret authority. Separate deploy request, runtime identity and independent administrator. The privileged controller's permission should be a fixed, audited operation, not passwordless generic Docker/systemctl/nginx commands. Prove denial tests for arbitrary shell, root mounts, host PID, socket access and editing the wrapper/config before production approval.

Runtime proposal: non-root app UID; drop capabilities; no-new-privileges; AppArmor/seccomp retained; read-only root with explicit tmpfs and writable upload locations; resource/PID/log limits; no host namespaces or socket binds; DB/Redis private only; TLS ingress controlled independently; public application ports remain closed. Atlas needs an app database role rather than `atlasAdmin`; separate migration identity. No global Atlas network allowlist. Inventory actual required egress for DNS, Zoho, FX and backups before enforcing restrictions.

## Recovery and migration runbook proposal

1. **Preserve and establish independent access.** Independent administrator validates provider console and replacement admin key outside agent-accessible storage; preserve disk/log/evidence with hashes. Inventory active sessions, key owners, socket handles and all affected applications. No evidence destruction or shared-account lockout.
2. **Contain approved deployment authority.** Suspend/replace Moneda auto-deploy, restrict production approvals, revoke mapped old automation authority only after replacement access. Group/key removal alone does not kill existing sessions/open daemon connections. Explicitly terminate inventoried authority after approval; independently verify denied access.
3. **Prove recoverability first.** Obtain Atlas snapshot/PITR policy and an isolated restore; prepare encrypted uploads/secret/config package. Dated local reset backup is not a full production backup. Agree RPO/RTO; proposed initial targets RPO ≤24h and RTO ≤4h, tightened based on business needs.
4. **Build trusted replacement.** Reviewed source + immutable CI image, patched base OS, dedicated identities, private runtime, TLS, monitoring, known firewall and approved Atlas egress. Do not clone old OS/configuration as trusted.
5. **Resolve file gaps and key dependencies.** Re-inventory and transfer approved uploads with hashes; verify remote missing originals. Preserve the old integration decryption capability under independent control, migrate/reconsent grants safely, provision least-privilege DB identity. Rotate exposed credentials as an explicitly planned recovery action, not an ad hoc signing-key change.
6. **Staging validation before cutover.** No production mail. Test replay/authorization, financial transitions, PDFs/snapshots and archive retry; verify proxy/IP/GPS and file retrieval. Before first production startup, account for every startup migration; otherwise a supposedly harmless smoke test mutates Atlas.
7. **Approved cutover and rollback.** Establish write-freeze/worker drain if needed; compare record/reference/file manifests; switch ingress/DNS only after acceptance; monitor. Rollback returns to a verified release/config/data-compatible state, not automatically to the untrusted host. Never run duplicate mail workers against production accidentally.
8. **Close only on evidence.** Confirm application denial boundaries, backup restore, sender identities, grants, retained documents and incident log preservation. Decommission the old host only through separate owner-approved decision with shared-app dependencies addressed.

### Transfer/recreate/leave matrix

| Dependency | Dated evidence and recovery requirement |
|---|---|
| Atlas `moneda` | External, 55 collections at prior check; leave intact. Includes eight quotation versions, five order versions and two canonical order-document PDFs then; retain exact bytes/signature snapshots |
| Upload volume | Current signature file present at prior check; transfer whole approved volume with final manifest/hash/ownership. No user cookies copied |
| Missing originals | Customer logo and visiting card, and one profile photo, absent locally despite sync metadata. Verify remote WorkDrive objects; recovery/re-upload may be required. No guarantee of recovery |
| Generated PDF volume | Empty at prior check; re-inventory at cutover. Empty cache does not imply saved Mongo PDFs missing |
| Redis | Rate-limit state, not identified as authoritative session/business DB. Consistent migration or explicitly accepted reset; preserve security semantics |
| Compose Mongo volumes | Not active Moneda production DB in prior evidence. Retain until consumer/ownership proven; do not delete |
| Source/static data/templates/brand | Rebuild from verified release; preserve validated untracked overrides if any; not a database backup |
| Keys/grants/config | Encrypted Mail/WorkDrive tokens in Atlas + matching effective key; regional client config/folders/senders/routing, origins/proxy/GPS policy and required provider credentials. Provision via protected channel; no copying old SSH keys blindly |
| Host services | Recreate reviewed ingress/TLS/ACME/monitoring/deployment/firewall; restore from validated configuration intent rather than trusting old executable/config content |

## Independent verification still required

Current host root keys/sudoers/effective SSH/firewall/cloud rules, full filesystem/kernel integrity, outbound history, Atlas access logs/role/allowlist/backup controls, live remote object availability, token provider acceptance, branch protections/environment approval and key custody remain **U**. Dependency/CVE scanning and exploit testing were not performed, so no package is declared vulnerability-free. Backup hosting alone is not backup proof; obtain policy and actual restore evidence. [Atlas backup documentation](https://www.mongodb.com/docs/atlas/backup/cloud-backup/overview/).

CSRF hardening should follow a deliberately tested origin/token/Fetch Metadata design, not an assumption that CORS protects writes. [OWASP CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
