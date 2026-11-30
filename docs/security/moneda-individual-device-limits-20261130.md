# Individually configured device limits

Date: 2026-11-30. Implemented locally on `main` on top of the existing
uncommitted device/session redesign. No production database, VPS, deployment,
commit or push was used.

This supersedes role-derived limits and global role defaults described in the
[previous redesign report](moneda-device-session-redesign-20261130.md). Approval
exemptions, mandatory GPS, trusted IP capture, credential identity, session
revocation and device history are preserved.

## Stored policy and enforcement

`users.device_limit` is an integer from 1 through 5 and is authoritative for
every role. `effective_limit()` reads that value and rejects a missing/invalid
value; it does not select a value from the user's role or global settings.

Activation, approval, replacement, concurrent-login handling, active-device
counts and policy responses all use the same stored value. Role changes retain
it. An ordinary Admin can have five devices, or a Superadmin one device, when
another authorized Superadmin configures that account accordingly.

The existing `POST /api/v1/device-management/policy` endpoint changes an
individual policy using `user_id` and `device_limit`. The older single-user
`limit` request key remains a compatibility alias. Role-default updates are
rejected. Values in login/approval payloads never configure the account limit.

Only a current, active Superadmin can configure another account. The acting
Superadmin cannot change their own limit. Ordinary Admin permissions do not
grant access to this operation. Existing session, device-access, Origin and
CSRF checks precede the operation; authority is rechecked inside its transaction.
Inactive target accounts can be configured before reactivation.

## Atomic changes and confirmation

Activation and policy changes write the same user record within the existing
transaction architecture. Mongo write conflicts retry with the latest policy;
there is no nontransactional fallback. Independent users no longer contend on
a shared role-default setting during activation.

Increasing a limit makes the additional slots immediately available. Decreasing
below the current active-session count requires `confirmed: true`; an unconfirmed
request rolls back without changing the limit or ending any session. Confirmation
is revalidated against current sessions in the transaction, including concurrent
activation after a UI preview.

After confirmation, reconciliation retains the newest activated/approved active
sessions and ends only excess older sessions. Device records and history are
retained. Revoked cookies fail on their next protected request through the
existing shared session ledger.

`DEVICE_LIMIT_CHANGED` records the administrator, target, old limit, new limit,
timestamp and exact `affected_session_ids`. Existing per-session termination
audits and user notifications remain, and the limit-change notification states
how many older sessions were ended.

## Initialization and safe migration

Missing individual values are initialized once:

- Preserve an existing valid `device_limit` exactly.
- Otherwise preserve a valid legacy individual `concurrent_device_limit`.
- Otherwise initialize an existing Superadmin to 2 and other roles to 1.

These are initialization defaults only. Subsequent startup, migration and role
changes do not recompute a stored limit. Old global role-default settings remain
historical data and are not read by enforcement. New signup, invitation and CLI
provisioning paths store an initial individual value. An old account edited
before backfill receives its initial value using its pre-change role.

The missing-value backfill is idempotent and runs after the existing application
bootstrap. Registration also initializes a missing value under the account lock.
For an explicitly selected database it can be previewed/applied independently:

```powershell
python backend/manage.py migrate-device-limits
python backend/manage.py migrate-device-limits --apply
```

The preview reports missing values without writing them. The explicit command
avoids the app factory and unrelated business migrations. The apply path fills
only missing user fields and records initialization; it does not delete device
or session history. No real database migration was executed during this work.
Existing customized values are never overwritten by this backfill.

## Users page

Every row displays its active-device counter and a compact 1–5 selector.
Authorized Superadmins can edit another user's selector. The current account's
selector and selectors viewed by ordinary Admins are disabled. A decrease that
would end sessions asks for confirmation; cancellation sends no mutation.

The device workspace's Policy tab now configures the selected account only.
Its global role-default controls have been removed. Users-table links open the
correct selected account in the device workspace.

The following previews use mocked records and reserved `.invalid` email domains;
they are not production screenshots:

![Updated Users page with individual limits](previews/individual-device-limits-users-desktop.png)

[Phone preview](previews/individual-device-limits-users-mobile.png). The table
scrolls horizontally on phones, with readable compact rows.

## Validation

Final results:

| Check | Result |
| --- | --- |
| Combined backend device/authentication/security regressions | 407 passed, 0 failed; 71 unrelated API cases deselected; 299.20 seconds |
| New individual-policy cases | 31, included in the combined run |
| Existing frontend GPS/denial checks | 27 passed, 0 failed |
| Mocked rendered browser scenarios | Desktop 1440px and phone 390px passed, including Users-table editing and confirmation |
| TypeScript and production build | Passed |
| Python syntax and Git whitespace checks | Passed |

No pre-existing failures were found in the selected regressions. The entire
backend business suite was not run, and earlier unrelated full-suite failures
are not claimed fixed. One initial test fixture lacked a Manager role document;
the fixture was corrected before the passing combined run.

Tests use MemoryStore, synthetic credentials/location, isolated temporary
directories and disabled outbound sockets. Browser checks intercept every API
request and block nonlocal requests.

New tests cover all five limits for Superadmin, Admin, user, manager and Sales
Admin roles; different limits within one role; role changes; increases; confirmed
and cancelled decreases; audit attribution and affected sessions; migration
idempotency and customization preservation; inactive accounts; unauthorized/self
changes; ignored frontend login/approval limits; and concurrent activation.

Browser checks cover Users-table selector values, saving an increase, cancelling
a decrease, confirming a decrease with CSRF, disabled own/Admin controls and the
existing desktop/mobile device workspace flow. Existing GPS/denial frontend
checks and TypeScript/build are included.

Real MongoDB multi-process concurrency and production browser login remain
unverified. The existing transaction-capable MongoDB release prerequisite still
applies. The full unrelated business test suite was not run.

Final Git state: `main`, HEAD `5bfece9`, empty index. All previous device-session
work remains present alongside these changes. No commit or push was performed.

## Files changed for this request

| Files | Change |
| --- | --- |
| `backend/app/devices/lifecycle.py` | Stored individual authority, one-time initialization and affected-session reporting |
| `backend/app/devices/management.py` | Individual policy API, transactional confirmation/audit and workspace payload |
| `backend/app/devices/migration.py` | Idempotent missing-value backfill |
| `backend/app/__init__.py` | Startup initialization |
| `backend/app/admin/routes.py` | Users counters and new-account initial value |
| `backend/app/admin/user_policy.py` | Preserve policy across role changes and reconcile reactivation |
| `backend/app/auth/routes.py` | Signup initial value |
| `backend/manage.py` | Isolated migration command and provisioning initial value |
| `backend/tests/test_individual_device_limits.py` | New individual-limit regressions |
| `backend/tests/test_device_lifecycle.py` | Replace obsolete role-default expectations |
| `frontend/src/pages/management.ts` | Users-table selector, confirmation and selected-user link |
| `frontend/src/pages/devices.ts` | Individual Policy tab |
| `frontend/src/styles/pages.css` | Readable Users-table columns on phones |
| `frontend/tests/device-workspace.browser.mjs` | Users-table browser checks and previews |
| `docs/security/moneda-device-session-redesign-20261130.md` | Pointer to the superseding policy |
| `docs/security/moneda-individual-device-limits-20261130.md` | This report |
| `docs/security/previews/individual-device-limits-users-desktop.png` | Mock desktop preview |
| `docs/security/previews/individual-device-limits-users-mobile.png` | Mock phone preview |
