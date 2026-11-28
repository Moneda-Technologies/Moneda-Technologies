# Phase A, Task 1 — Superadmin account authority

28 November 2026. Current branch: `main`. Base commit: `cbda3ebf8614c495ac7753d396cd0a2bdcd24c7d`. Local implementation only; no commit, push, deployment, VPS access or production MongoDB access. The initial feature-branch workflow was corrected: all implementation files are preserved in the existing `main` working tree, and the unused local `fix/superadmin-role-boundary` reference was removed after confirming it contained no commits beyond `main`. No history was rewritten.

## Root cause and independent traces

`PATCH /api/v1/admin/users/<user_id>` and its compatibility alias `PATCH /api/admin/users/<user_id>` were guarded by `users.update`. Seeded Admin has that capability. The handler accepted `role_id`, checked that the role existed, and allowed Admin hierarchy edits without rejecting Superadmin promotion or an existing Superadmin target.

Frontend trace: `frontend/src/pages/management.ts` submits edits through `adminApi.updateUser`; `frontend/src/api/index.ts` sends PATCH to the administrative user endpoint. `/admin/user-role-options` hides the Superadmin role for non-Superadmins, and profile controls present role/permissions as protected. These are presentation restrictions. No frontend restriction is used as the fix, and frontend files were not changed.

Backend trace: `permission_required` reloads the active database user and role permissions. The new `admin/user_policy.py` additionally enforces actor/target/transition rules, and its save service reloads database authority inside the mutation transaction. A forged/stale `session.role_id`, direct HTTP request, or direct save-service call cannot replace canonical database authority.

## Authorization rules

| Operation | Enforced rule |
|---|---|
| Create an account, including Superadmin | Existing invitation permission check plus active canonical Superadmin; single-object payload; no bulk/Mongo authority fields |
| Promote any account to Superadmin | Active canonical Superadmin only |
| Administratively edit any existing Superadmin | Active canonical Superadmin only, including name/status/role/assignment changes |
| Demote/deactivate Superadmin | Above rule plus existing self-protection and last-active-authority checks |
| Ordinary Admin editing ordinary accounts | Existing `users.update`, hierarchy and assignment policies retained; ordinary role changes remain allowed |
| Edit global role permissions | Existing canonical `superadmin_required` role endpoints retained; permission fields cannot be injected through user-update service |
| Bulk user-role updates | No bulk endpoint introduced; unsupported paths/methods stay rejected; arrays, bulk envelopes, update operators and dotted authority fields are rejected |
| Bulk device revocation targeting Superadmin | Central protected-target check added before any device write |
| Delete through service directly | Reloaded active Superadmin actor required inside the existing deletion transaction |
| Self-service profile/public signup | Existing profile allowlist and signup's fixed `user` role retained; crafted role/permission inputs cannot grant authority |

Other account mutation paths were reviewed: password changes, profile-asset administration, WorkDrive resync and individual incentive configuration already require Superadmin authority. Individual trusted-device mutations already check canonical Superadmin; revoke-all needed the additional protected-target check. Global role create/update/delete already use `superadmin_required`. Existing protected system-role naming/deletion rules are unchanged.

`backend/manage.py create-superadmin` is a local operator provisioning command, not an HTTP route. It remains an explicit trusted administrative bootstrap capability; CLI/host access policy is outside this task. Startup seed/migration role definitions were not changed.

## Persistence and audit behavior

The update policy runs before customer-assignment writes. Assignments are validated/planned before the authorized save and are applied afterward, so rejected role changes do not partially alter assignments. The save service reloads actor/role/target, rejects stale target roles, and applies only supported single-user fields.

User save and successful role-change audit commit together: MemoryStore lock/snapshot rollback for tests; MongoDB session transaction with no nontransactional fallback. An actor-side `last_user_management_at` write makes simultaneous actor demotion/deactivation conflict with a transaction using its old authority. This metadata does not change credentials or session configuration. Existing account deletion now checks its actor inside the same transaction, preserving its history/cleanup rules.

Successful account role transitions emit `user.role_changed` with database-derived actor, target, old role, new role and UTC timestamp. Account creation emits old role null/new assigned role and retains the existing invitation audit. No password, hash, cookie or token is included. Rejected attacks do not create a success audit or mutate target/assignment/role/device records.

