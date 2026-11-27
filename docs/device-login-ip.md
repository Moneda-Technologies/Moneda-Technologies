# Device login IP tracking on the VPS

## Production incident verified on 2026-11-27

The approved login at `2026-11-27T12:04:55.062000` stored a null IP because
the live backend had `TRUSTED_PROXY_HOPS=0`. It trusted the frontend for HTTPS
protocol forwarding but IP forwarding was separately disabled. Its diagnostic
reported `forwarded_chain_invalid_or_missing`, `trusted_proxy=true`, and
`trusted_proxy_hops=0`. The public IP had reached the backend in the forwarding
header and was discarded at the WSGI trust boundary, before persistence.

The measured path is browser -> Ubuntu host Nginx (TLS) -> loopback port 3005
-> Docker Nginx -> Flask. A marked HTTPS request reached Flask from
`172.16.5.5`; its IP header ended with the real visitor address and Docker host
gateway `172.16.5.1`. No Cloudflare edge was present. The host Nginx now sets
`X-Forwarded-For $remote_addr` instead of appending client-supplied values;
Docker Nginx appends its verified peer, the gateway. Both published application
ports are loopback-only. The separate protocol header contains one value.

The measured VPS settings are:

```dotenv
TRUSTED_PROXY_IPS=172.16.5.5,172.16.5.1
TRUSTED_PROXY_HOPS=2
TRUSTED_PROXY_PROTO_HOPS=1
TRUSTED_PROXY_USE_X_REAL_IP=false
CLOUDFLARE_PROXY_IPS=
```

These are verified addresses for this deployment, not portable defaults. After
container recreation, compare the frontend's current address/gateway with the
exact allowlist before accepting a deployment. Do not widen trust to all Docker
networks. The host file changed is
`/etc/nginx/sites-available/calculator.monedatechnologies.com`, with its original
saved as `.before-ip-fix-20261127`. Nginx configuration validation and reload
are required when changing this host file; rebuilding Docker alone does not
update it. The backend `.env` change requires container recreation.

Authentication IP diagnostics include the numeric socket peer, sanitized original
and processed forwarding chains, normalized request address/access route, header
presence, both trust counts, resolved IP, and storage result. Invalid header
strings become null, and logged chains are bounded. Passwords, cookies, OTPs,
authorization values and GPS reports are excluded. Old login events remain
unchanged; a fresh real login is required to verify persistence and display.

The production ingress must be verified before enabling forwarded addresses.
Port 3005 is for testing; its routing is not evidence of the production path.
No platform-specific proxy assumption is built into the application.

## Localhost diagnosis (2026-11-27)

The running local services were Python on port 5005 and Node on port 3005.
The frontend configuration proxies `/api` to `http://127.0.0.1:5005` with
`changeOrigin: true`; it does not enable automatic forwarded-address headers.
Changing Origin/Host does not discover a browser's Internet egress address.

A controlled POST to `/api/v1/auth/login` used the installed Vite server and
the checkout's Vite configuration, with only its target/port redirected to an
isolated Flask diagnostic listener. The existing resolver and checkout config
were used without starting the application, connecting MongoDB or authenticating.
It observed:

| Field | Observed value |
| --- | --- |
| Flask `request.remote_addr` / socket peer | `127.0.0.1` |
| `X-Forwarded-For` present | false |
| `X-Real-IP` present | false |
| `CF-Connecting-IP` present | false |
| Trusted proxy | false |
| Forwarded-address hop count | 0 |
| Connection classification | loopback |
| Resolved public IP | null |

The same controlled request with all three spoofed headers still resolved to
null. This is a proxy-path reproduction, not interception of the user's current
authenticated request. The earlier user-supplied real login access logs also
identified `127.0.0.1`; they did not include header-presence information. A fresh
real login after restarting loads the new presence/classification diagnostics.

`normalize_public_ip()` rejects `127.0.0.1`, `::1`, `192.168.1.114` and `10.1.2.3`
because they are not globally routable public addresses. It accepts public
addresses such as the synthetic test input `8.8.8.8`. This does not identify
that address as the user's actual IP. A null login snapshot becomes Unavailable
in the email/dashboard. GPS success cannot reveal or replace the network IP.

