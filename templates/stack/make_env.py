# /// script
# requires-python = ">=3.10"
# ///
"""Build an app's LOCAL env file for dev2-workflow — nothing in it may reach a real service.

  uv run make_env.py --example <repo>/.env.example --real <repo>/.env <repo>/env/.env.* --overrides qa/<app>.overrides.env --out qa/<app>.local.env
                    [--config <repo>/…/appsettings*.json <repo>/…/application*.yml …]

Stdlib only and self-contained: runs from PLUGIN/templates/stack/ or from a copy in WS/qa/. ENV_RULES below is the one
rule table — PLUGIN/scripts/detect.py imports it (and the config parser / port test) so its report shows in advance what
this script will do with each key.

--config: apps that keep endpoints / secrets in config files (.NET appsettings, Spring application.yml|properties) are
neutralised through the env vars the framework lets override them: .NET `Section:Key` → `Section__Key`, Spring
`spring.datasource.url` → `SPRING_DATASOURCE_URL`. DB connection keys found there must be set in the overrides (warned).

1. Start from .env.example (keeps the app's expected keys and harmless defaults).
2. Add every key that exists only in the real env files — NAMES only, values are never copied.
3. Neutralise by ENV_RULES, first match wins: a whole DB connection (ConnectionStrings:*, spring.datasource.*) → db;
   cors/origin keys → http://localhost:3000 (*_DOMAIN, ALLOWED_HOSTS → localhost); a name ending in
   URL/URI/ENDPOINT/WEBHOOK/_BASE/_DSN → http://127.0.0.1:9/disabled, ending in _TARGET/_ADDR(ESS)/_BROKERS/_HOSTS →
   127.0.0.1:9 (gRPC / Kafka / Redis addresses are host:port, not URLs; a *_ADDRESS holding a mail address → qa@localhost);
   secret words (TOKEN, SECRET, PASSWORD, *_PASS, *_PWD, API_KEY, _KEY, CREDENTIAL, credential files, *_AUTHORIZATION) → "".
   The tail decides before the secret words (TOKEN_ENDPOINT_URL is a URL), otherwise secret words win
   (WEBHOOK_AUTHORIZATION); the app's own signing/encryption keys (JWT, SESSION, COOKIE, ENCRYPT, CRYPTO, SIGN, SALT,
   HMAC) get a stable 64-hex local value (empty would break login/decrypt; they never leave the machine); *_HOST →
   127.0.0.1; any example value that is a non-local URL of any scheme → dead too. db / port / other keys are copied from
   the example as they are and listed in a comment of the output so the user can check them (DB hosts and ports are set
   by overrides). Warns about example ports already in use, privileged or invalid on this machine.
4. Apply overrides (local DBs, LocalStack, app port …) — overrides always win.
5. Append the safety net: HTTP(S)_PROXY to a dead port, NO_PROXY for local hosts.
Values with spaces/quotes are single-quoted so the file can be `source`d by bash.
"""
import argparse, errno, hashlib, json, re, socket
from pathlib import Path

DEAD = "http://127.0.0.1:9/disabled"
DEAD_HOSTPORT = "127.0.0.1:9"
LOCAL_ORIGIN = "http://localhost:3000"
ENV_RULES = (  # (rule, regex over the UPPER_SNAKE key name), first match wins; detect.py groups keys by the same table
    ("db", re.compile(r"^(CONNECTION_?STRINGS|SPRING_DATASOURCE|SPRING_DATA_)")),  # a whole DB connection: set in the overrides
    ("cors", re.compile(r"(ORIGINS?(_|$)|(^|_)CORS$|ALLOWED_?HOSTS|DOMAIN$)")),
    ("endpoint", re.compile(r"(URL|URI|ENDPOINT|WEBHOOK|_BASE|_DSN|_TARGET|_ADDR(ESS)?|_BROKERS?|_HOSTS)$")),  # the tail decides; _BASE not BASE: DATABASE is not a URL
    ("secret", re.compile(r"(TOKEN|SECRET|PASSWORD|(^|_)PASS(WD|PHRASE)?$|(^|_)PWD$|_KEY$|_KEY_|API_?KEY|CREDENTIAL|SERVICE_ACCOUNT|KEY_FILE|_AUTHORIZATION|CONNECTION_STRING$)")),
    ("endpoint", re.compile(r"(URL|ENDPOINT|WEBHOOK)")),
    ("port", re.compile(r"PORT$")),
    ("host", re.compile(r"(_HOST$|_HOST_)")),  # SMTP/Redis/… hosts are not URLs: point them at localhost (nothing listens there)
    ("db", re.compile(r"(^|_)(DB|DATABASE|RDS|MYSQL|PG|POSTGRES|MSSQL|REDIS|MONGO)(_|$)")),
)
HOSTPORT_TAIL = re.compile(r"(_TARGET|_ADDR(ESS)?|_BROKERS?|_HOSTS)$")
CRED_FILE = re.compile(r"(SERVICE_ACCOUNT|CREDENTIALS?_FILE|KEY_FILE|_AUTHORIZATION)")
REAL_URL = re.compile(r"^['\"]?[a-z][a-z0-9+.-]*://(?!localhost|127\.0\.0\.1|\[::1\])", re.I)
INTERNAL = re.compile(r"(JWT|SESSION|COOKIE|ENCRYPT|CRYPTO|SIGN|SALT|HMAC)")
KV = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def rule_name(name):  # env, .NET Section:Key and Spring names in one shape: UPPER_SNAKE (PaymentApiUrl → PAYMENT_API_URL)
    return re.sub(r"_+", "_", re.sub(r"[:.\-]", "_", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)).upper())


