# Moneda feature and quality matrix

28 November 2026; checkout `cbda3ebf8614c495ac7753d396cd0a2bdcd24c7d`. Existing test presence is not complete coverage, and MemoryStore/provider mocks do not prove Mongo transactions/indexes, provider acceptance, deployed proxy behavior or browser rendering. [Roadmap IDs](moneda-improvement-roadmap.md) identify implementation dependencies.

## Validation performed

| Check | Result | Boundary |
|---|---|---|
| TypeScript `npx tsc --noEmit` | Passed, exit 0 | Type consistency; not a Vite production build or browser test |
| `npm run test:login-location` | 21 passed, 0 failed | Node tests of consent/GPS/fingerprint/permission logic; not native browser permissions |
| Existing backend pytest suite | **455 passed, 25 failed, 480 total**, 312.66s, exit 1 | Isolated harness described below; full suite is not green |
| Synthetic Admin role escalation reproduction | HTTP 200 and saved target `superadmin` | In-memory TestConfig app, synthetic Admin/target, direct user PATCH; confirms missing API policy |
| Repository/source inventory | 226 blueprint route declarations; route aliases inventoried | Static parse, not all live endpoints exercised |
| Source contrast calculation | White on brand red `#e13732`: ~4.38:1 | CSS math, not rendered screenshot measurement |

Backend harness: disabled `dotenv.load_dotenv` before importing app; removed provider/database credential environment values; supplied synthetic signing/encryption values and memory rate limiter; used existing TestConfig/MemoryStore and recording email; redirected Config/TestConfig PDF/upload directories to a fresh temporary directory. Blocked real outbound socket connect/create_connection. Existing tests may monkeypatch adapters with fakes. No database connection, real email or provider refresh was authorized. Harness-created fixtures/artifacts are isolated from application source and production. Test result classification did not show an outbound-block error among the 25 recorded failure reasons.

No coverage percentage is claimed: no coverage report was generated. No npm dependency/CVE scan, production build, browser screenshot suite, Atlas consistency scan or real replica-set run occurred. The suite's synthetic ReportingClient auto-supplies fresh GPS evidence for many authentication helpers; passing those tests does not prove browser consent timing or native permission state.

## Feature coverage and acceptance criteria

Unless otherwise stated, current evidence is existing pytest tests on MemoryStore/mocked adapters. File paths below are relative to `backend/tests/`; frontend paths are explicit.

