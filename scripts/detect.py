# /// script
# requires-python = ">=3.10"
# ///
"""One-shot repo inspection for /dev2-workflow:setup (read-only). Replaces dozens of single greps/cats.

  uv run detect.py <repo> [<repo> …] [--json out.json]

Per repo, over every package in it (monorepos: each manifest up to 4 levels deep is a package):
stack (Node, Go, Python, .NET, Java/Kotlin, Ruby, PHP, Rust, Dart), commands, runtime version sources, DB drivers /
ORM, cloud SDKs, env files and config files (appsettings*.json, application*.yml|properties, launchSettings.json) with
KEY NAMES only (never values) grouped by what make_env.py will do with them, CORS/origin keys, compose services, ports
(env, launchSettings, Dockerfile EXPOSE, dev/start commands) with a bind test, build tsconfig include, lint / test
runners, CI build steps, existing e2e folders.

It also scans the source for config keys the code reads that no env/config file declares (make_env.py cannot
neutralise those: the code's default — possibly a real URL — is used) and for hard-coded outbound addresses (any
scheme, host:port, IPs) in source and config files.
Everything it could not determine is printed under "Gaps": setup must check each one by reading the code.
"""
import json, re, socket, sys
from pathlib import Path

SKIP = {"node_modules", ".git", "dist", "build", ".next", "vendor", "coverage", "tmp", ".turbo", "bin", "obj", ".venv",
        "venv", "__pycache__", "target", ".gradle", ".dart_tool", "Pods", ".idea", ".vs"}
NODE = {"next": "fe:next", "vite": "fe:vite", "nuxt": "fe:nuxt", "@angular/core": "fe:angular", "react-native": "mobile:react-native",
        "electron": "desktop:electron", "@nestjs/core": "be:nest", "express": "be:express", "fastify": "be:fastify", "hono": "be:hono",
        "typeorm": "orm:typeorm", "prisma": "orm:prisma", "@prisma/client": "orm:prisma", "sequelize": "orm:sequelize",
        "drizzle-orm": "orm:drizzle", "mongoose": "db:mongo", "mongodb": "db:mongo", "mssql": "db:mssql", "tedious": "db:mssql",
        "mysql2": "db:mysql", "pg": "db:postgres", "ioredis": "cache:redis", "redis": "cache:redis", "@grpc/grpc-js": "rpc:grpc",
        "kafkajs": "mq:kafka", "amqplib": "mq:rabbitmq", "@playwright/test": "test:playwright", "cypress": "test:cypress",
        "jest": "test:jest", "vitest": "test:vitest", "mocha": "test:mocha"}
GO = {"gorm.io": "orm:gorm", "jackc/pgx": "db:postgres", "lib/pq": "db:postgres", "go-sql-driver/mysql": "db:mysql",
      "go-mssqldb": "db:mssql", "redis/go-redis": "cache:redis", "mongo-driver": "db:mongo", "google.golang.org/grpc": "rpc:grpc",
      "gin-gonic/gin": "be:gin", "labstack/echo": "be:echo", "gofiber/fiber": "be:fiber", "go-chi/chi": "be:chi",
      "aws-sdk-go": "cloud:aws", "segmentio/kafka-go": "mq:kafka"}
PY = {"fastapi": "be:fastapi", "flask": "be:flask", "django": "be:django", "uvicorn": "server:uvicorn", "gunicorn": "server:gunicorn",
      "grpcio": "rpc:grpc", "sqlalchemy": "orm:sqlalchemy", "asyncpg": "db:postgres", "psycopg": "db:postgres", "psycopg2": "db:postgres",
      "pymysql": "db:mysql", "mysqlclient": "db:mysql", "pyodbc": "db:mssql", "pymongo": "db:mongo", "motor": "db:mongo",
      "redis": "cache:redis", "boto3": "cloud:aws", "celery": "mq:celery", "pydantic-settings": "config:pydantic-settings",
      "pytest": "test:pytest", "playwright": "test:playwright"}
