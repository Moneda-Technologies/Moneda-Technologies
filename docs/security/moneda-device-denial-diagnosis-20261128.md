# Device denial incident — 28 November 2026

Status: exact production denial path verified read-only; local fix and focused regression validation complete. No production mutation, login attempt, email send, deployment, commit or push was performed. Work is on `main`, starting from `5ce4bb7` (`Admin Fix`).

## Verified affected account and device

The user supplied the decision notification for Athul at **10:33:13 UTC / 16:03:13 IST**. Runtime configuration was obtained through read-only Docker metadata inspection over existing SSH access, with credential values retained only in process memory and never printed or saved. Direct PyMongo queries used explicit projections against the verified external runtime namespace, without creating the Flask app, initializing indexes, seeding or running migrations. The workstation `.env` points to a different cluster and was deliberately not used for this production diagnosis.

| Field | Verified observation |
|---|---|
| Account | Athul; username `Admin22` |
| User ID | `dc80fea3-c83b-45b5-acdf-179cc4a92b9d` |
| Canonical role / active state | `manager_sales_admin`, active |
| Effective device policy | `approved_devices_only`; username text does not imply Admin authority |
| Affected device | Chrome on Windows; public reference `DVC-CAB1165D` |
| Device record ID | `0a7e8510-b909-4cd1-8dbb-03dcaf75cbf1` |
| Registered / last login | 28 November, 10:33:09.567 UTC |
| Current decision | `device_status=denied`, `approval_state=declined` |
| Decision timestamp | 10:33:13.042 UTC |
| Recorded reason | `Declined from the Moneda approval link.` |
| Decision actor | `email_approval`; authenticated deciding user ID absent |
| Revocation | No revocation timestamp/reason observed for this record |
| Latest login event | `a7fa94bb-3710-4265-997e-18e7c6380658`; registered pending, decision result denied |
| Association | Device and latest event both belong to the affected user; event references this device ID |
| Fingerprint comparison | Reported fingerprint starts `4b04fd53`; exact in-memory comparison matched three device records |

No credential, cookie, OTP, token hash, approval bearer link or GPS coordinates are included here. Fingerprints are browser-reported signals, not hardware identity or authentication credentials.

### Trusted Devices comparison

Six records were found for this account:

| Device reference | Status | Registration | Fingerprint relation |
|---|---|---|---|
| `DVC-CAB1165D` | denied | 28 November 10:33:09 UTC | Matches current report |
| `DVC-C2667376` | denied | 28 November 10:32:09 UTC | Matches current report |
| `DVC-31E99359` | approved | 27 November 12:13:37 UTC | Matches current report |
| `DVC-362BE6F8` | approved | 10 September | No recorded fingerprint |
| `DVC-AA33FBB2` | approved | 18 September | No recorded fingerprint; legacy approval-state metadata still pending |
| `DVC-E728AE99` | approved | 10 September | No recorded fingerprint |

Each record has a different credential hash; there were **no duplicate account+credential records** in this projection. The three matching fingerprints do not constitute one interchangeable trusted credential. Device lookup authenticates an opaque HttpOnly cookie scoped by `user_id + token_hash`, not fingerprint. Reusing an older approval based solely on a fingerprint would weaken security. Why the original approved credential was unavailable to the new login cannot be established from database metadata alone.

The 10:32 record was also denied by `email_approval` with the same default reason, then logged `DEVICE_CREDENTIAL_REJECTED` during the 10:33 attempt. The old code rotated the denied cookie into a fresh credential and registered the affected 10:33 record. Both denials and all earlier history were left intact during diagnosis.

## Exact cause and request timeline

Read-only frontend container log inspection was performed on-host for the bounded incident window. Only a bounded, sanitized summary was emitted; bearer paths and raw logs were not saved. Client attribution is not relied on for the conclusion.

| UTC | Evidence |
|---|---|
| 10:32:09.617 | New pending employee device registered |
| 10:32:15.190 | Device declined; matching frontend GET `action=deny` completed with HTTP 200 at 10:32:15.854 |
| 10:33:09.567 | Next login rotated the rejected credential and created a new pending record |
| 10:33:13.042 | New device declined; matching frontend GET `action=deny` completed with HTTP 200 at 10:33:13.821 |
| 10:33:20.246 | GET `action=approve` completed with HTTP 409 because the request had already been declined |

`devices/routes.py:device_approval` accepted `?action=deny` on **GET** and invoked `_decision`. `_decision` supplied the default decline reason, consumed the pending approval and changed the device from pending to denied. `device_access_status` then read that current denied record; `api/system.py:me` returned `application_access=false`; `main.ts` displayed `devicePendingPage`, whose polling rendered the quoted denied messages. Protected APIs also reject this device through `middleware/access.py` → `enforce_device_access`.

The exact state transition and GET method are confirmed. **Whether a person, mail-security scanner or another client initiated those GETs is unverified.** The defect permits a mere link visit/prefetch to decide access; no evidence supports describing the role-policy service as automatically rejecting devices.