| Feature | Current test evidence | Missing/high-value tests | Acceptance criteria / roadmap |
|---|---|---|---|
| Password/session/OTP | `test_auth_datetime.py`, `test_auth_diagnostics.py`, `test_api.py` | Atomic consume/attempts across workers, copied-cookie revocation, reset epoch, idle/absolute timeout | One OTP consume; throttles consistent across workers; revoked/reset cookie denied, secrets absent; A3/A4/E2 |
| Signup/invitation | `test_user_invitation.py`, API/auth tests | Self-contained fixtures, domain/password boundary, duplicate concurrent signup, approval/reset policy distinction | Correct role/customer/manager assignment; no password/hash response; pending/failed email state recoverable; E1/E2 |
| Roles/capabilities | `test_access_management_security.py` | Confirmed Admin→other Superadmin attack; demotion/deactivation protected target; custom role/decorator equivalence | API 403 on protected transition, valid delegated fields still work, last active authority safe concurrently; A2 |
| Customer/team isolation | `test_quotation_scope.py`, `test_crm_company_wide.py`, payment tests | Full action×role×object matrix; alias conflicts; foreign-ID file/history/retry/export | Lists/detail/files/actions scoped identically under legacy and v1 routes; A5/E2 |
| Device policy | `test_devices.py`, deletion/security tests | Real multi-worker revoke/reinstate, cookies after status change, role exception and active-account invariants | Pending/revoked blocked at API; polling/online state never grants trust; Admin exception preserved; A3/E2 |
| Trusted proxy/client IP | `test_client_ip.py`, `test_login_transport_security.py` | Actual host→frontend→API ingress, wrong-hop direct traffic, cloud edge changes | Forged untrusted forwarding rejected; verified client IP/scheme captured; no broad proxy trust; A9/E4 |
| GPS/consent/fingerprint | `test_login_location.py`; `frontend/tests/login-location.test.mjs` | Browser permission prompt/denial/policy iframe/OS behavior, replay concurrency, TTL actual expiry | No GPS before explicit consent; fresh accurate evidence and policy version required; denied/unavailable honest; retention verified; A6/E2 |
| Emergency access | auth/transport tests | Disabled/default behavior, incorrect secret, rate limit, GPS/device policy and audit evidence | No unintended bypass; separately controlled recovery authority; A3/A9 |
| User permanent deletion | `test_user_deletion.py` | Replica-set rollback/session revocation; simultaneous last-authority operations; bank/file/remote retention dependency map | Credentials/access state removed atomically; history retained; no silent physical-erasure claim; A2/B3/E2 |
| Profile/email change | `test_email_change.py`, `test_version_signatures.py`, WorkDrive tests | Concurrent email ownership; file missing/corrupt; token/PII projection, security epoch | Verify destination before update; no hash/token response; history signature bytes stable; A3/A7 |
| Customers/addresses | `test_customer_profile.py`, `test_shipping_addresses.py` | Rename/code uniqueness race; archive/delete dependencies; scoped pricing/address precedence | Current data canonical, snapshot unchanged; foreign shipping ID rejected; no deleted customer with protected history; B4/B6 |
| Asset uploads/files | `test_workdrive_profile_assets.py`, signature tests | Decode bombs/malformed PDF/path traversal/oversize, private URL role matrix, missing originals | All referenced originals present/recovered or exception recorded; unauthorized access denied; actual content validated; A7/D6 |
| Catalogue/pending prices | `test_catalog_pricing_admin.py`, API tests | All families/machine/bar/options/pending-empty/error browser states; production-source drift | Pending/on-request never becomes zero; active products/config enforced server-side; C3/E2 |
| Blanket/MPack/chemical calculation | `test_pricing_engine.py`, `test_tax_engine.py`, `test_price_list_resolution.py` | Nonfinite/edge decimals, full golden commercial examples, shipping/customer override conflicts | Exact approved EUR/master/discount/tax-free/pack/sheet behavior and units; no frontend-authoritative price; B4/E2 |
| Admin pricing/import | catalogue pricing/index tests | Real file type/content vs `.xlsx` advertised accept; atomic import failure, preview/commit identity and audit | Validation report describes exact committed data; no silent partial price changes; B2/B4 |
| Cart isolation | `test_api.py` (some currently fail from retired fixtures) | Independent fixtures, concurrent updates/customer change/abort/back navigation | Separate user+customer carts, persist across selection, no cross-customer lines or lost zero discount; B5/E1 |
| Quote creation/numbering | `test_api.py`, `test_quotation_history.py` | Real unique/idempotency race, snapshot/fx/shipping correctness and preview mutation semantics | One quote per replay identity, stable customer code, exact snapshot, immutable saved EUR; B3/B4 |
| PDF generation/layout | `test_quotation_layout.py`, `test_quotation_history.py`, `test_version_signatures.py` | Rendered multi-page long text/100 lines/Unicode/logo/signature/discount/currency at printer dimensions | Valid readable A4, no overlap/truncation, totals/address/signature correct; same bytes for saved preview/download/send; E2 |
| Quote send/history/archive/restore | `test_zoho.py`, quotation/version tests | Complete role/history/restore/file matrix; uncertain provider acceptance; archive replay | Correct approved recipients and attachment version; retry cannot duplicate business entity; archived/restored state clear; B9/D2 |
| Working order conversion/edit | API, `test_business_restructure.py`, `test_order_deletion.py` | Payload-bound replay key, concurrent quote conversion/edit/unique index, stale revision conflict | One working order per quote; wrong key/payload rejected; no historical repricing; B3 |
| Final confirmation/payment gates | `test_payment_state_machine.py`, `test_payment_oc_deletion_flow.py`, business restructure | Mongo failpoint at every finalization step, multi-process finalization and PDF failure reconciliation | Advance confirmed paid/non-Advance material gate; one locked confirmation and matching incentive/source links; B3/D2 |
| Payments/proof/bank details | payment state/deletion/API tests | Real decoded proof validation independent of workflow; unauthorized bank projection; concurrent confirm/void/overpayment | Only confirmed receipts affect paid/outstanding; proof private; exact amount/reversal invariants; A7/B3 |
| Incentive config/precedence | `test_business_restructure.py`, catalogue/index/API tests | All creator/manager/customer scopes, ceiling/status precedence, disabled config blockers | Effective rate explainable; paid historical allocation unaffected by later config/role changes; B4/C3 |
| Incentive payout/credit notes | payment/deletion/business/API tests | Concurrent payout/reversal, remaining eligible credit/adjustment ceilings, paid-state locks | No double payout, no unauthorized adjustment, audit source and snapshots reconcile; B3/E2 |
| Reports/CSV/search | quotation-scope/audit/API tests | More than 10k/100k rows, full currency/status scope, CSV formulas and search leak matrix | Complete accurate totals; inert spreadsheet user text; export reconciles filtered display; A7/D1 |
| Audit/notifications | `test_audit_pagination.py`, device/login/outbox tests | Full actor/entity mutations, tamper-resistant export, retention/canary PII, duplicated notification prevention | Scoped paginated audit with safe diagnostics; synthetic failure traceable without secrets; A6/E3 |
| Zoho OAuth/mail identity | `test_zoho.py`, email/outbox tests | Real provider sandbox reconsent/refresh, dual-key migration/counts, denied aliases and all purposes/CC/BCC/Reply-To | Token never leaks; intended account/region/sender; no real send except separately explicit test; A8/B9 |
| WorkDrive archives | WorkDrive/profile/version tests | Remote object/hash verification, user+company partial success, 429/timeout/permission loss/reconciliation | Saved bytes remain authoritative; SYNCED only after required destination verification; retry idempotent; D2/D6 |
| FX fallback | pricing/API/provider-mock evidence | Multi-worker refresh, nonfinite rates, maximum-age business decision, slow provider and timestamp types | Explicit stale age/source; no made-up rate; history retains saved rate; D4 |
| Security email outbox | `test_login_email_outbox.py`: lease/retry/expiry/idempotency cases | Real cross-process claim, crash after external accept, TTL and shutdown/drain | No lost pending alert; uncertain sends reconciled; payload scrub/TTL policy; D2/E2 |
| Mongo startup/indexes | `test_mongo_startup.py`, `test_store_indexes.py` | Actual replica-set sparse/unique/null/index migration, interrupted migration, empty/duplicate data | No web-start writes after B1; explicit audited migrations preserve custom rules/rates; B1/B6 |
| WhatsApp | quotation mocks / disabled provider | Disabled-runtime UI and error consistency | No live delivery claim or accidental send; separate approved project required |
| Frontend routes/layout | TypeScript check; location logic tests | Entire routed UI with role/state/viewports, keyboard/zoom/screen reader, rapid navigation | Every UI page row verified and evidence attached; no wrong-context/stale render; C1–C4/E2 |
| Deployment/backup/rollback | Source inspection and dated assessments | CI gates, denied controller commands, actual ingress, artifact integrity, isolated full restore | Exact namespace/data/file/key identity; trusted compatible rollback, no provider sends; A10/E4 |

