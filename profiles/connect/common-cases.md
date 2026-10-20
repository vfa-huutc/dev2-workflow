# Common-case checklist — ROBO AD APP

Every screen/process entered from the native app must have these cases (seeded from the manual test case file).
Copy exact Japanese messages and error codes from the current spec version; the text below is a pointer, not the source.
`/testcase-audit` proposes additions; the dev approves before they are added here.

## Screen entry (per Process X-n)
- [ ] Screen transition from the previous screen (button tap → Process X-n executed, screen shown)

## Parameter check (common error) — expect error screen (no button per spec) + error log
- [ ] id80 not sent → CO-990
- [ ] id80 empty / NULL → CO-990
- [ ] id80 length ≠ 80 (79 and 81 chars) → CO-991
- [ ] wolfSessionKey not sent → CO-990
- [ ] wolfSessionKey empty → CO-990
- [ ] client_user_id / client_account_id not sent or empty (processes that take them)

## Decrypt id80 (common error)
- [ ] Decode/decrypt fails (tampered value)
- [ ] id80 issued more than 48 hours ago

## Business guards (where the spec lists them)
- [ ] YCustomerType = 1 → service-unavailable error screen
- [ ] BranchLock = 1 → service-unavailable error screen

## External token (Folio) — processes that call the token endpoint
- [ ] Token valid in TBL1 (not expired) → reused
- [ ] Token expired → re-issued
- [ ] No token record → issued
- [ ] Token endpoint non-200 → retried (up to 3 attempts)
- [ ] 3 consecutive failures → error screen + error log CO-994

## For every error case
- [ ] Error screen text matches spec exactly
- [ ] Error log recorded with the code
