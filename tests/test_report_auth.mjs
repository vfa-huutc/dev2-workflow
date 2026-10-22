// Run: node tests/test_report_auth.mjs — Basic Auth middleware of the report (scripts/pages/functions/_middleware.js).
import assert from "node:assert/strict";
import { onRequest } from "../scripts/pages/functions/_middleware.js";

const ENV = { REPORT_USER: "qa", REPORT_PASSWORD: "s3cret:x" };
const basic = s => "Basic " + Buffer.from(s).toString("base64");
const call = async (auth, env = ENV) => {
  const headers = auth ? { Authorization: auth } : {};
  return onRequest({ request: new Request("https://b.qa-report-x.pages.dev/v.webm", { headers }), env,
                     next: async () => new Response("report") });
};

let r = await call(null);
assert.equal(r.status, 401);
assert.equal(r.headers.get("WWW-Authenticate"), 'Basic realm="QA report", charset="UTF-8"');
assert.equal((await call(basic("qa:wrong"))).status, 401);
assert.equal((await call(basic("other:s3cret:x"))).status, 401);
assert.equal((await call("Basic !!notbase64")).status, 401);
assert.equal((await call("Bearer abc")).status, 401);
r = await call(basic("qa:s3cret:x"));
assert.equal(r.status, 200);
assert.equal(await r.text(), "report");
assert.equal(r.headers.get("Cache-Control"), "private, no-store");
for (const env of [{}, { REPORT_USER: "qa" }, { REPORT_PASSWORD: "s3cret:x" }])  // secret unset → deny, even "qa:s3cret:x"
  assert.equal((await call(basic("qa:s3cret:x"), env)).status, 401);
assert.equal((await call(basic(":"), {})).status, 401);
console.log("ok");
