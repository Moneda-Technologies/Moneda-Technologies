# Zoho Mail account lookup diagnosis — 2026-11-27

## Live findings

The configured MongoDB integration contains the reported stale error reference
`zoho-20261127-36f04206`, stage `account_lookup`, code
`ZOHO_ACCOUNT_LOOKUP_ERROR`. It retained neither the HTTP status nor the Zoho
response body. No matching historical response log was available in the checkout.
The original provider failure therefore cannot be reconstructed or attributed
to credentials, scope or an upstream outage from this record alone.

Using the existing refresh credential, the server-side OAuth implementation
successfully refreshed an access token and called:

`GET https://mail.zoho.in/api/accounts`

The actual response was HTTP 200 with `status.code=200`,
`status.description=success`, and an account list in `data`.
The selected primary mailbox was `business@monedatechnologies.com` and its
account ID was exactly `4577425000000002002`. All four configured sender
identities were returned as available: business, otp, quotations and orders at
monedatechnologies.com. Tokens and full account documents were not printed.

This verified India data-centre selection, refresh-token usability and the
accounts.READ capability. It does not establish delivery of a transactional
message or reconstruct the earlier failing HTTP response.

## Confirmed application defects and changes

1. Successful sender/account validation did not clear an earlier account-lookup
   error. Settings therefore displayed an obsolete failure beside a working
   connection. Successful validation now clears only a recovered
   `account_lookup` error, using a conditional update. Other delivery errors
   remain visible.
2. Generic lookup diagnostics discarded HTTP status and nested Zoho
   `data.errorCode`. Diagnostics now preserve these fields and distinguish
   unauthorized, scope, invalid-account, rate-limit and server errors. Existing
   credential-bearing bodies are redacted in lookup failure logs; the access
   token used for the request is explicitly removed. Settings displays the safe
   HTTP/provider codes. Public account-lookup exception messages do not echo
   arbitrary provider message bodies.
3. A revoked cached access token can now be refreshed and retried once through
   the existing credential manager. Bounded transient server retries also apply
   to sender refresh. Neither path disconnects the integration or changes scopes.
4. Account selection checks the primary mailbox and rejects an account ID that
   differs from the configured connected account. IDs remain strings, preserving
   the full numeric value. No account lookup success is fabricated.
5. Recipient rows repeated the email when no distinct display name existed and
   contained a literal mojibake separator. The renderer now shows a distinct
   name above the email when provided, otherwise the email once. The separator
   is an HTML entity, with explicit Active/Disabled labels. No stored recipient
   names, addresses, enablement or routing records are rewritten.

The primary mailbox and all existing sender purposes remain unchanged. OAuth
continues requesting only `ZohoMail.messages.CREATE` and
`ZohoMail.accounts.READ`. Reconnect still validates the newly authorized token
against the account endpoint before replacing the existing connection; a failed
validation preserves the old credential. No SMTP fallback was introduced.

## Verification

- Real token refresh and account lookup: passed against the existing connection.
- Updated recovery behavior: passed against an in-memory snapshot of that
  connection; stale lookup error cleared and encrypted refresh credential
  unchanged. Recipient records were also unchanged in a snapshot check. MongoDB
  was read directly without creating the application or running bootstrap jobs;
  no database writes or real emails were performed during these live checks.
- `python -m pytest -q tests/test_zoho.py tests/test_email_change.py
  tests/test_login_email_outbox.py tests/test_api.py -k "zoho or email or routing
  or otp" --tb=short`: **63 passed, 79 deselected**.
- Coverage includes token refresh/cache, revoked-token retry, account parsing,
  all four sender purposes, OTP/quotation/order routing, CC/BCC settings,
  reconnect/state validation, credential preservation and provider error classes.
  Provider submission tests use recording providers or mocked Zoho responses.
- Actual frontend recipient-row function exercised in a synthetic DOM: distinct
  names/emails, no repeated fallback address, UTF-8 separator, Active/Disabled.
- `npm run build`: passed, existing large-chunk warning only.
- `git diff --check`: passed. Full backend suite was not rerun.

The user's reply confirmed the primary and alias identities; it did not
designate an inbox for live delivery tests. Consequently no OTP, quotation or
order email was sent to a real recipient, and inbox delivery is not claimed.
Real interactive reauthorization was also unnecessary and was not performed.

Restart the backend, then reopen Settings → Communication. Its existing status
request performs real account validation and clears the stored lookup error
only after success. No migration, disconnection or reauthorization is required.
No deployment or commit was performed.

## Exact files changed for this follow-up

- `backend/app/communication/zoho.py`
- `backend/tests/test_zoho.py`
- `frontend/src/api/index.ts`
- `frontend/src/pages/management.ts`
- `docs/zoho-account-lookup-diagnosis.md`

Source: [Zoho Get All Accounts of a User](https://www.zoho.com/mail/help/api/get-all-users-accounts.html),
which documents the account list, nested email addresses and accounts.READ scope.
