# Authentication and location-permission diagnosis

## Confirmed observations

The reported `POST /api/v1/auth/login 401` with
`authenticated=False method=password` is emitted when `verify_password()`
returns no user. It precedes location validation, device registration, approval
and session issuance. `/me 401` before login is normal anonymous bootstrap.
An OTP-request 200 is a generic acknowledgement, not authentication success.

A read-only audit of the configured `moneda.users` collection found the account
from the screenshot, active, with a scrypt hash and an exact email lookup match.
Its Admin role is intentionally ineligible for Superadmin-only email OTP login.
No password was read, reset or hash rewritten. This audit cannot verify the
password submitted in Chrome, or prove that an independently started server
uses exactly the same process environment. The credential-verification result
for the original failed attempt remains unknown. Subsequent real retries did
verify the password successfully, without resetting it.

The missing native location prompt had a concrete application cause: the live
localhost document returned
`Permissions-Policy: camera=(), microphone=(), geolocation=()`.
Both Vite and Flask set this deny-all policy. It overrides a site setting of
Ask. Geolocation is now allowed only for the same origin, `(self)`, while camera
and microphone remain disabled. Nginx ships the same policy without duplicate
upstream header values. A HEAD request to the running Vite page confirmed the
corrected header. The running Flask process still needs a restart if it returns
the old policy; debug mode alone did not reload that process during inspection.

## Authentication corrections

- Identifier lookup checks exact IDs, normalized usernames, anchored
  case-insensitive usernames and case-normalized email, with a case-insensitive
  legacy email fallback. MongoDB previously used a case-sensitive username
  regex despite the documented case-insensitive behavior. This does not explain
  a 401 for an already exact email match by itself.
- Werkzeug scrypt and PBKDF2 verification are preserved. Malformed/unsupported
  hashes fail closed; no plaintext fallback or automatic credential migration.
- Active accounts require the stored boolean `true`. Roles and device approval
  remain server-controlled; Admin/Superadmin keep their approval exemption.
- Password login remains a complete credential method, with GPS before the
  final authenticated session. OTP is a separate Superadmin-only method and
  final OTP login also requires GPS. Requesting a code creates no login session.
- Loopback HTTP development requests are accepted only in the development
  environment with loopback peer, host, configured frontend and Origin.
  Production still requires verified HTTPS and secure cookies. Use
  `SESSION_COOKIE_SECURE=false` for ordinary HTTP local development; never carry
  this setting into the production HTTPS environment.
- Structured `auth_diagnostic` records show boolean lookup, active-account,
  password/hash-verification, OTP, GPS receipt/validation, device-policy and
  session stages. Server-generated trace IDs correlate stages. They contain no
  passwords, hashes, identifiers, codes, cookies, tokens or coordinates. Public
  credential failure responses remain generic.

## Browser behavior and manual verification

The initial consent checkbox is always unchecked. Permissions API observation
never requests location or grants consent. It starts in advance and is never
awaited in the Sign in event stack. Ask/Prompt, Granted, or unsupported
Permissions API reaches `getCurrentPosition` immediately from the explicit
Sign in event, using high accuracy, 15000 ms timeout and zero maximum age.
Fingerprint loading and authentication requests happen only after valid GPS.

Known denied permission stops repeated native requests and exposes Retry
Location. Retry rechecks changed settings and never authenticates or caches
GPS for later sign-in. Browser API error 1 is not necessarily a permanent site
block: OS location permission and document Permissions-Policy can cause it too.
The failure-only diagnostic line distinguishes observed browser permission,
secure context and page policy without revealing location. Both Chrome's
`featurePolicy` and newer `permissionsPolicy` document APIs are recognized.

After updating the server policy, completely reload or reopen the login tab;
an already loaded document can retain its old effective policy. If the page
still reports `Page policy: blocked`, check the actual HTML response and any
embedding parent. If it reports `allowed` but browser permission is denied,
check the site permission, Chrome's global Location preference, OS Location
services and desktop-app access, and any organization policy. The app cannot
override those controls. Native permission prompts and credentials remain under
the user's control.

Browser automation was blocked because its host was unavailable and native
Windows observation could not verify the current browser URL. After restarting
the backend and reopening the tab, the user confirmed login works and supplied
two real localhost traces on November 27: both show valid GPS, verified password,
session creation, `POST /auth/login 200` and authenticated `GET /me 200`.
This is user-performed verification, not agent browser automation. Production
Chrome permission behavior has not been verified or deployed by the agent.

## Login response latency

The same traces identify synchronous security email as the remaining delay.
Authentication completed in about 0.28 seconds, but Zoho delivery delayed the
HTTP response another 1.2 to 3.1 seconds. The response now waits only for durable
queue insertion; login-alert delivery runs in a background worker.

`LOGIN_SECURITY_EMAIL_ASYNC=true` is the default. Restart the backend to load
it. Each application process drains the MongoDB `security_email_outbox` using
atomic claims and five-minute leases. Failed sends retry up to five times with
backoff, and expired jobs are not sent. Email content is scrubbed after success
or final failure. A one-day TTL index schedules eventual MongoDB removal; TTL
cleanup is asynchronous. User deletion also removes this user's queued records.
Startup creates these indexes automatically; no manual data migration is needed.

The audit and in-app notification remain synchronous and existing recipients
and content are preserved. OTP and approval-link delivery retain their current
flow. If enqueueing fails, delivery falls back to the existing inline path.
Delivery is at least once: a process crash after provider acceptance but before
acknowledging the job can cause a duplicate email. No new service is required.
Automated tests verify nonblocking login and delivery/retry behavior with a
recording provider. Real post-change response timing still needs a user retry
after restart; no real email was sent by these tests.

## Changed files for this diagnosis

- `frontend/src/auth/login-location.ts`
- `frontend/tests/login-location.test.mjs`
- `frontend/vite.config.ts`
- `backend/app/__init__.py`
- `backend/app/auth/service.py`
- `backend/app/auth/routes.py`
- `backend/app/auth/login_location.py`
- `backend/app/auth/diagnostics.py` (new)
- `backend/scripts/audit_login_account.py` (new, read-only)
- `backend/tests/test_auth_diagnostics.py` (new)
- `backend/tests/test_login_location.py`
- `backend/app/communication/security_outbox.py` (new)
- `backend/tests/test_login_email_outbox.py` (new)
- `backend/tests/test_user_deletion.py`
- `backend/app/devices/service.py`
- `backend/app/repositories/store.py`
- `backend/app/admin/user_deletion.py`
- `backend/app/config.py`
- `.env.example`
- `docker/nginx.conf`
- This document and the updated location-consent deployment notes.

Tests use synthetic credentials/coordinates and recording providers in isolated
memory storage. They verify `/auth/login 200`, persistent cookies and
authenticated `/me 200`. The separate real-login evidence is the user-supplied
trace described above. No production deployment or credential change was performed.

Recorded validation for this change: 132 focused authentication/device/IP tests
passed (the combined run with the initial five queue tests passed 137 tests).
The final seven email-queue tests plus password/OTP/session/login API selection
passed 21 tests with 82 deselected. User-deletion cleanup and rollback tests
passed all four tests. Frontend permission tests passed 21 tests and the production build
and whitespace check passed. An earlier broad `-k auth` API selection also
matched unrelated names containing `authoritative`/`authorized`, reproducing
six already-reported pricing/order failures; the refined authentication-only
selection passed. The full backend suite was not rerun for this diagnosis.

References: [Geolocation specification, user/system denial](https://www.w3.org/TR/geolocation/),
[MDN geolocation Permissions-Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Permissions-Policy/geolocation).
