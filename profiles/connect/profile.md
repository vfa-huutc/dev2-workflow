# Profile: connect (CONNECT securities — webview apps launched from the native app)

Copied to `qa/profile.md` by setup. `test-run` and `testcase-gen` read it for project specifics.

## Auth (how a test gets into the app)
- The native app opens the webview with `?id=<id80>&wolfSessionKey=<key>`; the FE sends `id-key = id80(80) + wolfSessionKey(56)`.
- Valid `id80` = GraphQL `encrypt(sessionKey, inputString)` → `helpers/auth.ts` `encrypt()`; launch URL via `launchUrl()`.
- Invalid variants: `id80Variants()` (empty, 79/81 chars, tampered). "Issued > 48h ago": read the BE decrypt code in
  `repos.be` (robo-advisor module) for the plaintext layout, build it with an old timestamp, then `encrypt()`.
- `wolfSessionKey`: locally any non-empty value works. If an API under test validates it, `API_WOLF_SESSION_KEY` (dummy
  lambda URL) must be set in `the e2e env (workspace qa/e2e.env or tests/e2e-playwright/.env)`.

## Extra checkpoint (test-run)
- **Before any case that needs a real wolfSessionKey**: if `API_WOLF_SESSION_KEY` is empty, stop and ask the dev to set the
  dummy-lambda URL. Never call a staging/production WOLF endpoint.

## Native bridge
- The webview calls native through `connectSecApp://…` links → `stubNative(page, profile_settings.native_scheme)` before
  `goto`; assert/attach with `nativeCalls(page)`. Flows that need the real native app → `notTest()`.

## Error conventions
- Common errors `CO-990` (missing/empty param), `CO-991` (wrong length), `CO-994` (token endpoint failed ×3) — see `qa/common-cases.md`.
- Error-log expectations: query the BE log table/file if reachable locally, else `notTest('log not accessible')`.

## Test case style
- Follow the reference sheets in `qa/Testcase_reference.xlsx` (`REF_Contract+FirstBuy`, `REF_AdditionalBuy`).
- English for structure; exact Japanese for on-screen text and messages, copied verbatim from the spec.
- `Process ②-1` / `Step ⓪-1-1` numbering taken from the spec; error codes (`CO-990`) in Small item and Expected.

## Q&A language (client is Japanese)
- `language.docs = ["ja", "en"]`: question in Japanese + one English line.
- Review pass as a Japanese business reader: polite 〜でしょうか / ご確認いただけますでしょうか forms, no Vietnamese/English
  word order, spec terms copied exactly. A PM or Japanese speaker skims the file before it is sent.

## Data
- Customer tables used by most cases: `robo_customer_ids` (TBL2), `robo_contracts` (TBL3), `robo_user_orders`. Seed them per test.
