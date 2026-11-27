# Mandatory GPS consent at login

The existing Flask session and trusted-device flow requires consented, fresh
browser geolocation for password, Superadmin OTP, emergency, signup auto-login
and local demo sessions. Admin/Superadmin retain their device-approval exemption
but require GPS. No second login route or authentication system was added.

## Collection and validation

The exact requested consent checkbox is initially unchecked. Sign-in stays
disabled until checked. Submission calls `getCurrentPosition` using high
accuracy, a 15-second timeout and zero maximum age. Every retry collects again.
Denied permission, missing services, timeout, invalid coordinates, poor accuracy,
fingerprint failure or consent withdrawal prevent submission. No background GPS
watch, previous GPS fallback or approximate IP substitution is used.

The official npm distribution `@fingerprintjs/fingerprintjs` is pinned to 5.3.0,
bundled by Vite with `monitoring: false`. Its documented official CDN is
`https://openfpcdn.io/fingerprintjs/v5`; runtime CDN access is unnecessary here.
Only visitorId is sent, not fingerprint entropy components. Existing server UA
parsing supplies browser/OS/version/type. This identifier is a reported signal,
not a hardware ID, and never replaces the hashed HttpOnly browser token or
grants approval by itself. GPS is also browser-reported, not physical-presence
attestation. Direct callers can fabricate valid reports; the server can require
and validate a report, not prove that a GPS sensor was used.

The existing login endpoints require `location_consent: true`, ISO timezone-aware
`consent_timestamp` and `location_timestamp`, `consent_policy_version` equal to
`2026-11-27`, numeric latitude/longitude/accuracy, a 32-character hex fingerprint,
and `device_info.user_agent`. Coordinates must be finite and in range; accuracy
must be 0–1000 metres. GPS must be at most 120 seconds old, with 30 seconds of
clock skew; consent must be at most 15 minutes old. Reused user/GPS timestamp
pairs are rejected. Keep client and server clocks synchronized.

Credentials and activation are checked before storing location or registering a
device. Invalid credentials retain the existing security failure audit without
submitted GPS. Missing/invalid GPS cannot create an authenticated session or
successful login event. There is no production location-bypass configuration.

## VPS deployment

Production requires HTTPS and a Secure session cookie. `SESSION_COOKIE_SECURE`
is forced on outside development/test environments, even if an old production
`.env` sets it false. HttpOnly, SameSite=Lax, path `/`, and an unset cookie domain
remain the defaults. Local HTTP login is disabled unless both `FLASK_ENV=development`
and `LOCAL_HTTP_LOGIN_ENABLED=true` are explicitly configured; the request peer
must be loopback/private and host, frontend origin, and Origin must identify
localhost. GPS and credential checks still apply.

For HTTPS termination at a reverse proxy, the proxy must overwrite
`X-Forwarded-Proto` with the original scheme. The Docker Nginx hop preserves that
assertion instead of replacing it with its internal HTTP scheme. Flask accepts it
only from an IP/CIDR explicitly listed in `TRUSTED_PROXY_IPS`, with the exact
`TRUSTED_PROXY_PROTO_HOPS`; leave those values disabled until the VPS ingress
addresses and hop chain are inspected. Keep the Flask upstream inaccessible to
untrusted clients. Never set trust counts based only on this example.
Use `SESSION_COOKIE_SECURE=false` for HTTP localhost development.

The document must send `Permissions-Policy` with `geolocation=(self)`, not
`geolocation=()`. Vite, Flask and the Nginx container now use the same-origin
policy while keeping camera and microphone disabled. Existing tabs must be
fully reloaded after this header changes. See [login diagnosis](login-auth-diagnosis.md).

```dotenv
TRUSTED_PROXY_IPS=<verified VPS proxy IPs/CIDRs>
TRUSTED_PROXY_HOPS=<verified X-Forwarded-For count>
TRUSTED_PROXY_PROTO_HOPS=<verified X-Forwarded-Proto count>
SESSION_COOKIE_SECURE=true
LOGIN_LOCATION_RETENTION_DAYS=90
GPS_REVERSE_GEOCODER_URL=
```

Scheme forwarding is accepted only from allowlisted peers and for http/https.
Restrict direct access to the Flask upstream. See [VPS IP tracking](device-login-ip.md)
for the Superadmin diagnostic procedure.

On 2026-11-27 the VPS was inspected through SSH. Host Nginx terminates TLS and
overwrites `X-Forwarded-Proto` with `$scheme`, then proxies to `127.0.0.1:3005`.
Docker Nginx preserves this single protocol value. A marked HTTPS config request
was observed arriving at Flask from `172.16.5.5` with the value `https`.
The production rejection was `request_scheme_not_https`: Secure cookies were
already enabled, but `TRUSTED_PROXY_IPS` was empty and protocol hops were zero.
The measured protocol trust configuration is the frontend container's exact IP
and `TRUSTED_PROXY_PROTO_HOPS=1`. The protocol count is one even though two
Nginx processes are involved, because the inner hop preserves one value.

Both published Docker ports bind to loopback so external callers cannot submit
a forged protocol directly to Docker Nginx or Flask. Preserve that restriction
when enabling protocol trust. Docker can assign a different container address
after recreation: inspect the frontend's address after every deployment, compare
it with the configured exact peer, and update/recreate the backend if necessary.
Do not widen the allowlist to all Docker networks to avoid this check. Protocol
trust does not require enabling IP forwarding trust; its separately measured
`TRUSTED_PROXY_HOPS` setting may remain zero.