## Failed-test classification

The full run has **20 failures in `test_api.py`, four in `test_crm_company_wide.py`, and one in `test_user_invitation.py`**. These are current failures under this harness. They were not introduced by an application-code change in this audit (none was made), but their underlying age/root cause is not thereby proven. Do not weaken authorization, restore retired demo customers or alter pricing to satisfy a stale expectation without checking intended behavior.

| Class | Observed symptom | Interpretation and next action |
|---|---|---|
| Retired customer/fixture assumptions | Select `customer-demo-1` returns 403; lookup yields None; numbering expects `MT-MONEDA-DEMO-001` vs actual `MT-MONEDA-001` | Strong source/fixture-drift indication; replace fixture coupling with test-owned customers and approved expected numbering |
| Product/source expectations | Price previews return 404; old product/rate fixture assumptions | Identify requested SKU/catalogue and current approved canonical source before changing test/product |
| Authorization/flow expectations | Conversion/incentive/recipient validation tests reach 403 before expected 200/201/422 | Determine whether actor/customer/device scope is obsolete or a valid permission regression; isolate prerequisite failures |
| Communication/assets/history | Resend 422, official price-list 403, expected WorkDrive revision list empty | Verify recipients/assets/permissions and archive semantics; not classified as harmless or flaky |
| Invitation validation | Expected 201, actual 422 | Inspect exact invalid fields and current policy; use independent fixture and preserve validation boundary |