DOTNET = {"Microsoft.NET.Sdk.Web": "be:aspnet", "EntityFrameworkCore.SqlServer": "db:mssql", "Microsoft.Data.SqlClient": "db:mssql",
          "Npgsql": "db:postgres", "MySql": "db:mysql", "Pomelo.EntityFrameworkCore.MySql": "db:mysql", "EntityFrameworkCore": "orm:efcore",
          "Dapper": "orm:dapper", "StackExchange.Redis": "cache:redis", "MongoDB.Driver": "db:mongo", "Grpc.": "rpc:grpc",
          "AWSSDK.": "cloud:aws", "Azure.": "cloud:azure", "xunit": "test:xunit", "NUnit": "test:nunit", "MSTest": "test:mstest"}
JAVA = {"spring-boot-starter-web": "be:spring", "spring-boot-starter-webflux": "be:spring", "postgresql": "db:postgres",
        "mysql-connector": "db:mysql", "mssql-jdbc": "db:mssql", "ojdbc": "db:oracle", "spring-boot-starter-data-jpa": "orm:jpa",
        "spring-boot-starter-data-redis": "cache:redis", "mongodb": "db:mongo", "grpc-": "rpc:grpc", "software.amazon.awssdk": "cloud:aws",
        "spring-kafka": "mq:kafka", "junit": "test:junit"}
MANIFESTS = ("package.json", "go.mod", "pyproject.toml", "requirements.txt", "requirements-dev.txt", "Pipfile", "pom.xml",
             "build.gradle", "build.gradle.kts", "Gemfile", "composer.json", "Cargo.toml", "pubspec.yaml")
KV = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.M)
SRC = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".go", ".py", ".php", ".rb", ".cs", ".java", ".kt",
       ".kts", ".scala", ".rs", ".dart", ".swift", ".ex", ".exs"}
CONFIG_GLOBS = ("appsettings*.json", "application*.yml", "application*.yaml", "application*.properties", "launchSettings.json",
                "settings*.py", "config/*.yml", "config/*.yaml", "values*.yaml", "*.tfvars")
_Q = r"""['"]"""
ENV_USE = re.compile(
    r"process\.env\.([A-Za-z_][\w]*)|process\.env\[" + _Q + r"([\w]+)|import\.meta\.env\.([A-Za-z_]\w*)"                    # JS/TS
    r"|\bos\.(?:Getenv|LookupEnv)\(\s*\"(\w+)\"|\b\w*[Gg]et[Ee]nv\w*\(\s*" + _Q + r"(\w+)"                                    # Go / helpers
    r"|\bos\.environ(?:\.get\(|\[)\s*" + _Q + r"(\w+)|\benv\(\s*" + _Q + r"(\w+)|\bENV\[\s*" + _Q + r"(\w+)|\bENV\.fetch\(\s*" + _Q + r"(\w+)"  # Py/PHP/Ruby
    r"|Environment\.GetEnvironmentVariable\(\s*\"(\w+)\"|GetConnectionString\(\s*\"([\w.]+)\"|GetValue<[^>]+>\(\s*\"([\w:.]+)\""  # .NET
    r"|[Cc]onfiguration\[\s*\"([\w:.]+)\"\]|GetSection\(\s*\"([\w:.]+)\""
    r"|System\.getenv\(\s*\"(\w+)\"|@Value\(\s*\"\$\{([\w.\-]+)"                                                          # Java/Kotlin
    r"|\benv::var\(\s*\"(\w+)\"|std::env::var\(\s*\"(\w+)\""                                                             # Rust
    r"|Platform\.environment\[\s*" + _Q + r"(\w+)|String\.fromEnvironment\(\s*" + _Q + r"(\w+)")                           # Dart
PYDANTIC = re.compile(r"class\s+\w+\(\s*BaseSettings\s*\)\s*:(.*?)(?=^\S|\Z)", re.S | re.M)
PYFIELD = re.compile(r"^\s{4}([a-z_][a-z0-9_]*)\s*:", re.M)
ADDR = re.compile(r"""\b([a-z][a-z0-9+.-]{1,15})://(?:[^@\s/'"`]+@)?([a-z0-9][a-z0-9.-]*\.[a-z]{2,}|\d{1,3}(?:\.\d{1,3}){3})""", re.I)
HOSTPORT = re.compile(r"""['"=]\s*([a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)+\.[a-z]{2,}):(\d{2,5})\b""", re.I)
LOCAL = re.compile(r"^(localhost|127\.\d+\.\d+\.\d+|0\.0\.0\.0|::1|host\.docker\.internal|[a-z0-9-]+\.local(host)?|.*\.localhost)$", re.I)
QUIET_HOSTS = re.compile(r"(^|\.)(example\.(com|org|net)|w3\.org|schema\.org|json-schema\.org|xmlns\.com|schemas\.openxmlformats\.org|"
                         r"schemas\.microsoft\.com|purl\.org|localstack\.cloud|test|invalid|local|"
                         r"learn\.microsoft\.com|docs\.microsoft\.com|go\.microsoft\.com|aka\.ms|json\.schemastore\.org|"
                         r"developer\.mozilla\.org|vitejs\.dev|vite\.dev|react\.dev|reactjs\.org|nodejs\.org|npmjs\.com|"
                         r"typescriptlang\.org|typescriptbook\.jp|github\.com|stackoverflow\.com|wikipedia\.org|"
                         r"swagger\.io|openapis\.org|apache\.org|mozilla\.org)$", re.I)  # docs / schema links, not outbound calls