## Address enrichment

Optionally configure a private or contracted Nominatim-compatible `/reverse`
endpoint in `GPS_REVERSE_GEOCODER_URL`. Public `nominatim.openstreetmap.org` is
rejected because its usage policy prohibits personal/confidential data.
Until configured, valid GPS is saved with an unavailable readable address.

Requests use `format=jsonv2`, `lat`, `lon`, `addressdetails=1`, and
`accept-language=en`, an identifying User-Agent, two-second timeout and no
redirects. Results cache for one day, failures for one minute. A datastore
compare-and-set limits new lookups to one per second across workers; busy
lookups skip enrichment. HTTP 429 adds a one-minute cooldown. Provider failures
cannot block valid GPS login. Configure appropriate provider/privacy terms
before enabling an external processor; no identity or credentials are sent.

## Storage, privacy and retention

New `login_events` documents store one location snapshot per authenticated login:
user/device IDs, fingerprint, public IP, coordinates, accuracy, GPS timestamp,
consent/time/policy, reported source, server-parsed device details, address and
provider/timestamp, login time, initial approval status and expiry. Later approval
adds decision fields without altering coordinates. Audit/notification records
link to the event ID.

Device records keep only the latest event ID and fingerprint. Device history
keeps event IDs, so exact GPS is not duplicated into permanent device/audit
documents or browser session cookies. Only the existing authorized Admin and
Superadmin trusted-device endpoint resolves location reports. Ordinary user
responses omit them. Maps links open only on explicit administrator action and
send no referrer. Old missing GPS is never backfilled.

`LOGIN_LOCATION_RETENTION_DAYS` defaults to 90, bounded to 1–365 days. Each new
event gets an expiry. Reducing retention for older data requires an approved
expiry update. Expired reports are excluded by reads even before Mongo TTL
deletes them. Emails sent to authorized Superadmins use the same event snapshot;
email copies follow company mailbox retention rather than database TTL.

Startup creates TTL indexes for `login_events.expires_at` and
`location_geocode_cache.expires_at`, a unique user/GPS timestamp index and a
device/login-time lookup index. No SQL migration or historical rewrite is
needed. Existing device history/approval records are preserved. Permanent user
deletion also cleans up the user's precise login reports.

## Verification boundaries

Run `npm run test:login-location`, `npm run build`, and backend GPS/auth/device
tests. Legacy auth tests use a synthetic browser-reporting test client; direct
API enforcement tests disable it explicitly. Tests use fabricated coordinates
and mocked providers with recording emails. They do not prove real GPS or IP
acquisition or production delivery.

After deployment, verify the permission prompt on desktop/mobile, approved
device repeat login, denial/timeout and new-device approval. Compare the actual
MongoDB event, admin history and delivered email. Check ordinary-user access and
Mongo TTL indexes. This requires authorized VPS access and real external logins.

References: [FingerprintJS API](https://github.com/fingerprintjs/fingerprintjs/blob/master/docs/api.md),
[Nominatim reverse API](https://nominatim.org/release-docs/latest/api/Reverse/),
[Nominatim privacy policy](https://operations.osmfoundation.org/policies/nominatim/).

## Files and recorded checks

Login/UI changes:

- `frontend/src/pages/login.ts`
- `frontend/src/pages/auth.ts`
- `frontend/src/auth/login-location.ts` (new)
- `frontend/src/api/index.ts`
- `frontend/src/pages/management.ts`
- `frontend/src/utils/login-location-view.ts` (new)
- `frontend/src/styles/pages.css`
- `frontend/package.json` and `frontend/package-lock.json`

Backend changes, including the still-uncommitted centralized public-IP fix:

- `backend/app/auth/routes.py`
- `backend/app/auth/login_location.py` (new)
- `backend/app/devices/service.py`
- `backend/app/devices/routes.py`
- `backend/app/devices/geolocation.py`
- `backend/app/admin/routes.py`
- `backend/app/admin/user_deletion.py`
- `backend/app/middleware/client_ip.py` (new)
- `backend/app/services/audit.py`
- `backend/app/repositories/store.py`
- `backend/app/config.py` and `backend/app/__init__.py`

Tests/configuration/documentation:

- `backend/tests/test_login_location.py` (new)
- `backend/tests/test_client_ip.py` (new)
- `backend/tests/test_devices.py`
- `backend/tests/auth_helpers.py` and `backend/tests/conftest.py`
- `frontend/tests/login-location.test.mjs` (new)
- `.env.example`, `docs/device-login-ip.md`, and this document

Initial GPS implementation verification on 2026-11-27, before the subsequent
authentication/permission-policy diagnosis: full backend suite **388 passed, 25 failed**.
The failure names match the previously reported quotation, pricing, customer,
CRM and invitation failures. All 36 GPS tests, 47 IP tests, 28 device/auth tests
and 4 deletion tests passed within that run. Frontend location tests **13 passed**;
production build and `git diff --check` passed. Production dependency audit
reported no vulnerabilities. Providers and locations were mocked in tests.
No deployment or real external GPS/login verification was performed.