The Superadmin authorization commit changes administrative user mutations, not device role resolution, registration, fingerprint logic or approval decisions. The affected canonical role is Manager/Sales Admin and should remain in employee approval scope. No user-role change event appeared in the bounded incident-window audit query. No role was changed as a workaround.

## Complete flow and local correction

1. Password authentication verifies the active account and password hash; explicit Email OTP is an existing Superadmin-only alternative. Both converge at `_establish_session` after fresh GPS consent/evidence validation.
2. Browser fingerprint comes from bundled FingerprintJS OSS and is recorded with login evidence. It is not an approval key.
3. Session binds the authenticated user to a user-scoped opaque device credential. Registration uses atomic upsert for that exact credential; a losing registration reuses the winner's state. Ambiguous duplicate credentials fail closed with a review message.
4. New Admin/Superadmin devices retain approval exemption; new employee/manager devices remain pending. Existing explicit denied/revoked records remain blocked across re-login, including privileged roles. No blocked credential is silently rotated into an automatically approved record.
5. Email links now open a **read-only review page**. Only explicit POST confirmation can approve/decline. Both public endpoint aliases follow the same rule. Existing one-time token, expiry, account binding and first-decision protections remain.
6. Expired approval lookup no longer writes `denied` to a pending device. Expiry means a fresh approval request is needed; it is not an administrator's rejection.
7. Device access reads the current user-bound record; stale `session.device_status=approved` cannot authorize a missing/foreign device. Explicit denials/revocations take precedence over ordinary approval exemptions.
8. Login history, reported fingerprint, verified IP and consented GPS event capture continue. The UI shows one actionable explanation and a recorded decision reason; its secondary line shows refresh state rather than repeating the denial.

No existing records were merged, deleted, reinstated or approved. The earlier approved device was not assigned to a different credential. This does not claim physical-device identity enforcement if a browser loses cookies or reports a different fingerprint.

## Validation and production recovery boundary

Tests use synthetic accounts/evidence, MemoryStore, recording providers, temporary files and denied real outbound sockets. No real notification or OTP is sent by tests.

| Validation | Result |
|---|---|
| New device-denial/identity regression suite | 47 passed |
| Existing device suite | 21 passed; one test updated to require POST after the email review visit |
| Login location/consent | 36 passed |
| HTTPS/login transport | 8 passed |
| Trusted proxy/IP capture | 68 passed |
| Authentication datetime/OTP | 7 passed |
| Prior Superadmin account-policy suite | 91 passed |
| Security email outbox | 7 passed |
| Total focused backend | **285 passed, zero failed**, 159.31 seconds |
| Frontend device-view and location logic | **27 passed, zero failed** (six new view cases plus 21 existing location cases) |
| TypeScript | `npx tsc --noEmit` passed |

The tests cover approved Admin/Superadmin devices, new employee pending, approved employee, explicit denied/revoked devices, repeated login, browser fingerprint/metadata changes, identical fingerprints under separate credentials, duplicate credentials, first-registration races, foreign device/session associations, password login and Email OTP. Existing Email OTP is Superadmin-only; Admin/employee OTP rejection is explicitly tested and not relaxed. GET/HEAD visits to both actions and both API aliases leave all device/approval/audit/notification records unchanged. Explicit POST approval/denial and first-decision protections remain tested. Reported GPS and IP events are retained even on blocked reauthentication.

These checks do not establish real Mongo replica-set concurrency, rendered browser UX or a successful production login. The entire backend suite was not rerun in this task; its earlier 25 baseline failures are neither repaired nor claimed resolved.

### Local changed files

- `backend/app/auth/routes.py`: duplicate-credential conflict handling; accurate login comments.
- `backend/app/devices/routes.py`: read-only link review/expiry, explicit POST decisions and account association validation.
- `backend/app/devices/service.py`: preserved explicit decisions, centralized access status, bound credential lookup/upsert/race handling, reason projection and approval-email instructions.
- `backend/tests/test_devices.py`: update the email decision test to exercise explicit POST.
- `backend/tests/test_device_denial_regression.py`: 47 new regression cases.
- `frontend/src/pages/device-pending.ts`: one clear explanation, reason and refresh feedback.
- `frontend/src/types/domain.ts`: optional safe device-reason fields.
- `frontend/src/utils/device-access-view.ts`: shared pure view-state mapping.
- `frontend/tests/device-access-view.test.mjs`: six view-state cases.
- `docs/security/moneda-device-denial-diagnosis-20261128.md`: this sanitized report.

The current production device remains denied. The local fix prevents future passive link visits from recording decisions **after an approved deployment**, but does not retroactively undo a recorded rejection. A real authorized Superadmin must review this record and, if appropriate, use explicit reinstate → approve actions. That production mutation and deployment require separate authorization. Do not change this user's role to bypass approval, bulk-approve devices, or restore trust from fingerprint matching.

**Production is not declared fixed.** No new production login has been performed or verified, and no production code was changed in this task.