Financial/history data, role definitions, existing sessions, ordinary account permissions and authentication configuration are not migrated or reset. Account/customer/incentive follow-up writes outside the user-save transaction retain their existing business behavior; this is not a general transactional rewrite of account-management workflows.

## Changed files

1. `backend/app/admin/user_policy.py` — centralized policy, strict authority payload checks, database-authorized save and role audit event.
2. `backend/app/admin/routes.py` — wire the policy into creation/update/revoke-all; defer assignment writes until authorized save; creation audit metadata.
3. `backend/app/admin/user_deletion.py` — enforce Superadmin authority for direct service callers inside deletion transaction.
4. `backend/tests/test_superadmin_account_policy.py` — API and service regression cases.
5. `docs/audit/moneda-phase-a-task-1-completion.md` — this report.

Pre-existing untracked audit/security/output artifacts were preserved and are not part of the application changes. No application files were deleted or renamed.

## Validation

Validation uses dotenv-disabled synthetic configuration, MemoryStore/recording providers, temporary upload/PDF directories and blocked real outbound socket connections. No production/provider connection is needed.

Test coverage includes both API prefixes; promotion/demotion/rename/deactivation attempts; mixed role/assignment payloads; session-role spoofing; arrays/bulk/operator/dotted/nested/permission payloads; alternate methods/paths; role definitions; creation, password, deletion, profile and device endpoints; anonymous requests; authorized promotion/demotion/creation with attributed audit; ordinary Admin edits; unchanged sessions/role definitions; direct save/deletion services; stale/inactive authority; concurrent in-memory cross-demotion; audit rollback; Mongo transaction protocol/session propagation; signup role injection.

| Check | Result |
|---|---|
| New API/service security suite | **91 passed**, zero failed, in both the full-suite and final focused runs |
| Final focused policy/access/deletion/audit-pagination regression | **100 passed**, zero failed, 51.69 seconds; includes final audit timestamp/resource-field checks |
| Full backend regression | **546 passed, 25 failed**, 571 total, 257.65 seconds |
| Comparison with audit baseline (455 passed / 25 failed) | Exactly the same 25 failed test IDs; **zero new failures**, zero resolved baseline failures; 91 additional passing security cases |
| Python AST syntax and whitespace checks | Passed for changed/new Python files; `git diff --check` passed |

The 25 pre-existing failures are 20 in `backend/tests/test_api.py`, four in `test_crm_company_wide.py`, and one in `test_user_invitation.py`. The exact test IDs match [the audit test matrix, Appendix B](moneda-feature-test-matrix.md#appendix-b--exact-current-failed-test-ids). The invitation failure still references retired `customer-demo-1`; other existing failures include numbering/catalogue, permission/flow and archive expectations. None was fixed, skipped or reclassified as flaky in this task. A passing security regression is not a claim that the full backend suite is green.

Protocol mocks do not prove real MongoDB transaction/isolation behavior, and the in-memory concurrency check is not a deployed cross-worker test. Actual replica-set validation remains unperformed under this local-only task. Mongo user updates now require transactions, matching the existing permanent-deletion requirement; a non-transactional deployment will fail closed rather than silently bypass the policy/audit commit. Customer/incentive follow-up operations outside that transaction are not newly claimed atomic.

## Outcome

Admin privilege escalation is blocked in the tested API aliases, crafted/bulk/alternate paths and direct services. Authorized Superadmin transitions succeed and are attributed in audit records; ordinary Admin edits remain supported. No existing production accounts/sessions or role definitions were changed. Implementation stops here pending approval; no deployment or production verification has occurred.

## Main-only workflow correction verification

The existing `main` checkout contains the four implementation/test files and this completion report, all uncommitted. `main` and the unused feature-branch reference had the same base commit, with no feature-only commits; no cherry-pick, merge, reset or history rewrite was needed. The unused local branch reference was safely deleted, leaving `main` as the only local branch.

Re-ran the same focused suites on `main`: **100 passed, zero failed in 66.64 seconds** (91 account-policy, two access-management, four user-deletion and three audit-pagination cases). Tests used synthetic configuration, MemoryStore, temporary assets and blocked outbound sockets. Fingerprints confirmed that all 43 other existing changed/untracked files remained byte-for-byte unchanged; only this report was updated. Staging remains empty, HEAD remains `cbda3ebf8614c495ac7753d396cd0a2bdcd24c7d`, and no commit, push, deployment or production access occurred.