**Flaky failures:** none established. Repeat execution with controlled seeds/order/time would be needed before calling a failure flaky. **Environment/provider failures:** none of the captured failure reasons shows the outbound harness guard; live provider validity remains untested. **Unrelated/pre-existing:** source was unchanged, but no fresh unmodified alternate-checkout baseline was run; do not state all failures are unrelated to current product defects. Older memory recorded a similar 25-failure situation, which is context only, not a substitute for this run.

## Release gates

Unit: approved pricing/rounding/status/policy examples. Integration: actual Mongo replica-set constraints/transactions and multiple workers with failpoints. Browser E2E: role/customer/device/GPS/quote/order/payment/incentive/file flows on synthetic data. Security: protected transitions, CSRF, object references, upload/export and log canaries. Deployment smoke: trusted ingress/proxy/cookie/readiness and fixed artifact. Recovery: isolated DB+file+key restore with reference/hash reconciliation.

Do not treat successful static checks, an HTTP 200, MemoryStore rollback or a mock email ID as proof of production readiness. Quarantine only individually explained failures with owner/expiry and retain visibility of business risk; do not make the entire suite green by broad skips.


## Appendix A ? Existing backend test-file inventory

Static function counts exclude parameter expansion; executed case count is 480. No coverage percentage inferred.

| Test file | Named test functions |
|---|---|
| [backend/tests/test_access_management_security.py](../../backend/tests/test_access_management_security.py) | 2 |
| [backend/tests/test_api.py](../../backend/tests/test_api.py) | 85 |
| [backend/tests/test_audit_pagination.py](../../backend/tests/test_audit_pagination.py) | 3 |
| [backend/tests/test_auth_datetime.py](../../backend/tests/test_auth_datetime.py) | 5 |
| [backend/tests/test_auth_diagnostics.py](../../backend/tests/test_auth_diagnostics.py) | 8 |
| [backend/tests/test_business_restructure.py](../../backend/tests/test_business_restructure.py) | 14 |
| [backend/tests/test_catalog_pricing_admin.py](../../backend/tests/test_catalog_pricing_admin.py) | 8 |
| [backend/tests/test_client_ip.py](../../backend/tests/test_client_ip.py) | 19 |
| [backend/tests/test_crm_company_wide.py](../../backend/tests/test_crm_company_wide.py) | 6 |
| [backend/tests/test_customer_profile.py](../../backend/tests/test_customer_profile.py) | 14 |
| [backend/tests/test_devices.py](../../backend/tests/test_devices.py) | 13 |
| [backend/tests/test_email_change.py](../../backend/tests/test_email_change.py) | 3 |
| [backend/tests/test_login_email_outbox.py](../../backend/tests/test_login_email_outbox.py) | 7 |
| [backend/tests/test_login_location.py](../../backend/tests/test_login_location.py) | 14 |
| [backend/tests/test_login_transport_security.py](../../backend/tests/test_login_transport_security.py) | 8 |
| [backend/tests/test_mongo_startup.py](../../backend/tests/test_mongo_startup.py) | 6 |
| [backend/tests/test_order_deletion.py](../../backend/tests/test_order_deletion.py) | 2 |
| [backend/tests/test_payment_oc_deletion_flow.py](../../backend/tests/test_payment_oc_deletion_flow.py) | 4 |
| [backend/tests/test_payment_state_machine.py](../../backend/tests/test_payment_state_machine.py) | 5 |
| [backend/tests/test_price_list_resolution.py](../../backend/tests/test_price_list_resolution.py) | 2 |
| [backend/tests/test_pricing_engine.py](../../backend/tests/test_pricing_engine.py) | 13 |
| [backend/tests/test_production_cleanup.py](../../backend/tests/test_production_cleanup.py) | 6 |
| [backend/tests/test_quotation_history.py](../../backend/tests/test_quotation_history.py) | 3 |
| [backend/tests/test_quotation_layout.py](../../backend/tests/test_quotation_layout.py) | 1 |
| [backend/tests/test_quotation_scope.py](../../backend/tests/test_quotation_scope.py) | 5 |
| [backend/tests/test_shipping_addresses.py](../../backend/tests/test_shipping_addresses.py) | 3 |
| [backend/tests/test_store_indexes.py](../../backend/tests/test_store_indexes.py) | 10 |
| [backend/tests/test_tax_engine.py](../../backend/tests/test_tax_engine.py) | 5 |
| [backend/tests/test_user_deletion.py](../../backend/tests/test_user_deletion.py) | 4 |
| [backend/tests/test_user_invitation.py](../../backend/tests/test_user_invitation.py) | 6 |
| [backend/tests/test_version_signatures.py](../../backend/tests/test_version_signatures.py) | 8 |
| [backend/tests/test_workdrive_profile_assets.py](../../backend/tests/test_workdrive_profile_assets.py) | 42 |
| [backend/tests/test_zoho.py](../../backend/tests/test_zoho.py) | 30 |

