"""Run: python3 -B tests/test_detect.py"""
import contextlib, io, json, socket, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "templates" / "stack"))
import detect, make_env


def main():
    rules()
    r = Path(tempfile.mkdtemp())
    (r / "package.json").write_text(json.dumps({"scripts": {"dev": "next dev"}, "dependencies": {"next": "15", "pg": "8", "@aws-sdk/client-s3": "3"},
                                                "engines": {"node": ">=20"}}))
    (r / "tsconfig.json").write_text('{"include": ["next-env.d.ts", "**/*.ts"], "exclude": ["node_modules"]}')
    (r / "src").mkdir(); (r / "src/__tests__").mkdir()
    (r / "src/pay.ts").write_text("const u = process.env.PAYMENT_API_URL ?? 'https://api.realpay.com/v1';\n"
                                  "const k = process.env.API_SECRET; const b = import.meta.env.BASE_URL;\n")
    (r / "src/__tests__/pay.spec.ts").write_text("process.env.ONLY_IN_TEST = 'x'; fetch('https://only-in-test.com/')\n")
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0)); busy.listen(); port = busy.getsockname()[1]
        (r / ".env.local").write_text(f"API_SECRET=supersecretvalue\nTOKEN_ENDPOINT_URL=https://idp.real/x\nCB_RDS_DATABASE=app\n"
                                      f"ALLOWED_ORIGINS=http://x\nDB_PORT={port}\nAPP_PORT=80\nWEIRD_PORT=70000\n"
                                      f"GRPC_TARGET=infer.real:50051\nKAFKA_BROKERS=b.real:9092\nREDIS_ADDR=r.real:6379\nDB_DSN=host=db.real\n"
                                      f"SENDGRID_APIKEY=sg\nSMTP_PASS=p\ndb_password=p\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            [i] = detect.main([str(r), "--json", str(r / "detect.json")])  # flag after the repos
    text = out.getvalue() + (r / "detect.json").read_text()
    g = i["env"]["keys_by_rule"]
    assert "supersecretvalue" not in text and "idp.real" not in text, text          # key names only, never values
    assert g["secret"] == ["API_SECRET", "SENDGRID_APIKEY", "SMTP_PASS", "db_password"], g
    assert g["endpoint"] == ["DB_DSN", "GRPC_TARGET", "KAFKA_BROKERS", "REDIS_ADDR", "TOKEN_ENDPOINT_URL"] and g["cors"] == ["ALLOWED_ORIGINS"], g
    assert "CB_RDS_DATABASE" in g["db"] and g["port"] == ["APP_PORT", "DB_PORT", "WEIRD_PORT"], g
    assert i["ports"][f"DB_PORT={port} (.env.local)"] == "BUSY" and i["ports"]["APP_PORT=80 (.env.local)"].startswith("privileged"), i["ports"]
    assert i["ports"]["WEIRD_PORT=70000 (.env.local)"].startswith("invalid") and any("outside 1..65535" in x for x in i["gaps"])   # no OverflowError
    assert {"fe:next", "db:postgres", "cloud:aws:s3"} <= set(i["stack"]) and i["versions"]["node (engines) — package.json"] == ">=20"
    assert i["tsconfig"]["tsconfig.json"]["takes_tests_dir"] and "propose an exclude" in text
    # gaps: a key the code reads that no env file declares, and a hard-coded host (redacted); tests and Vite builtins ignored
    assert i["code"]["env_read_not_declared"] == {"PAYMENT_API_URL": "src/pay.ts"}, i["code"]["env_read_not_declared"]
    assert i["code"]["hardcoded_hosts"] == {"<redacted host 1>": [1, "src/pay.ts"]} and "realpay" not in text, i["code"]["hardcoded_hosts"]
    assert any("PAYMENT_API_URL" in g for g in i["gaps"]) and any("<redacted host 1> (1×, src/pay.ts)" in g for g in i["gaps"])
    assert "### Gaps" in text and "always by hand: auth / entry" in text
    polyglot()
    print("ok")


def rules():
    """One rule table for detect and make_env; argv guard."""
    assert detect.classify is make_env.classify and detect.config_keys is make_env.config_keys and detect.port_state is make_env.port_state
    assert detect.classify("ConnectionStrings:Main") == "db" and detect.classify("billing:base-url") == "endpoint"
    assert make_env.lenient_json('{ // c\n "a": [1,], /* x */ "b": "l1\nl2", }') == {"a": [1], "b": "l1\nl2"}
    assert make_env.port_state(70000) == "invalid" and make_env.port_state(0) == "invalid" and make_env.port_state(80) == "privileged"
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            detect.main(["--json"]); raise AssertionError("--json without a value must be rejected")
        except SystemExit as e:
            assert e.code == 2


def polyglot():
    """.NET API + Spring service + Python/gRPC service + Vite web (commented package.json) + a broken manifest in one monorepo."""
    r = Path(tempfile.mkdtemp())
    api = r / "src/Shop.Api"; api.mkdir(parents=True)
    (api / "Shop.Api.csproj").write_text('<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><TargetFramework>net8.0</TargetFramework>'
                                         '<UserSecretsId>x</UserSecretsId></PropertyGroup><ItemGroup>'
                                         '<PackageReference Include="Microsoft.EntityFrameworkCore.SqlServer" /></ItemGroup></Project>')
    (api / "appsettings.json").write_text('{ // comment\n "ConnectionStrings": {"Main": "Server=db.corp.example.net;"},\n'
                                          ' "PaymentApiUrl": "https://pay.vendor-api.com/v2", "ClientSecret": "s3cr3t",\n'
                                          ' "Allow": "a\nb", }')
    (api / "Program.cs").write_text('var u = builder.Configuration["PaymentApiUrl"]; var t = Environment.GetEnvironmentVariable("FEATURE_TOKEN");')
    (api / "Properties").mkdir(); (api / "Properties/launchSettings.json").write_text('{"profiles":{"http":{"applicationUrl":"http://localhost:5199"}}}')
    jv = r / "services/orders"; (jv / "src/main/resources").mkdir(parents=True)
    (jv / "pom.xml").write_text("<dependency>spring-boot-starter-web</dependency><dependency>postgresql</dependency><java.version>21</java.version>")
    (jv / "src/main/resources/application.yml").write_text("spring:\n  datasource:\n    url: jdbc:postgresql://pg.corp.example.net:5432/o\n"
                                                           "billing:\n  base-url: amqp://mq.vendor-api.com\n")
    (jv / "src/main/Orders.java").write_text('String k = System.getenv("ORDERS_SIGNING_KEY"); String b = "kafka://kafka-broker.svc";')
    (r / "docker-compose.yml").write_text("services:\n  kafka-broker.svc:\n    image: bitnami/kafka\n")
    py = r / "services/infer"; py.mkdir(parents=True)
    (py / "requirements.txt").write_text("fastapi==0.1\ngrpcio==1.0\nasyncpg==0.1\npydantic-settings==2\n")
    (py / "settings.py").write_text("class Settings(BaseSettings):\n    model_name: str = 'x'\n    grpc_target: str = 'infer.vendor-api.com:50051'\n")
    (py / "Dockerfile").write_text('FROM python:3.12-slim\nEXPOSE 50051\nCMD ["uvicorn", "app:app", "--port", "8001"]\n')
    web = r / "services/web"; web.mkdir(); (web / "package.json").write_text('{ // editor comment\n "dependencies": {"vite": "5",},\n}')
    broken = r / "services/broken"; broken.mkdir(); (broken / "package.json").write_text('{"dependencies": {')
    with contextlib.redirect_stdout(io.StringIO()) as out:
        [i] = detect.main([str(r)])
    text = out.getvalue() + json.dumps(i, default=sorted)
    st = set(i["stack"])
    assert {"be:aspnet", "db:mssql", "lang:dotnet", "be:spring", "db:postgres", "lang:jvm", "be:fastapi", "rpc:grpc",
            "config:pydantic-settings", "config:user-secrets", "fe:vite"} <= st, st                  # lenient package.json parsed
    assert len(i["packages"]) == 5 and i["unparsed_config"] == ["services/broken/package.json"], (i["packages"], i["unparsed_config"])
    assert any("services/broken/package.json" in g for g in i["gaps"])
    assert "s3cr3t" not in text and "Server=db" not in text                                   # names only, never values
    assert "ConnectionStrings:Main" in i["env"]["keys_by_rule"]["db"] and "ClientSecret" in i["env"]["keys_by_rule"]["secret"]
    assert "PaymentApiUrl" in i["env"]["keys_by_rule"]["endpoint"]                           # lenient JSON: comment, trailing comma, raw newline
    assert "spring:datasource:url" in i["env"]["keys_by_rule"]["db"] and "billing:base-url" in i["env"]["keys_by_rule"]["endpoint"]
    hosts = i["code"]["hardcoded_hosts"]
    assert "vendor-api" not in text and "corp.example" not in text, text                     # hosts in values never printed
    assert len([h for h in hosts if "<redacted host " in h]) == 3 and any(h.endswith(":50051") for h in hosts), hosts
    assert any(h.startswith("amqp://<redacted host") for h in hosts) and "kafka://kafka-broker.svc" in hosts, hosts  # compose service kept
    nd = i["code"]["env_read_not_declared"]
    assert {"FEATURE_TOKEN", "ORDERS_SIGNING_KEY", "MODEL_NAME", "GRPC_TARGET"} <= set(nd) and "PaymentApiUrl" not in nd, nd
    assert any("5199" in k for k in i["ports"]) and any("50051" in k for k in i["ports"]) and any("8001" in k for k in i["ports"])
    assert any(".NET user-secrets" in g for g in i["gaps"]) and any("gRPC" in g for g in i["gaps"])
    assert not any("dotnet: no runtime" in g or "jvm: no runtime" in g for g in i["gaps"]), i["gaps"]


if __name__ == "__main__":
    main()