def classify(key):
    """Rule name for a key by ENV_RULES; 'other' = copied as it is."""
    n = rule_name(key)
    return next((rule for rule, rx in ENV_RULES if rx.search(n)), "other")


def parse(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = KV.match(line)
        if m:
            out[m[1]] = m[2].strip()
    return out


def quote(v):
    if v and not (v[0] == v[-1] and v[0] in "'\"") and re.search(r"[\s'\"$()`;&|<>\\]", v):
        return "'" + v.replace("'", "'\\''") + "'"
    return v


def local_key(k):
    """Stable local value for the app's own signing/encryption keys: 64 hex chars (= 32 bytes as hex)."""
    return hashlib.sha256(f"dev2-workflow-local:{k}".encode()).hexdigest()


def port_state(port):
    """'free' | 'busy' | 'privileged' | 'invalid' | 'unknown (<why>)'. A bind test also sees ports held by launchd, which lsof
    can miss; only EADDRINUSE means busy — a sandbox that forbids binding (EPERM) must not look like a port clash."""
    if not 1 <= port <= 65535:
        return "invalid"
    if port < 1024:
        return "privileged"
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return "free"
        except (OSError, OverflowError, ValueError) as e:
            if getattr(e, "errno", None) == errno.EADDRINUSE:
                return "busy"
            return f"unknown ({getattr(e, 'strerror', None) or e})"


def neutral(k, example_value=""):
    """(local value, neutralised?) for one key by ENV_RULES; the example value only matters for a mail address or a real URL."""
    n, rule = rule_name(k), classify(k)
    if rule == "cors":
        return ("localhost" if re.search(r"(DOMAIN|HOSTS)$", n) else LOCAL_ORIGIN), True
    if rule == "endpoint":
        if n.endswith("_ADDRESS") and re.fullmatch(r"[\w.+-]+@[\w.-]+", example_value):
            return "qa@localhost", True
        return (DEAD_HOSTPORT if HOSTPORT_TAIL.search(n) else DEAD), True
    if rule == "secret":
        return (local_key(k) if INTERNAL.search(n) and not CRED_FILE.search(n) else ""), True
    if rule == "host":
        return "127.0.0.1", True
    if REAL_URL.match(example_value):
        return DEAD, True
    return example_value, False


def lenient_json(text):
    """json.loads that takes // and /* */ comments, trailing commas and raw newlines in strings (as .NET / editors do)."""
    t = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    t = re.sub(r"(^|[^:\"])//.*$", r"\1", t, flags=re.M)      # // comments (not inside https://)
    t = re.sub(r",(\s*[}\]])", r"\1", t)                       # trailing commas
    return json.loads(t, strict=False)


def flat(d, prefix=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from flat(v, f"{prefix}{k}:")
    else:
        yield prefix.rstrip(":"), d


def config_keys(p, text):
    """Key names (Section:Key) of a config file; values only to look for addresses / ports, never printed. None = unparsable."""
    if p.suffix == ".json":
        try:
            return dict(flat(lenient_json(text)))
        except ValueError:
            return None
    if p.suffix == ".properties":
        return dict(re.findall(r"^\s*([\w.\-]+)\s*[=:]\s*(.*)$", text, re.M))
    if p.suffix in (".yml", ".yaml"):  # indentation-based key paths, good enough for names
        out, path = {}, []
        for line in text.splitlines():
            m = re.match(r"^(\s*)([\w.\-]+):\s*(.*)$", line)
            if not m or line.lstrip().startswith("#"):
                continue
            depth = len(m[1]) // 2
            path = path[:depth] + [m[2]]
            if m[3] and not m[3].startswith("#"):
                out[":".join(path)] = m[3]
        return out
    if p.suffix == ".py":
        return dict(re.findall(r"^([A-Z][A-Z0-9_]+)\s*=\s*(.*)$", text, re.M))
    return dict(re.findall(r"^\s*([\w.\-]+)\s*=\s*(.*)$", text, re.M))


def config_env(path):
    """Env var names that override a config file's keys (value = the file's value, used only for the URL check)."""
    p = Path(path)
    keys = config_keys(p, p.read_text(encoding="utf-8-sig", errors="replace")) or {}
    if p.suffix == ".json":  # .NET: Section:Key -> Section__Key
        return {k.replace(":", "__"): v for k, v in keys.items() if k != "$schema" and not isinstance(v, (list, dict))}
    if p.suffix in (".yml", ".yaml", ".properties"):  # Spring relaxed binding
        return {re.sub(r"[.:]", "_", k.replace("-", "")).upper(): v for k, v in keys.items()}
    return {}


def build(example, reals, overrides, out, configs=()):
    ex = parse(example) if example and Path(example).exists() else {}
    real_keys = set()
    for r in reals:
        if Path(r).exists():
            real_keys |= set(parse(r))
    ov = parse(overrides) if overrides and Path(overrides).exists() else {}
    keys = list(ex) + sorted(real_keys - set(ex))
    neutralised, verbatim, final, lines = [], [], {}, []
    for k in keys + [k for k in ov if k not in ex and k not in real_keys]:
        if k in ov:
            v = ov[k]
        else:
            v, dead = neutral(k, ex.get(k, ""))
            if dead:
                neutralised.append(k)
            elif v:
                verbatim.append(k)
        lines.append(f"{k}={quote(v)}")
        final[k] = v
    cfg_lines, db_keys = [], []
    for c in configs:
        for name, val in config_env(c).items():
            if name in final or name.upper() in {k.upper() for k in final}:
                continue
            if classify(name) == "db":
                db_keys.append(name); continue
            v, dead = neutral(name, str(val))
            if dead:
                cfg_lines.append(f"{name}={quote(v)}"); final[name] = v; neutralised.append(name)
    head = ["# dev2-workflow LOCAL env (outside git). Generated by make_env.py — endpoints dead, secrets empty unless overridden."]
    if verbatim:
        head.append(f"# copied as-is from the example (no endpoint / secret / host rule matched) — check them: {', '.join(verbatim)}")
    lines = head + [""] + lines
    if cfg_lines:
        lines += ["", f"# from config files ({len(cfg_lines)} endpoint / secret / host keys overridden through env)"] + cfg_lines
    lines += ["", "# safety net: any HTTP(S) call to the internet (axios etc. honour these) hits a dead local port",
              "HTTP_PROXY=http://127.0.0.1:9", "HTTPS_PROXY=http://127.0.0.1:9", "NO_PROXY=localhost,127.0.0.1,::1,.localstack.cloud"]
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(keys)} keys ({len(real_keys - set(ex))} only in real env files), {len(neutralised)} neutralised, "
          f"{len(verbatim)} copied as-is (listed in the file) -> {Path(out).resolve()}")
    for k in dict.fromkeys(db_keys):
        print(f"WARN {k} (connection from a config file) must point at a local service — set it in the overrides")
    signing = [k for k in neutralised if final[k] == local_key(k)]
    if signing:
        print(f"local signing keys (64 hex chars; an app that needs another format — exact byte length, base64 — needs an override): {', '.join(signing)}")
    cors = [k for k in neutralised if classify(k) == "cors"]
    if cors:
        print(f"cors/origin keys set to a localhost value — put the FE's real local origin in the overrides if it differs: {', '.join(cors)}")
    for k, v in final.items():  # an example port may be the dev's own running DB / API: never point tests at it
        if k.endswith("PORT") and v.isdigit():
            st = port_state(int(v))
            if st == "busy":
                print(f"WARN {k}={v} is already in use on this machine (the dev's own service?) — set a free port in the overrides")
            elif st == "privileged":
                print(f"WARN {k}={v} is a privileged port (<1024) — set a port >= 1024 in the overrides")
            elif st == "invalid":
                print(f"WARN {k}={v} is not a valid port (1..65535) — fix it in the overrides")
            elif st != "free":
                print(f"WARN {k}={v}: bind test failed, {st} — check by hand whether the port is free")
    return neutralised


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--example"); ap.add_argument("--real", nargs="*", default=[]); ap.add_argument("--overrides"); ap.add_argument("--out", required=True)
    ap.add_argument("--config", nargs="*", default=[])
    a = ap.parse_args()
    build(a.example, a.real, a.overrides, a.out, a.config)
