# Device management and concurrent session redesign

Update: role-derived limits and global role defaults below have been superseded
by [stored individual device limits](moneda-individual-device-limits-20261130.md).
The remaining session and device-security design is retained.

Date: 2026-11-30. Local implementation on `main`; no production deployment,
VPS changes, production database operations, commit or push were performed.

## Policy agreed for this implementation

| Account role | Default concurrent devices | Approval of a new credential |
| --- | ---: | --- |
| Superadmin | 2 | Automatic, subject to explicit prior decisions |
| Admin | 1 | Only the first registered device is automatic; subsequent devices need Superadmin approval |
| Other roles | 1 | Superadmin approval required |

An active Superadmin may configure another user's limit from 1 through 5.
Both role groups have a ceiling of 5. Users cannot change their own limits.
Default changes preserve the acting Superadmin's effective limit as an explicit
override, preventing an indirect self-limit change.

The Admin first-device marker is permanent account metadata and is written
inside the account activation transaction. Logging out or a timestamp collision
does not make a subsequent device eligible for the first-device exception.
An explicitly denied/revoked credential stays blocked. Reinstatement makes it
pending and requires fresh login and manual approval, including privileged roles.

## Previous behavior and resulting architecture

The previous signed Flask cookie contained a user/device association but no
individual session identifier or authoritative shared session record. Logout
cleared the local cookie. Approved historical device rows were counted alongside
current access, and ordinary approval did not enforce a concurrent-device limit.

The existing signed Flask cookie is retained. It now includes an opaque
`auth_session_id`; its authoritative state is stored in `auth_sessions`.
This is the first individual server session ledger in this checkout, rather
than a second session mechanism alongside an existing ledger.

Each session records its user, device, login event, activation time, expiry,
state, role snapshot, password snapshot, CSRF token, termination reason, actor
and replacement device/session. Credential snapshots and CSRF tokens are never
returned by the session-history API. The CSRF token for the current session is
returned through bootstrap and the authorized device workspace only.
The password snapshot is a SHA-256 change marker derived from the stored hash;
the session ledger does not duplicate password hashes.

`load_current_user()` requires a valid ledger association on every authenticated
request. Expired, logged-out, revoked, foreign or missing sessions fail closed.
A password change invalidates older password snapshots. Inactive accounts fail
the existing active-account check. Device access also requires both approved
trust and an active ledger session. Presence updates do not revive expired or
revoked sessions.

Pending and blocked login contexts expose only the existing restricted bootstrap,
device-status polling and logout. They cannot access business APIs. Denial can
therefore show the actual reason in the pending browser without granting access.
Logout invalidates that restricted context server-side too. Revoked/replaced
active sessions return 401 on their next protected request; the frontend returns
to sign-in or explains that the pending session ended.

## Activation and concurrency

`backend/app/devices/lifecycle.py` centralizes activation, limit calculation,
approval transitions, reconciliation, termination, security notifications and
audit events. Memory tests use a rollback snapshot under the existing store
lock. Mongo uses `start_session().with_transaction()` with no nontransactional
fallback. Transactions are mandatory in the eventual target database.

Activation writes the user record with a distinct lifecycle revision. It also
writes the shared device-policy setting, serializing default changes against
activation across backend workers. Approval rechecks and writes the acting
Superadmin record to conflict with concurrent demotion/deactivation.

A pending device consumes no active slot and does not displace an existing
session. Approval validates user/device/request/session ownership, pending state,
request expiry and current Superadmin authority in the same transaction. It
activates the newest pending session and ends excess older active sessions.
The newly activated device is retained. Reauthentication on one credential ends
its preceding session; browser tabs do not count as separate device slots.

Existing approved credentials can authenticate again after fresh credentials
and GPS; that creates a new activation and applies the current limit. Session
replacement does not revoke the device's historical trust or delete its record.

Role changes through the existing user-update service reconcile limits inside
that service's transaction. A role change performed outside that service is
also detected at the next authenticated request. Per-user/default limit changes
immediately reconcile affected active sessions and record old/new policy values.

## Approval, notifications and API boundaries

New routes are registered on the existing devices blueprint at both `/api` and
`/api/v1`, preserving the current routing structure:

- `GET /device-management?user_id=...`: own workspace, or another user's workspace for Superadmin.
- `POST /device-management/<user_id>/<device_id>/decision`: Approve, Deny, Revoke or Reinstate.
- `POST /device-management/<user_id>/sessions/revoke`: own sessions, or Superadmin administration; bulk requires confirmation.
- `PATCH /device-management/<user_id>/<device_id>/label`: descriptive label/type changes only.
- `POST /device-management/policy`: Superadmin defaults or another user's individual limit; requires confirmation.

