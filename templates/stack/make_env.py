# /// script
# requires-python = ">=3.10"
# ///
"""Build an app's LOCAL env file for dev2-workflow — nothing in it may reach a real service.

  uv run make_env.py --example <repo>/.env.example --real <repo>/.env <repo>/env/.env.* --overrides qa/<app>.overrides.env --out qa/<app>.local.env
                    [--config <repo>/…/appsettings*.json <repo>/…/application*.yml …]

--config: apps that keep endpoints / secrets in config files (.NET appsettings, Spring application.yml|properties) are
neutralised through the env vars the framework lets override them: .NET `Section:Key` → `Section__Key`, Spring
`spring.datasource.url` → `SPRING_DATASOURCE_URL`. DB connection keys found there must be set in the overrides (warned).

1. Start from .env.example (keeps the app's expected keys and harmless defaults).
2. Add every key that exists only in the real env files — NAMES only, values are never copied.
3. Neutralise: any key that looks like an endpoint (URL, ENDPOINT, WEBHOOK, DOMAIN; DB hosts are set by
   overrides) → http://127.0.0.1:9/disabled; *_HOST keys → 127.0.0.1; any secret-looking key (TOKEN, SECRET, PASSWORD, _KEY, CREDENTIAL, credential files, *_AUTHORIZATION) → "",
   a name ending in URL/URI/ENDPOINT/WEBHOOK/DOMAIN/_BASE is an endpoint whatever else it contains (TOKEN_ENDPOINT_URL),
   otherwise secret words win (WEBHOOK_AUTHORIZATION); any example value that is a non-local URL → dead too;
   except the app's own signing/encryption keys (JWT, SESSION, COOKIE, ENCRYPT, CRYPTO, SIGN, SALT, HMAC) → a stable
   64-hex local value (empty would break login/decrypt; they never leave the machine). Warns about example ports
   already in use on this machine.
4. Apply overrides (local DBs, LocalStack, app port …) — overrides always win.
5. Append the safety net: HTTP(S)_PROXY to a dead port, NO_PROXY for local hosts.
Values with spaces/quotes are single-quoted so the file can be `source`d by bash.
"""
import argparse, hashlib, re, socket, sys
from pathlib import Path

DEAD = "http://127.0.0.1:9/disabled"
ENDPOINT = re.compile(r"(URL|ENDPOINT|WEBHOOK|DOMAIN)")
DB_KEY = re.compile(r"^(CONNECTION_STRINGS|SPRING_DATASOURCE|SPRING_DATA_)|(^|_)(DB|DATABASE|RDS|REDIS|MONGO)(_|$)")
HOST = re.compile(r"(_HOST$|_HOST_)")  # SMTP/Redis/… hosts are not URLs: point them at localhost (nothing listens there)
SECRET = re.compile(r"(TOKEN|SECRET|PASSWORD|_KEY$|_KEY_|CREDENTIAL|CONNECTION_STRING$)")  # e.g. telemetry connection strings
URL_TAIL = re.compile(r"(URL|URI|ENDPOINT|WEBHOOK|DOMAIN|_BASE)$")  # _BASE, not BASE: DATABASE is not a URL
CRED_FILE = re.compile(r"(SERVICE_ACCOUNT|CREDENTIALS?_FILE|KEY_FILE|_AUTHORIZATION)")
REAL_URL = re.compile(r"^['\"]?(https?|wss?)://(?!localhost|127\.0\.0\.1|\[::1\])")
INTERNAL = re.compile(r"(JWT|SESSION|COOKIE|ENCRYPT|CRYPTO|SIGN|SALT|HMAC)")
KV = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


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


def port_in_use(port):
    with socket.socket() as s:  # a bind test also sees ports held by launchd, which lsof can miss
        try:
            s.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


def neutral(k, example_value=""):
    """(local value, neutralised?) for one key name by make_env's rules."""
    if URL_TAIL.search(k):  # the name's tail decides: TOKEN_ENDPOINT_URL is a URL (empty could mean "use the real default")
        return DEAD, True
    if SECRET.search(k) or CRED_FILE.search(k):  # before the loose URL rule: WEBHOOK_AUTHORIZATION is a secret
        return (local_key(k) if INTERNAL.search(k) and not CRED_FILE.search(k) else ""), True
    if ENDPOINT.search(k) or REAL_URL.match(example_value):
        return DEAD, True
    if HOST.search(k):
        return "127.0.0.1", True
    return example_value, False


def rule_name(name):  # .NET / Spring key names in the same shape as env names, for the rules above
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).upper().replace("__", "_")


def config_env(path):
    """Env var names that override a config file's keys (value = the file's value, used only for the URL check)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from detect import config_keys, read
    p = Path(path)
    keys = config_keys(p, read(p)) or {}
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
    lines = ["# dev2-workflow LOCAL env (outside git). Generated by make_env.py — endpoints dead, secrets empty unless overridden.", ""]
    neutralised, final = [], {}
    for k in keys + [k for k in ov if k not in ex and k not in real_keys]:
        if k in ov:
            v = ov[k]
        else:
            v, dead = neutral(k, ex.get(k, ""))
            if dead:
                neutralised.append(k)
        lines.append(f"{k}={quote(v)}")
        final[k] = v
    cfg_lines, db_keys = [], []
    for c in configs:
        for name, val in config_env(c).items():
            if name in final or name.upper() in {k.upper() for k in final}:
                continue
            if DB_KEY.search(rule_name(name)):
                db_keys.append(name); continue
            v, dead = neutral(rule_name(name), str(val))
            if dead:
                cfg_lines.append(f"{name}={quote(v)}"); final[name] = v; neutralised.append(name)
    if cfg_lines:
        lines += ["", f"# from config files ({len(cfg_lines)} endpoint / secret / host keys overridden through env)"] + cfg_lines
    lines += ["", "# safety net: any HTTP(S) call to the internet (axios etc. honour these) hits a dead local port",
              "HTTP_PROXY=http://127.0.0.1:9", "HTTPS_PROXY=http://127.0.0.1:9", "NO_PROXY=localhost,127.0.0.1,::1,.localstack.cloud"]
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(keys)} keys ({len(real_keys - set(ex))} only in real env files), {len(neutralised)} neutralised -> {Path(out).resolve()}")
    for k in dict.fromkeys(db_keys):
        print(f"WARN {k} (connection from a config file) must point at a local service — set it in the overrides")
    signing = [k for k in neutralised if final[k] == local_key(k)]
    if signing:
        print(f"local signing keys (64 hex chars; an app that needs another format — exact byte length, base64 — needs an override): {', '.join(signing)}")
    for k, v in final.items():  # an example port may be the dev's own running DB / API: never point tests at it
        if k.endswith("PORT") and v.isdigit() and port_in_use(int(v)):
            print(f"WARN {k}={v} is already in use on this machine (the dev's own service?) — set a free port in the overrides")
    return neutralised


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--example"); ap.add_argument("--real", nargs="*", default=[]); ap.add_argument("--overrides"); ap.add_argument("--out", required=True)
    ap.add_argument("--config", nargs="*", default=[])
    a = ap.parse_args()
    build(a.example, a.real, a.overrides, a.out, a.config)
