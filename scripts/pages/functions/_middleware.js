// Pages Functions middleware uploaded by deploy.sh: HTTP Basic Auth on every request of the report project
// (pages, images, videos, traces, every preview/branch URL). Credentials come from the Pages secrets
// REPORT_USER / REPORT_PASSWORD; unset → deny everything (fail closed).

const DENY = () => new Response("Authentication required", {
  status: 401,
  headers: { "WWW-Authenticate": 'Basic realm="QA report", charset="UTF-8"', "Cache-Control": "no-store" },
});

async function sameSecret(a, b) {  // constant time: compare fixed-length SHA-256 digests with no early exit
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([a, b].map(s => crypto.subtle.digest("SHA-256", enc.encode(s))));
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let diff = 0;
  for (let i = 0; i < u.length; i++) diff |= u[i] ^ v[i];
  return diff === 0;
}

export async function onRequest({ request, env, next }) {
  const user = env.REPORT_USER, pass = env.REPORT_PASSWORD;
  if (!user || !pass) return DENY();
  const m = /^Basic\s+([A-Za-z0-9+/=]+)$/i.exec(request.headers.get("Authorization") || "");
  if (!m) return DENY();
  let given;
  try { given = new TextDecoder().decode(Uint8Array.from(atob(m[1]), c => c.charCodeAt(0))); } catch { return DENY(); }
  // compare the whole "user:password" string once, so neither half leaks timing on its own
  if (!(await sameSecret(given, `${user}:${pass}`))) return DENY();
  const res = await next();
  const out = new Response(res.body, res);
  out.headers.set("Cache-Control", "private, no-store");  // never let a shared cache serve the report unauthenticated
  return out;
}