All mutation routes require an authenticated device session and a synchronizer
CSRF token. The existing Origin guard remains effective. A current Superadmin
cannot approve or deny their own pending device. Ordinary Admins cannot decide
requests or configure limits. Crafted bulk/operator payloads cannot set device
authority. The legacy Admin mutation endpoints invoke the same lifecycle policy
and require CSRF. The legacy device DELETE route returns 410 and retains history.

Email GET/HEAD visits are read-only reviews. An email token identifies one
pending request; it no longer substitutes for an authenticated Superadmin.
POST requires Superadmin authority and CSRF and accepts only Approve/Deny actions.
Processed links cannot be replayed as revocation or another security action.
An old request cannot approve a newer session after reauthentication.

Pending requests produce a notification for each active Superadmin. Decisions,
session replacement/revocation and limit changes notify the affected user.
Event keys prevent repeated notification insertion for the same event; the
approval-email claim serializes repeated notification handlers for one request.
Notifications link to the appropriate device record. Clicking or marking read
never records a security decision. Notification and pending-list refresh use
15-second polling; actual authorization is enforced on every backend request.

## Active devices, history and descriptive names

The Users table and editor show `active / limit`, not the historical device
count. The workspace provides Active Devices, Pending Approvals, Device History
and Device Policy. The user menu exposes My Devices for every role.

Only approved devices with unexpired, non-revoked active ledger sessions count.
Logged-out, replaced, expired, pending, denied and revoked records remain in
history. Users may name their own devices and sign out their own sessions;
Superadmins can inspect/manage another user's sessions and history.

Login permits Laptop, Desktop PC, Mobile phone, Tablet, Other or Custom label,
plus an optional display name of at most 80 characters. These are descriptions,
not verified hardware identity. They do not change the credential, fingerprint
or approval state. Browser fingerprint equality never grants device trust.

History filters cover user, browser, declared type, status/decision, date range
and recorded public IP. Login events retain their own observed IP, browser/OS,
GPS and accuracy. New device-history entries snapshot non-GPS event metadata;
legacy unknown metadata remains unknown. GPS rendering continues to use the
existing retained-location policy and canonical Admin/Superadmin access boundary.
Ordinary users receive their own device metadata without precise GPS reports.
No current IP is assigned to an old event.

## Safe migration and eventual release requirements

The migration is explicit and idempotent:

```powershell
python backend/manage.py migrate-device-sessions
python backend/manage.py migrate-device-sessions --apply
```

The first command performs a read-only preview against the explicitly configured
target. The second requires separate execution authorization for that target.
Neither command was run against a real database during this work.

This migration avoids the app factory and unrelated business startup migrations.
It initializes the device-policy setting, adds missing descriptive metadata and
stable public references, records a migration marker/audit event, and preserves
every historical device row, registration time, decision and history entry.
It does not invent sessions, IP addresses or GPS reports. No approved device is
made pending; no denied/revoked device is made approved.

Legacy signed cookies lack a ledger session ID and require one fresh sign-in.
Their approved browser credential retains trust if the HttpOnly device cookie
is still available. No server can enumerate the old signed cookies and safely
manufacture individual sessions for them. This cutover is intentional.

An eventual release needs a transaction-capable MongoDB replica set or sharded
cluster, the explicit metadata migration, the normal minimal session indexes,
unchanged production HTTPS/Secure-cookie/proxy trust configuration, and a real
two-browser login/approval/replacement test. No production deployment or database
change is authorized by this report. The existing push-to-main workflow deploys
automatically, so a future push must account for that deployment trigger.

## Validation

The pre-change commit `5bfece9` was archived into a temporary directory without
creating/switching a branch. Its selected device/authentication suites passed
312 tests; its additional authentication/signup/OTP cases passed 25 tests.
No pre-existing failures were found in those selected suites. The entire backend
suite was not run, and previous unrelated full-suite failures are not claimed fixed.

Tests run with `.env` loading disabled, synthetic secrets, isolated temporary
upload/PDF directories, MemoryStore and outbound sockets disabled. Browser tests
serve the built frontend from a temporary loopback server and intercept all API
traffic with synthetic records; nonlocal requests are blocked. No real email,
OTP, GPS or customer request is sent.

Final results:

| Check | Result |
| --- | --- |
| Combined selected backend regressions | 376 passed, 0 failed; 71 unrelated API tests deselected; 295.53 seconds |
| Final focused lifecycle, presence and signup checks after security review | 41 passed, 0 failed; overlaps the combined suite |
| New lifecycle cases | 39, included in the above runs |
| Existing frontend GPS/denial tests | 27 passed, 0 failed |
| Rendered browser scenarios | 2 passed at 1440 and 390 pixels, covering Superadmin, Admin and ordinary-user views |
| TypeScript and production build | Passed |
| Python syntax and Git whitespace checks | Passed |

The combined run covers `test_device_lifecycle.py`, `test_devices.py`,
`test_device_denial_regression.py`, `test_login_location.py`,
`test_login_transport_security.py`, `test_client_ip.py`, `test_auth_datetime.py`,
`test_login_email_outbox.py`, `test_superadmin_account_policy.py`,
`test_auth_diagnostics.py`, `test_access_management_security.py`,
`test_user_deletion.py`, and the 25 authentication/password/OTP/signup/logout/
session cases selected from `test_api.py`. Existing tests were updated to use
explicit valid-ledger fixtures and authenticated CSRF decisions, preserve
historical device rows, inspect actual login entries rather than the final
history entry, and expect new ordinary signups to wait for approval.

Browser checks exercise notification navigation without a decision, the separate
approval confirmation, CSRF transport, active/history separation, historical IP
filtering after GPS expiry, policy visibility by role, dialog bounds and absence
of page-wide overflow/script errors. All API responses are mocked. Screenshots
of desktop/mobile history and the phone approval panel were visually inspected.

Real MongoDB isolation under multiple processes and real production browser
login remain unverified; thread races and independent Flask-app revocation are
covered in the isolated tests.

Final Git state: `main`, HEAD `5bfece9`, 32 changed/new files, empty index. No
commit, push, migration against a real database or deployment was performed.

## Changed files

Backend:

- `backend/app/devices/lifecycle.py` — shared transactional lifecycle and sessions.
- `backend/app/devices/management.py` — authorized workspace/policy/session APIs.
- `backend/app/devices/migration.py` — explicit preservation migration.
- `backend/app/devices/routes.py` — authenticated read-only email review/POST decisions.
- `backend/app/devices/service.py` — registration, session binding, event metadata and notifications.
- `backend/app/auth/routes.py` — server-side logout invalidation.
- `backend/app/middleware/access.py` — ledger validation before identity/permissions.
- `backend/app/api/system.py` — current-session CSRF bootstrap.
- `backend/app/admin/routes.py` — shared policy on legacy routes and active counters.
- `backend/app/admin/user_policy.py` — transactional role/limit reconciliation.
- `backend/app/admin/user_deletion.py` — include session credentials in existing account deletion.
- `backend/app/repositories/store.py` — minimal session lookup indexes.
- `backend/app/__init__.py` — lifecycle error responses.
- `backend/manage.py` — explicit preview/apply migration command.

Frontend:

- `frontend/src/pages/devices.ts` — four-section device workspace and confirmed decisions.
- `frontend/src/pages/device-pending.ts` — ended-session recovery.
- `frontend/src/pages/management.ts` — active counters and workspace links.
- `frontend/src/layouts/shell.ts` — own-device entry and notification links/refresh.
- `frontend/src/state/store.ts` — device workspace routes.
- `frontend/src/main.ts` — allow device management without selecting a customer.
- `frontend/src/api/client.ts` — current-session CSRF transport.
- `frontend/src/auth/login-location.ts` — descriptive device fields alongside unchanged mandatory GPS.
- `frontend/src/styles/pages.css` — responsive device workspace styling.

Tests and report:

- `backend/tests/test_device_lifecycle.py` — lifecycle, authority, race, rollback and migration cases.
- `backend/tests/auth_helpers.py` — explicit valid-ledger fixtures for authority-only tests.
- `backend/tests/test_devices.py` — updated authenticated approval/history expectations.
- `backend/tests/test_device_denial_regression.py` — retain scanner/rejection protections under authenticated decisions.
- `backend/tests/test_client_ip.py` — real login-event IP assertions with valid inspector sessions.
- `backend/tests/test_superadmin_account_policy.py` — valid-session fixture; authority attacks preserved.
- `backend/tests/test_api.py` — signup now correctly waits for ordinary-device approval.
- `frontend/tests/device-workspace.browser.mjs` — desktop/mobile mock browser checks.
- `docs/security/moneda-device-session-redesign-20261130.md` — this report.
