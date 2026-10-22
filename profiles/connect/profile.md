# Profile: connect (CONNECT securities — webview apps launched from the native app)

Copied to `qa/profile.md` by setup. `test-run` and `testcase-gen` read it for project specifics.

## Spec reading
`spec_hints: ["grey-fill", "white-text"]` makes the dumps show the JP 設計 workbooks' marks besides strikethrough:
- **Grey fill on a data row = not required** (不要; e.g. エラー rows, API request-table rows such as `apitrflg` since
  1009): nothing to build or test. No case for it — `coverage.md` gets `- <S-id> all: n/a — not required (grey, <cell>)`,
  or the case drops just that row's condition — and no Q&A question.
- Grey that labels the table rather than a requirement is layout: header rows (エラー header `F2F2F2`), flow section
  titles and group numbers (`D9D9D9`).
- White (`bg1`) text in a drawing shape = removed, like strikethrough.

## Auth (how a test gets into the app)
- The native app opens the webview with `?id=<id80>&wolfSessionKey=<key>`; the FE sends `id-key = id80(80) + wolfSessionKey(56)`.
- Valid `id80` = GraphQL `encrypt(sessionKey, inputString)` → `helpers/auth.ts` `encrypt()`; launch URL via `launchUrl()`.
- Invalid variants: `id80Variants()` (empty, 79/81 chars, tampered). "Issued > 48h ago": read the BE decrypt code in
  `repos.be` (robo-advisor module) for the plaintext layout, build it with an old timestamp, then `encrypt()`.
- `wolfSessionKey`: must be exactly **56 chars** (any 56-char string passes decrypt and the guard — decrypt is local, no WOLF
  call). APIs that forward it to WOLF/WB4 (e.g. robo trading power `ROBO_WB4_URL`) need a local stub or the dummy-lambda URL
  (`API_WOLF_SESSION_KEY` in `WS/qa/e2e.env`).
- `encrypt` stamps the current `MMDDhh` (12-hour `hh`, no year): a token minted in the afternoon reads ~12h older; set the
  BE fake clock for 48h cases instead of hand-building tokens when possible.

## Extra checkpoint (test-run)
- **Before any case whose API forwards wolfSessionKey to WOLF/WB4**: if neither a local stub nor `API_WOLF_SESSION_KEY` is
  set, stop and ask the dev for the dummy-lambda URL. Never call a staging/production WOLF endpoint.

## Native bridge
- Mobile-only router guard: set `browser.user_agent` to a mobile UA or navigation stalls.
- The webview calls native through `connectSecApp://…` links → `stubNative(page, profile_settings.native_scheme)` before
  `goto`; assert/attach with `nativeCalls(page)`. Flows that need the real native app → `notTest()`.

## Error conventions
- Common errors `CO-990` (missing param / wolfSessionKey not 56), `CO-991` (id empty or not 80), `CO-992` (decrypt failed),
  `CO-993` (id issued > 48h ago), `CO-994` (token endpoint failed ×3), `CO-999` (unexpected) — see `qa/common-cases.md`.
- The error screen reads its message from sessionStorage `msg_error`, not the URL; assert the rendered text.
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