TESTY = re.compile(r"(^|/)(tests?|__tests__|spec|specs|e2e|mocks?|__mocks__|fixtures|stories|docs?|[\w.]*\.Tests?)(/|$)|\.(test|spec|stories)\.|Tests?\.cs$", re.I)
BUILTIN = {"BASE_URL", "DEV", "PROD", "MODE", "SSR", "TZ", "HOME", "PATH", "PWD", "CI", "ASPNETCORE_ENVIRONMENT", "DOTNET_ENVIRONMENT"}


def read(p, n=400_000):
    try:
        return p.read_text(encoding="utf-8-sig", errors="replace")[:n]
    except OSError:
        return ""


def walk(r):
    """Every file under r, skipping dependency / build folders."""
    stack = [r]
    while stack:
        d = stack.pop()
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.is_dir():
                if p.name not in SKIP and not p.is_symlink():
                    stack.append(p)
            elif p.is_file():
                yield p


def busy(port):
    if port < 1024:
        return None  # privileged: cannot be bound by a user process at all — the local env needs another port
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


def classify(key):  # mirrors make_env.py's rules, so the dev sees in advance what will be neutralised
    k = key.upper().replace(":", "_").replace(".", "_").replace("-", "_")
    if re.search(r"(ORIGIN|CORS|ALLOWEDHOSTS|ALLOWED_HOSTS)", k) or k.endswith("_DOMAIN"):
        return "cors/origin"
    if re.search(r"(^|_)(DB|DATABASE|RDS|MYSQL|PG|POSTGRES|MSSQL|REDIS|MONGO|CONNECTIONSTRINGS)(_|$)", k):
        return "db"
    if re.search(r"(URL|URI|ENDPOINT|WEBHOOK|_BASE|_TARGET|_ADDR|_ADDRESS|_DSN|_BROKERS?)$", k):
        return "endpoint"
    if re.search(r"(TOKEN|SECRET|PASSWORD|_KEY$|_KEY_|APIKEY|CREDENTIAL|SERVICE_ACCOUNT|_AUTHORIZATION)", k):
        return "secret"
    if re.search(r"(URL|ENDPOINT|WEBHOOK)", k):
        return "endpoint"
    if k.endswith("PORT"):
        return "port"
    if re.search(r"(_HOST$|_HOST_)", k):
        return "host"
    return "other"


def flat(d, prefix=""):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from flat(v, f"{prefix}{k}:")
    else:
        yield prefix.rstrip(":"), d


def config_keys(p, text):
    """Key names (Section:Key) of a config file; values only to look for addresses / ports, never printed."""
    if p.suffix == ".json":
        t = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        t = re.sub(r"(^|[^:\"])//.*$", r"\1", t, flags=re.M)      # // comments (not inside https://)
        t = re.sub(r",(\s*[}\]])", r"\1", t)                       # trailing commas
        try:
            return dict(flat(json.loads(t, strict=False)))  # strict=False: raw newlines inside strings, as .NET accepts
        except ValueError:
            return None  # caller reports it as a gap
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


def norm(k):  # .NET maps Section:Key to env Section__Key; compare names case-insensitively
    return k.upper().replace("__", ":").replace(".", ":").replace("-", "_")