The existing `client_ip_diagnostic` log and protected diagnostic endpoint now
also include `connection_ip_kind` and three `forwarded_headers_present` booleans.
The raw numeric socket peer remains distinct from the resolved public IP.
Resolution, proxy trust and production settings are unchanged. No external IP
discovery was added: a server-side lookup would report that server's outbound
egress, which can differ from the visitor's through NAT, VPNs or proxies, and
must not become an audit IP.

Changes for this diagnostic follow-up: `backend/app/middleware/client_ip.py`
(diagnostics only), `backend/tests/test_client_ip.py`, and this document.
All 65 existing IP tests passed after the diagnostic assertions were updated;
compilation and whitespace checks also passed. No resolver logic was changed.

## Exact production verification procedure

Do not apply trust settings until the real VPS path is inspected. These steps
are instructions, not actions performed against production during local diagnosis.

1. On the VPS, inspect the host/container ingress and port exposure locally:

   ```bash
   cd /opt/apps/moneda/calculator
   docker compose ps
   sudo ss -ltnp
   sudo nginx -T
   docker compose exec -T frontend nginx -T
   ```

   Identify the HTTPS server block, its upstream, whether another proxy is
   traversed, and which hop appends/overwrites each forwarding header. Inspect
   firewall restrictions on backend port 5005. Do not share entire environment
   or configuration dumps, which may contain unrelated sensitive values.

2. In the production HTTPS browser session as Superadmin, run this same-origin
   read-only request in developer tools:

   ```javascript
   const inspectIp = async (headers = {}) => {
     const response = await fetch('/api/v1/admin/device-ip-diagnostics', {
       credentials: 'same-origin', cache: 'no-store', headers
     });
     if (!response.ok) throw new Error(`Diagnostic HTTP ${response.status}`);
     return (await response.json()).data;
   };
   console.log(await inspectIp());
   ```

   Record socket peer, header presence, forwarded chain, source and hop count.
   Use the actual observed container/network peer to determine the allowlist,
   not a guessed private subnet.

3. Configure only the inspected proxy addresses and measured per-header counts:
   `TRUSTED_PROXY_IPS`, `TRUSTED_PROXY_HOPS`, and separately
   `TRUSTED_PROXY_PROTO_HOPS`. Leave X-Real-IP fallback disabled unless the
   single inspected proxy overwrites it and omits X-Forwarded-For. Leave
   `CLOUDFLARE_PROXY_IPS` empty unless Cloudflare is verified in the path.
   Maintain production HTTPS/secure cookies. Reload the backend with the
   deployment's normal procedure, then repeat step 2.

4. From the visitor's workstation, determine its public egress on the same
   connection/VPN, if needed, using a diagnostic discovery service:

   ```powershell
   curl.exe -4 https://api.ipify.org
   # On an IPv6-enabled connection, test that family separately:
   curl.exe -6 https://api6.ipify.org
   ```

   Do not run these on the VPS to infer the visitor's IP. Compare the matching
   address family with the server's verified result; destination-specific VPN
   routing can cause different egress addresses. Discovery results remain
   diagnostic-only and are never submitted as login evidence.

5. Verify spoof protection in that same authenticated browser:

   ```javascript
   console.log(await inspectIp({
     'X-Forwarded-For': '8.8.8.8',
     'X-Real-IP': '1.1.1.1',
     'CF-Connecting-IP': '9.9.9.9'
   }));
   ```

   The public IP must remain the real connection's verified address, never
   these synthetic values. Missing/malformed trusted chains must fail closed.

6. Perform a normal consented external login with an authorized test account,
   first on a new device, then on its approved device. Match the **same login
   event ID and timestamp** across `login_events.ip_address`, device history,
   the current device snapshot (`current_login_ip`), admin history and the
   canonical login email. Check `client_ip_diagnostic` shows the expected
   source, trusted peer and successful storage. Repeat on another external
   network and IPv6 where available. Earlier event snapshots must remain intact.
   These real logins generate their normal security notifications.

