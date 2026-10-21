"""Run: uv run python tests/test_detect.py"""
import contextlib, io, json, socket, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import detect


def main():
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
                                      f"ALLOWED_ORIGINS=http://x\nDB_PORT={port}\nAPP_PORT=80\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            [i] = detect.main([str(r)])
    text = out.getvalue()
    g = i["env"]["keys_by_rule"]
    assert "supersecretvalue" not in text and "idp.real" not in text, text          # key names only, never values
    assert g["secret"] == ["API_SECRET"] and g["endpoint"] == ["TOKEN_ENDPOINT_URL"] and g["cors/origin"] == ["ALLOWED_ORIGINS"], g
    assert "CB_RDS_DATABASE" in g["db"], g
    assert i["ports"][f"DB_PORT={port} (.env.local)"] == "BUSY" and i["ports"]["APP_PORT=80 (.env.local)"].startswith("privileged"), i["ports"]
    assert {"fe:next", "db:postgres", "cloud:aws:s3"} <= set(i["stack"]) and i["versions"]["node (engines) — package.json"] == ">=20"
    assert i["tsconfig"]["tsconfig.json"]["takes_tests_dir"] and "propose an exclude" in text
    # gaps: a key the code reads that no env file declares, and a hard-coded host; tests and Vite builtins ignored
    assert i["code"]["env_read_not_declared"] == {"PAYMENT_API_URL": "src/pay.ts"}, i["code"]["env_read_not_declared"]
    assert list(i["code"]["hardcoded_hosts"]) == ["api.realpay.com"], i["code"]["hardcoded_hosts"]
    assert any("PAYMENT_API_URL" in g for g in i["gaps"]) and any("api.realpay.com" in g for g in i["gaps"])
    assert "### Gaps" in text and "always by hand: auth / entry" in text
    polyglot()
    print("ok")


def polyglot():
    """.NET API + Spring service + Python/gRPC service + Vite web in one monorepo."""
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
    (jv / "src/main/Orders.java").write_text('String k = System.getenv("ORDERS_SIGNING_KEY");')
    py = r / "services/infer"; py.mkdir(parents=True)
    (py / "requirements.txt").write_text("fastapi==0.1\ngrpcio==1.0\nasyncpg==0.1\npydantic-settings==2\n")
    (py / "settings.py").write_text("class Settings(BaseSettings):\n    model_name: str = 'x'\n    grpc_target: str = 'infer.vendor-api.com:50051'\n")
    (py / "Dockerfile").write_text('FROM python:3.12-slim\nEXPOSE 50051\nCMD ["uvicorn", "app:app", "--port", "8001"]\n')
    with contextlib.redirect_stdout(io.StringIO()) as out:
        [i] = detect.main([str(r)])
    text = out.getvalue()
    st = set(i["stack"])
    assert {"be:aspnet", "db:mssql", "lang:dotnet", "be:spring", "db:postgres", "lang:jvm", "be:fastapi", "rpc:grpc",
            "config:pydantic-settings", "config:user-secrets"} <= st, st
    assert len(i["packages"]) == 3, i["packages"]
    assert "s3cr3t" not in text and "Server=db" not in text                                   # names only, never values
    assert "ConnectionStrings:Main" in i["env"]["keys_by_rule"]["db"] and "ClientSecret" in i["env"]["keys_by_rule"]["secret"]
    assert "PaymentApiUrl" in i["env"]["keys_by_rule"]["endpoint"]                           # lenient JSON: comment, trailing comma, raw newline
    hosts = i["code"]["hardcoded_hosts"]
    assert {"pay.vendor-api.com", "amqp://mq.vendor-api.com", "infer.vendor-api.com:50051"} <= set(hosts), hosts
    nd = i["code"]["env_read_not_declared"]
    assert {"FEATURE_TOKEN", "ORDERS_SIGNING_KEY", "MODEL_NAME", "GRPC_TARGET"} <= set(nd) and "PaymentApiUrl" not in nd, nd
    assert any("5199" in k for k in i["ports"]) and any("50051" in k for k in i["ports"]) and any("8001" in k for k in i["ports"])
    assert any(".NET user-secrets" in g for g in i["gaps"]) and any("gRPC" in g for g in i["gaps"])
    assert not any("dotnet: no runtime" in g or "jvm: no runtime" in g for g in i["gaps"]), i["gaps"]


if __name__ == "__main__":
    main()