def deps_of(p, text):
    tags, ver = set(), {}
    name = p.name
    if name == "package.json":
        j = json.loads(text or "{}")
        deps = {**j.get("dependencies", {}), **j.get("devDependencies", {})}
        tags |= {v for k, v in NODE.items() if k in deps}
        tags |= {f"cloud:aws:{k.removeprefix('@aws-sdk/client-')}" for k in deps if k.startswith("@aws-sdk/client-")}
        tags |= {"cloud:azure" for k in deps if k.startswith("@azure/")}
        if j.get("engines", {}).get("node"):
            ver["node (engines)"] = j["engines"]["node"]
        cmds = {k: v for k, v in j.get("scripts", {}).items() if k in ("dev", "start", "start:dev", "serve", "build", "test", "lint", "e2e")}
        return tags | {"lang:node"}, ver, cmds
    if name == "go.mod":
        tags |= {v for k, v in GO.items() if k in text} | {"lang:go"}
        if m := re.search(r"^go (\S+)", text, re.M):
            ver["go"] = m[1]
        return tags, ver, {"go mains": [str(q.parent.relative_to(p.parent)) for q in p.parent.glob("cmd/*/main.go")]}
    if name in ("pyproject.toml", "Pipfile") or name.startswith("requirements"):
        low = text.lower()
        tags |= {v for k, v in PY.items() if re.search(rf"(^|[\s\"'\[,]){re.escape(k)}([\s\[=<>~!;,\"']|$)", low, re.M)} | {"lang:python"}
        if m := re.search(r"requires-python\s*=\s*\"([^\"]+)\"", text):
            ver["python"] = m[1]
        return tags, ver, {}
    if name.endswith(".csproj"):
        refs = " ".join(re.findall(r'(?:Sdk|Include)="([^"]+)"', text))
        tags |= {v for k, v in DOTNET.items() if k in refs} | {"lang:dotnet"}
        if m := re.search(r"<TargetFrameworks?>([^<]+)<", text):
            ver[".NET"] = m[1]
        if "UserSecretsId" in text:
            tags.add("config:user-secrets")
        return tags, ver, {}
    if name in ("pom.xml", "build.gradle", "build.gradle.kts"):
        tags |= {v for k, v in JAVA.items() if k in text} | {"lang:jvm"}
        if m := re.search(r"<java\.version>([^<]+)<|sourceCompatibility\s*=\s*['\"]?([\w.]+)|JavaVersion\.VERSION_(\w+)", text):
            ver["java"] = next(g for g in m.groups() if g)
        return tags, ver, {}
    for f, tag in (("Gemfile", "lang:ruby"), ("composer.json", "lang:php"), ("Cargo.toml", "lang:rust"), ("pubspec.yaml", "mobile:flutter")):
        if name == f:
            tags.add(tag)
            for k, v in (("rails", "be:rails"), ("laravel/framework", "be:laravel"), ("actix-web", "be:actix"), ("axum", "be:axum")):
                if k in text:
                    tags.add(v)
    return tags, ver, {}