## Appendix B ? Exact current failed test IDs

- `backend/tests/test_api.py::test_quotation_sequence_and_snapshot_immutability`
- `backend/tests/test_api.py::test_sent_quotation_can_be_resent_without_duplication_and_logs_event`
- `backend/tests/test_api.py::test_customer_specific_quotation_sequences_are_independent`
- `backend/tests/test_api.py::test_customer_carts_are_isolated_and_persistent`
- `backend/tests/test_api.py::test_customer_code_is_stable_when_customer_name_changes`
- `backend/tests/test_api.py::test_india_price_preview_ignores_legacy_gst_flags`
- `backend/tests/test_api.py::test_price_preview_quantity_ten_keeps_explicit_zero_discount`
- `backend/tests/test_api.py::test_price_preview_discount_options_are_authoritative[0]`
- `backend/tests/test_api.py::test_price_preview_discount_options_are_authoritative[0.5]`
- `backend/tests/test_api.py::test_price_preview_discount_options_are_authoritative[1]`
- `backend/tests/test_api.py::test_price_preview_discount_options_are_authoritative[2.5]`
- `backend/tests/test_api.py::test_order_update_is_noop_for_duplicate_payload_and_archives_each_revision_once`
- `backend/tests/test_api.py::test_superadmin_price_lists_use_real_server_assets_and_audit_delivery`
- `backend/tests/test_api.py::test_user_can_convert_own_authorized_quotation`
- `backend/tests/test_api.py::test_oc_owner_can_view_and_record_payment_and_incentive_but_not_confirm`
- `backend/tests/test_api.py::test_order_confirmation_configuration_is_server_authoritative`
- `backend/tests/test_api.py::test_order_confirmation_rejects_more_than_five_additional_recipients`
- `backend/tests/test_api.py::test_order_confirmation_rejects_invalid_additional_recipient`
- `backend/tests/test_api.py::test_india_inr_display_creates_eur_tax_free_quotation`
- `backend/tests/test_api.py::test_magnum_price_preview_uses_seeded_eur_price_and_exact_area`
- `backend/tests/test_crm_company_wide.py::test_crm_is_company_wide_without_selected_customer_and_resolves_identity`
- `backend/tests/test_crm_company_wide.py::test_crm_customer_filter_and_lead_creation_do_not_require_header_context`
- `backend/tests/test_crm_company_wide.py::test_crm_ignores_header_customer_by_default`
- `backend/tests/test_crm_company_wide.py::test_crm_reminders_ignore_header_customer_by_default`
- `backend/tests/test_user_invitation.py::test_invited_user_uses_existing_customer_assignment_model`