References for these steps: [Werkzeug's per-header proxy trust requirements](https://werkzeug.palletsprojects.com/en/stable/middleware/proxy_fix/)
and [ipify's documented IPv4/IPv6 diagnostic endpoints](https://www.ipify.org/).

## Configuration

- `TRUSTED_PROXY_IPS`: comma-separated immediate and intermediate proxy IPs or
  CIDRs under operator control. Prefer exact addresses. All-address ranges are
  rejected. Do not trust arbitrary private networks merely because they are private.
- `TRUSTED_PROXY_HOPS`: number of trusted X-Forwarded-For entries, counted from
  the right. Default `0` disables forwarded-address trust. Enabling it without
  an explicit proxy allowlist fails startup.
- `TRUSTED_PROXY_USE_X_REAL_IP`: default `false`. Enable only if one verified
  proxy overwrites X-Real-IP and omits X-Forwarded-For. It is never used to
  override a malformed or conflicting X-Forwarded-For header.
- `CLOUDFLARE_PROXY_IPS`: optional explicit Cloudflare edge CIDRs, empty by
  default. Values must be within the published Cloudflare ranges checked on
  2026-11-27. Include the Cloudflare hop in `TRUSTED_PROXY_HOPS`. The header is
  accepted only when the socket peer or verified proxy suffix proves a
  Cloudflare edge was traversed. An arbitrary `CF-Connecting-IP` is ignored.
  A malformed CF header on an established Cloudflare path fails closed.

Example counts after verifying the actual ingress: direct Nginx to Flask uses
one forwarded-address hop; host Nginx to container Nginx to Flask uses two.
Cloudflare to Nginx to Flask also uses two, with Nginx appending the observed
Cloudflare edge to X-Forwarded-For and preserving CF-Connecting-IP. These are
examples, not settings verified for the current production VPS. Do not enable
Cloudflare trust unless Cloudflare is actually in the path. Review its official
IPv4/IPv6 lists when ingress changes; the application never downloads trust
configuration dynamically during login.

For a verified single Nginx proxy, use `TRUSTED_PROXY_HOPS=1` and allowlist the
actual socket peer seen by Flask. If HTTPS Nginx forwards through another Nginx
container, inspect both configurations and the header chain before choosing the
count. Intermediate entries in the trusted suffix must also match the allowlist.
Do not simply count the processes or choose the leftmost public address.

Nginx must append the observed peer or overwrite forwarding headers at the
public edge. The checked-in `docker/nginx.conf` already sets:

```nginx
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Real-IP $remote_addr;
```

Restrict direct access to the Flask upstream using the VPS firewall/bindings.
The repository Compose file publishes backend port 5005; production must verify
that this port is inaccessible externally, or restrict it at the host. Requests
from peers outside the allowlist cannot supply trusted forwarding headers.

Werkzeug ProxyFix normalizes only the verified forwarding suffix. Host, port
and prefix rewriting are disabled. HTTPS scheme trust has a separate measured
`TRUSTED_PROXY_PROTO_HOPS` setting, disabled by default and applied only to
allowlisted peers. The application rejects
malformed, scoped, private, loopback, reserved, multicast, and known proxy
addresses as public client IPs. IPv4-mapped IPv6 is normalized to IPv4.

## Verify the live ingress

1. Inspect the actual production Nginx/Caddy config, container network addresses,
   and firewall rules. Do not print environment files or credentials.
2. As an authenticated Superadmin, request
   `/api/v1/admin/device-ip-diagnostics` through the production HTTPS URL. This
   read-only endpoint returns numeric socket peer, forwarding chain, normalized
   public IP, trust status, and configured count. It returns no cookies or
   credentials, adds `Cache-Control: no-store`, and includes the selected source
   (`remote_addr`, `X-Forwarded-For`, `X-Real-IP`, `CF-Connecting-IP`, or unavailable).
3. Compare the response with the known external connection address. Repeat with
   a deliberately forged X-Forwarded-For prefix: it must not change the selected
   address. Verify IPv6 separately where the VPS ingress supports it.
4. Set the measured proxy count and allowlist in the VPS backend environment,
   restart the backend, and repeat the checks. Do not change geolocation settings
   to compensate for missing client IPs.
5. Perform a new real login and a repeat login from another external connection.
   Check the device, approval (if required), audit history, admin device history,
   and canonical login email all show the corresponding event's address. Use
   an account authorized for the test; login generates its normal security email.

These steps require access to the production VPS and an external login. Local
Flask tests do not establish the live proxy count or prove production MongoDB
and email delivery.

## Persistence and history

New events use `ip_address` in `login_events`, `devices.device_history`,
`login_approvals`, `notifications`, and `audit_logs` (including login metadata).
`devices.public_ip`, `devices.last_ip`, and `audit_logs.ip` remain compatibility
aliases. A successful resolution updates all device aliases; a missing IP never
overwrites their last valid values. `devices.current_login_ip` is the explicit
latest-login snapshot (including null when unavailable), used consistently by
session access, the admin API and email. `last_activity_ip` updates only with a
valid public address during login or an activity touch; it does not rewrite a
login's snapshot. Raw addresses are not added to the browser session cookie.
Historical entries retain their own snapshots. No migration or historical
backfill is performed. Old unavailable events remain unavailable, and a new
unavailable event never inherits an old IP. Detailed device history exposes IPs
only in the existing privileged view.

Authenticated login writes emit structured `client_ip_diagnostic` records for
the login event and device: numeric raw socket peer, trusted-proxy boolean,
selected source, resolved public IP, configured hop count and storage success.
Failure reasons distinguish non-public peers, untrusted forwarding peers and
invalid/missing trusted chains. No credential, token, raw header or GPS value is
included. These logs contain personal network data and should follow the
existing access and retention policy.

## Current verification boundary

The local checkout's `.env` contains no proxy-trust settings; defaults therefore
disable forwarded-IP trust unless its launch environment overrides them. A
loopback connection cannot reveal the browser's Internet egress address.
Displaying Unavailable for such a login is correct; the server's own external
IP must not be substituted. On 2026-11-27, read-only HEAD checks returned 200 for
localhost:3005/login and the production HTTPS login page. The production response
identified host Nginx, but it does not establish the upstream proxy chain or
backend configuration. No VPS configuration or real MongoDB records were changed,
and no real login email was sent during this verification.

Changed for this follow-up: `.env.example`, `backend/app/config.py`,
`backend/app/middleware/client_ip.py`, `backend/app/auth/login_location.py`,
`backend/app/devices/service.py`, `backend/tests/test_client_ip.py`, and this
document. Existing frontend rendering already consumes the canonical API IP;
no frontend change is needed.

Validation: the combined IP/authentication/device/GPS/email-queue regression run
passed 153 tests. The expanded resolver/integration suite subsequently passed
64 tests, and its additional device-activity test passed separately (65 IP tests
in total). A separate authentication API and user-deletion selection passed 18
tests with 82 deselected. `git diff --check` passed. These tests use isolated
memory storage, synthetic GPS and recording email providers; the HTTPS case is
a simulated trusted ingress, not a real production authentication. The full
backend suite was not rerun. Production proxy configuration, Mongo persistence,
real email and rendered Device Management still require an external login and
VPS access. No frontend files were modified by this follow-up.

Geolocation remains approximate and independent of IP capture. Existing
`IP_GEO_PROVIDER`, `IP_GEO_DATABASE_PATH`, `IP_GEO_API_KEY`, and
`IP_GEO_CACHE_SECONDS` settings are supported. IPinfo uses a bounded timeout;
MaxMind uses the configured local database. Provider failures and unavailable
results are cached, and failures cannot block authentication or remove the IP.
Location source, lookup timestamp, city, state, country and approximate label
are stored alongside the device. Credentials remain backend-only.

References: [Werkzeug ProxyFix](https://werkzeug.palletsprojects.com/en/stable/middleware/proxy_fix/)
and [Flask proxy deployment](https://flask.palletsprojects.com/en/stable/deploying/proxy_fix/).
Cloudflare references: [headers](https://developers.cloudflare.com/fundamentals/reference/http-headers/),
[IPv4 ranges](https://www.cloudflare.com/ips-v4/),
[IPv6 ranges](https://www.cloudflare.com/ips-v6/).