def inspect(repo):
    r = Path(repo).resolve()
    info = {"repo": str(r), "stack": [], "packages": {}, "versions": {}, "env": {}, "config": {}, "ports": {}, "compose": {},
            "ci": {}, "lint": [], "existing_e2e": []}
    all_files = [p for p in walk(r) if "e2e-playwright" not in p.relative_to(r).parts]  # our own tests package is not the app
    rel = lambda p: str(p.relative_to(r))
    stack, ports, keys, cfg_vals = set(), {}, {}, {}
    # packages (monorepo-aware)
    for p in all_files:
        if (p.name in MANIFESTS or p.suffix == ".csproj") and len(p.relative_to(r).parts) <= 5:
            tags, ver, cmds = deps_of(p, read(p))
            stack |= tags
            pkg = rel(p.parent) or "."
            e = info["packages"].setdefault(pkg, {"manifests": [], "stack": set(), "commands": {}})
            e["manifests"].append(p.name); e["stack"] |= tags; e["commands"].update(cmds)
            for k, v in ver.items():
                info["versions"][f"{k} — {rel(p)}"] = v
            for name, cmd in cmds.items():
                for v in re.findall(r"(?:--port[ =]|-p |PORT=)(\d{2,5})", str(cmd)):
                    ports[f"{pkg} {name}: {v}"] = int(v)
    for pkg in info["packages"].values():
        pkg["stack"] = sorted(pkg["stack"])
    for p in all_files:
        n, rp = p.name, rel(p)
        if n == ".nvmrc":
            info["versions"][f"node — {rp}"] = read(p).strip()
        elif n == ".python-version":
            info["versions"][f"python — {rp}"] = read(p).strip()
        elif n == "global.json" and (m := re.search(r'"version"\s*:\s*"([^"]+)"', read(p))):
            info["versions"][f".NET sdk — {rp}"] = m[1]
        elif n.startswith("Dockerfile"):
            t = read(p)
            for img in re.findall(r"^FROM\s+(\S+)", t, re.M):
                if re.match(r"(node|python|golang|mcr\.microsoft\.com/dotnet|eclipse-temurin|openjdk|ruby|php)", img):
                    info["versions"][f"image — {rp}"] = img
            for v in re.findall(r"^EXPOSE\s+(\d{2,5})", t, re.M) + re.findall(r"--port[\"', =]+(\d{2,5})", t):
                ports[f"{rp} EXPOSE/--port {v}"] = int(v)
        elif re.match(r"\.env", n) or n.endswith(".env"):
            for k in KV.findall(read(p)):
                keys.setdefault(k, set()).add(rp)
            for k, v in re.findall(r"^\s*([A-Z0-9_]*PORT)\s*=\s*['\"]?(\d{2,5})", read(p), re.M):
                ports[f"{k}={v} ({rp})"] = int(v)
    # config files (key names; values only scanned for ports / addresses)
    cfg_files = sorted({q for g in CONFIG_GLOBS for q in r.glob(f"**/{g}") if not SKIP & set(q.relative_to(r).parts) and q.is_file()})
    info["unparsed_config"] = []
    for p in cfg_files:
        t = read(p)
        if p.name == "launchSettings.json":  # dev launch profiles: only their ports matter
            for v in re.findall(r"localhost:(\d{2,5})", t):
                ports[f"{rel(p)} applicationUrl {v}"] = int(v)
            continue
        ck = config_keys(p, t)
        if ck is None:
            info["unparsed_config"].append(rel(p)); continue
        info["config"][rel(p)] = len(ck)
        for k, v in ck.items():
            if k != "$schema":
                keys.setdefault(k, set()).add(rel(p)); cfg_vals[f"{rel(p)}:{k}"] = str(v)
    groups = {}
    for k in sorted(keys):
        groups.setdefault(classify(k), []).append(k)
    info["env"] = {"files": sorted({f for v in keys.values() for f in v}), "keys_by_rule": groups}
    for tag, dflt in (("fe:vite", 5173), ("fe:next", 3000), ("fe:nuxt", 3000)):
        if tag in stack and not any(tag in pkg["stack"] and pkg["commands"] and any("port" in str(c) for c in pkg["commands"].values())
                                    for pkg in info["packages"].values()):
            ports[f"{tag} default"] = dflt
    info["ports"] = {k: {True: "BUSY", False: "free", None: "privileged (<1024) — override"}[busy(v)] for k, v in ports.items()}
    for p in all_files:
        rp = rel(p)
        if re.search(r"(^|/)(docker-)?compose[\w.-]*\.ya?ml$", rp) and len(p.relative_to(r).parts) <= 3:
            info["compose"][rp] = re.findall(r"^\s+image:\s*(\S+)", read(p), re.M)
        elif re.search(r"^\.github/workflows/.+\.ya?ml$|(^|/)\.gitlab-ci\.yml$|azure-pipelines[\w.-]*\.yml$|Jenkinsfile$", rp):
            t = read(p)
            if m := re.search(r"(node|python|go|dotnet|java)-version:\s*['\"]?([\w.x]+)", t):
                info["versions"][f"{m[1]} — {rp}"] = m[2]
            info["ci"][rp] = sorted(set(re.findall(r"(?:npm|yarn|pnpm) (?:run )?(?:build|test|lint)[\w:-]*|go (?:build|test|vet)"
                                                    r"|dotnet (?:build|test|publish)|mvn \w+|gradlew? \w+|pytest|tox", t)))
        elif re.match(r"(\.?eslint|\.golangci|\.flake8|ruff\.toml|\.editorconfig$|stylecop)", p.name) and len(p.relative_to(r).parts) <= 3:
            info["lint"].append(rp)
        elif re.match(r"(playwright|cypress)\.config\.", p.name):
            info["existing_e2e"].append(rp)
    ts = [p for p in all_files if p.name == "tsconfig.json" and len(p.relative_to(r).parts) <= 3]
    info["tsconfig"] = {}
    for p in ts:
        t = read(p)
        inc = re.search(r'"include"\s*:\s*\[([^\]]*)\]', t)
        exc = re.search(r'"exclude"\s*:\s*\[([^\]]*)\]', t)
        info["tsconfig"][rel(p)] = {"include": inc[1].strip() if inc else None, "exclude": exc[1].strip() if exc else None,
                                    "takes_tests_dir": bool(inc and re.search(r'"\*\*/\*', inc[1])) and not (exc and "e2e-playwright" in exc[1])}
    info["stack"] = sorted(stack)
    scan_code(r, all_files, info, keys, cfg_vals)
    info["gaps"] = gaps(r, info)
    return info


def scan_code(r, all_files, info, declared, cfg_vals):
    """Config keys read in code but declared nowhere; hard-coded addresses in app source and config values."""
    used, hosts, exts, n = {}, {}, {}, 0
    known = {norm(k) for k in declared}

    def hit(addr, where):
        h = addr.lower()
        bare = re.sub(r"^\w[\w+.-]*://", "", h).split(":")[0]
        if not LOCAL.match(bare) and not QUIET_HOSTS.search(bare):
            c = hosts.setdefault(h, [0, where]); c[0] += 1

    for p in all_files:
        rp = str(p.relative_to(r))
        exts[p.suffix] = exts.get(p.suffix, 0) + 1
        if p.suffix not in SRC or p.stat().st_size > 400_000 or TESTY.search(rp):
            continue
        n += 1
        t = read(p)
        for m in ENV_USE.finditer(t):
            k = next(g for g in m.groups() if g)
            used.setdefault(k, rp)
        if p.suffix == ".py":
            for body in PYDANTIC.findall(t):  # pydantic-settings: each field is read from the env var of the same name
                for f in PYFIELD.findall(body):
                    used.setdefault(f.upper(), rp)
        for scheme, h in ADDR.findall(t):
            hit(f"{scheme.lower()}://{h}" if scheme.lower() not in ("http", "https") else h, rp)
        for h, port in HOSTPORT.findall(t):
            hit(f"{h}:{port}", rp)
    for where, v in cfg_vals.items():  # config files: URLs, DSNs, host:port values
        for scheme, h in ADDR.findall(v):
            hit(f"{scheme.lower()}://{h}" if scheme.lower() not in ("http", "https") else h, where.split(":")[0])
        if m := re.match(r"^['\"]?([a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)+\.[a-z]{2,}):(\d{2,5})['\"]?$", v.strip(), re.I):
            hit(f"{m[1]}:{m[2]}", where.split(":")[0])
    info["code"] = {
        "source_files": n,
        "env_read_not_declared": {k: f for k, f in sorted(used.items())
                                  if norm(k) not in known and not k.startswith(("NODE_", "npm_")) and k not in BUILTIN},
        "hardcoded_hosts": dict(sorted(hosts.items(), key=lambda x: -x[1][0])[:25]),
        "unscanned_languages": {e: c for e, c in exts.items() if e in (".m", ".mm", ".cpp", ".c", ".lua", ".pl", ".groovy") and c >= 3},
    }


ALWAYS = ["auth / entry: how a user gets in (login, token header, signed URL params, SSO, webview params)",
          "device / webview guards and native bridges",
          "the feature's own screens, endpoints and tables",
          "outbound calls whose target is built in code or read from DB / parameter store / vault (not from env or config)",
          "notification channels (mail, chat, SMS, push) and what an empty config does",
          "batch / job runner, queues and their consumers, test accounts, reference data the code needs"]


def gaps(r, i):
    g = []
    roles = {t.split(":")[0] for t in i["stack"]}
    if not roles & {"be", "fe", "mobile", "desktop", "server"}:
        g.append("no framework recognised — find what serves the app, its start command and port by hand")
    langs = {t for t in i["stack"] if t.startswith("lang:")}
    vers = " ".join(f"{k} {v}" for k, v in i["versions"].items()).lower()
    for lang, word in (("lang:node", "node"), ("lang:python", "python"), ("lang:dotnet", ".net"), ("lang:jvm", "java"), ("lang:go", "go")):
        if lang in langs and word not in vers:
            g.append(f"{lang.split(':')[1]}: no runtime version declared — ask or use the team's version")
    if not roles & {"db"} and (i["env"]["keys_by_rule"].get("db") or any(i["compose"].values())):
        g.append("DB keys or compose services exist but no known DB driver — find the engine and client by hand")
    if i["unparsed_config"]:
        g.append(f"config files detect could not parse (keys unknown) — read them by hand: {', '.join(i['unparsed_config'])}")
    if not i["env"]["files"]:
        g.append("no env or config files — every key comes from code; use the 'read in code' list below as the key list")
    if not i["ports"]:
        g.append("no port found — read the start command / framework config for the app port")
    if "config:user-secrets" in i["stack"]:
        g.append(".NET user-secrets in use: real values live outside the repo (~/.microsoft/usersecrets) — the local env must override every key they set")
    if any(t.startswith("rpc:grpc") for t in i["stack"]):
        g.append("gRPC: targets are host:port, not URLs — point every *_TARGET / *_ADDR at a local server or stub in the overrides")
    if any(t.startswith("mq:") for t in i["stack"]):
        g.append("message queue client found — brokers must be local (compose) or stubbed; check every topic/queue the feature uses")
    if i["code"]["env_read_not_declared"]:
        ks = list(i["code"]["env_read_not_declared"])
        g.append(f"{len(ks)} config keys read in code but declared in no env/config file (make_env cannot neutralise them; the code "
                 f"default is used) — add each to the overrides with a local/dead value: {', '.join(ks[:30])}{f' … (all {len(ks)} in --json output)' if len(ks) > 30 else ''}")
    if i["code"]["hardcoded_hosts"]:
        hs = [f"{h} ({c}×, {f})" for h, (c, f) in list(i["code"]["hardcoded_hosts"].items())[:12]]
        g.append(f"hard-coded addresses in app source / config (env cannot redirect them; check each is never reached in a test run, or stub it): {'; '.join(hs)}")
    if i["code"]["unscanned_languages"]:
        g.append(f"source in languages detect does not scan {i['code']['unscanned_languages']} — read their config / env access by hand")
    for p, t in i["tsconfig"].items():
        if t["takes_tests_dir"]:
            g.append(f"{p}: include takes every .ts file — the build would type-check tests/e2e-playwright; propose an exclude")
    if len(i["packages"]) > 1:
        g.append(f"{len(i['packages'])} packages: confirm which ones are part of the app under test (others: ignore)")
    return g


def summary(i):
    out = [f"## {i['repo']}", f"- stack: {', '.join(i['stack']) or '?'}"]
    if len(i["packages"]) > 1:
        for pkg, e in i["packages"].items():
            out.append(f"  - package {pkg}: {', '.join(e['stack'])}" + (f" · commands {json.dumps(e['commands'], ensure_ascii=False)}" if e["commands"] else ""))
    elif i["packages"]:
        e = next(iter(i["packages"].values()))
        if e["commands"]:
            out.append(f"- commands: {json.dumps(e['commands'], ensure_ascii=False)}")
    if i["versions"]:
        out.append(f"- runtime versions: {i['versions']}")
    if i["config"]:
        out.append(f"- config files (keys): {i['config']}")
    for rule, ks in i["env"]["keys_by_rule"].items():
        out.append(f"- keys {rule} ({len(ks)}): {', '.join(ks[:25])}{' …' if len(ks) > 25 else ''}")
    for k in ("ports", "compose", "ci"):
        if i[k]:
            out.append(f"- {k}: {i[k]}")
    if i["tsconfig"]:
        out.append(f"- tsconfig: {i['tsconfig']}")
    for k in ("lint", "existing_e2e"):
        if i[k]:
            out.append(f"- {k}: {i[k][:10]}")
    out.append("\n### Gaps — detect could not settle these; check each in the code before the confirmation table")
    out += [f"- [ ] {x}" for x in i["gaps"]] or ["- (none found by detect)"]
    out += [f"- [ ] always by hand: {x}" for x in ALWAYS]
    return "\n".join(out)


def main(argv):
    out = None
    if "--json" in argv:
        k = argv.index("--json"); out = argv[k + 1]; del argv[k:k + 2]
    res = [inspect(a) for a in argv]
    print("\n\n".join(summary(i) for i in res))
    if out:
        Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=sorted), encoding="utf-8")
        print(f"\njson: {Path(out).resolve()}")
    return res


if __name__ == "__main__":
    main(sys.argv[1:])
