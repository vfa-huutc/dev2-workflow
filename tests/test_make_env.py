"""Run: python3 -B tests/test_make_env.py"""
import contextlib, io, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "templates" / "stack"))
import make_env


def main():
    rules()
    d = Path(tempfile.mkdtemp())
    (d / ".env.example").write_text("APP_PORT=80\nFOLIO_BASE_URL=https://real.example/api\nJWT_SECRET_KEY=abc def\nNOTIFY=chatwork\nSMS_API_TOKEN=t\nHOOK_WEBHOOK_AUTHORIZATION=x\nINVITE_LINK_BASE=https://real.example/i\nGA_SERVICE_ACCOUNT_FILE=/k.json\nMAIL_HOST=smtp.real.example\nDIGITAL_TOKEN_ENDPOINT_URL=https://idp.example/token\nCB_RDS_DATABASE=app\n"
                                    "ALLOWED_ORIGINS=*\nCOOKIE_DOMAIN=real.example\nGRPC_TARGET=infer.real:50051\nKAFKA_BROKERS=b1.real:9092,b2.real:9092\nDB_DSN=host=db.real port=5432\nMAIL_FROM_ADDRESS=noreply@real.example\nSMTP_PASS=p\nSENDGRID_APIKEY=sg\nFLAG_X=postgres://db.real/x\nRETRIES=3\n")
    (d / ".env.dev").write_text("URL_SMS=https://sms.example\nK_NOTI_URL=https://noti.example\nAPP_PORT=3000\nREAL_ONLY_FLAG=1\n")
    (d / "ov.env").write_text("APP_PORT=3020\nNOTIFY=none\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        make_env.build(d / ".env.example", [d / ".env.dev", d / "missing"], d / "ov.env", d / "out.env")
    env, text = make_env.parse(d / "out.env"), (d / "out.env").read_text()
    assert env["APP_PORT"] == "3020" and env["NOTIFY"] == "none"                       # overrides win
    assert env["FOLIO_BASE_URL"] == env["URL_SMS"] == env["K_NOTI_URL"] == make_env.DEAD   # endpoints dead, incl. real-only keys
    assert env["SMS_API_TOKEN"] == "" and env["REAL_ONLY_FLAG"] == ""                    # secrets empty; real values never copied
    assert env["HOOK_WEBHOOK_AUTHORIZATION"] == env["GA_SERVICE_ACCOUNT_FILE"] == ""          # secret wins over WEBHOOK
    assert env["DIGITAL_TOKEN_ENDPOINT_URL"] == make_env.DEAD                            # URL by its tail, not a secret
    assert env["CB_RDS_DATABASE"] == "app"                                               # DATABASE is not a URL (_BASE rule)
    assert env["MAIL_HOST"] == "127.0.0.1"                                               # a host, not a URL
    assert env["INVITE_LINK_BASE"] == make_env.DEAD                                      # real URL value, plain name
    assert env["JWT_SECRET_KEY"] == make_env.local_key("JWT_SECRET_KEY") and len(env["JWT_SECRET_KEY"]) == 64                            # own signing keys: local value
    assert env["ALLOWED_ORIGINS"] == make_env.LOCAL_ORIGIN and env["COOKIE_DOMAIN"] == "localhost"                                     # cors: never * or a real domain
    assert env["GRPC_TARGET"] == env["KAFKA_BROKERS"] == make_env.DEAD_HOSTPORT and env["DB_DSN"] == env["FLAG_X"] == make_env.DEAD  # host:port targets; any-scheme real URL
    assert env["MAIL_FROM_ADDRESS"] == "qa@localhost" and env["SMTP_PASS"] == env["SENDGRID_APIKEY"] == ""
    assert "real" not in text.replace("REAL_ONLY_FLAG", ""), text                        # nothing of the real world survives
    assert "# copied as-is from the example" in text and text.count("check them: CB_RDS_DATABASE, RETRIES\n") == 1, text   # verbatim keys listed
    assert "cors/origin keys set to a localhost value" in out.getvalue() and "2 copied as-is" in out.getvalue(), out.getvalue()
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:9"
    (d / "ov0.env").write_text("BAD_PORT=70000\nLOW_PORT=80\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        make_env.build(d / ".env.example", [], d / "ov0.env", d / "out0.env")           # no OverflowError, no EACCES guess
    assert "WARN BAD_PORT=70000 is not a valid port" in out.getvalue() and "WARN LOW_PORT=80 is a privileged port" in out.getvalue(), out.getvalue()
    import socket
    with socket.socket() as busy:  # a port already in use is reported
        busy.bind(("127.0.0.1", 0)); busy.listen(); port = busy.getsockname()[1]
        (d / "ov2.env").write_text(f"DB_PORT={port}\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            make_env.build(d / ".env.example", [], d / "ov2.env", d / "out2.env")
    assert f"WARN DB_PORT={port} is already in use" in out.getvalue(), out.getvalue()
    # config-file apps: .NET appsettings / Spring application.yml keys are overridden through env (stdlib parser, no plugin import)
    (d / "appsettings.json").write_text('{"ConnectionStrings": {"Main": "Server=x"}, "PaymentApiUrl": "https://pay.real/v2", // c\n'
                                        '"ClientSecret": "s", "APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=1", "Retries": 3,}')
    (d / "application.yml").write_text("billing:\n  base-url: https://bill.real\nspring:\n  datasource:\n    url: jdbc:x\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        make_env.build(None, [], None, d / "out3.env", [d / "appsettings.json", d / "application.yml"])
    env3 = make_env.parse(d / "out3.env")
    assert env3["PaymentApiUrl"] == env3["BILLING_BASEURL"] == make_env.DEAD and env3["ClientSecret"] == "", env3
    assert env3["APPLICATIONINSIGHTS_CONNECTION_STRING"] == "" and "Retries" not in env3
    assert "WARN ConnectionStrings__Main" in out.getvalue() and "WARN SPRING_DATASOURCE_URL" in out.getvalue(), out.getvalue()
    print("ok")


def rules():
    """ENV_RULES is the one table detect.py reports by: the listed keys must land where the setup skill says."""
    c = make_env.classify
    want = {"GRPC_TARGET": "endpoint", "KAFKA_BROKERS": "endpoint", "REDIS_ADDR": "endpoint", "DB_DSN": "endpoint", "DB_HOSTS": "endpoint",
            "SENDGRID_APIKEY": "secret", "SMTP_PASS": "secret", "db_password": "secret", "DB_PWD": "secret", "PRIVATE_KEY": "secret",
            "ALLOWED_ORIGINS": "cors", "CORS_ORIGIN": "cors", "CORS": "cors", "ALLOWED_HOSTS": "cors", "COOKIE_DOMAIN": "cors",
            "CORS_MAX_AGE": "other", "BYPASS": "other", "RETRIES": "other",
            "DB_HOST": "host", "REDIS_HOST": "host", "DB_PORT": "port", "DB_NAME": "db", "CB_RDS_DATABASE": "db",
            "spring.datasource.url": "db", "ConnectionStrings:Main": "db", "SPRING_DATASOURCE_PASSWORD": "db",
            "PaymentApiUrl": "endpoint", "TOKEN_ENDPOINT_URL": "endpoint", "WEBHOOK_AUTHORIZATION": "secret", "DATABASE_URL": "endpoint",
            "APPLICATIONINSIGHTS_CONNECTION_STRING": "secret", "JWT_SECRET_KEY": "secret"}
    got = {k: c(k) for k in want}
    assert got == want, {k: (got[k], want[k]) for k in want if got[k] != want[k]}
    assert make_env.neutral("ALLOWED_ORIGINS", "*") == (make_env.LOCAL_ORIGIN, True) and make_env.neutral("DB_NAME", "app") == ("app", False)
    assert make_env.neutral("REDIS_ADDR", "r.real:6379") == (make_env.DEAD_HOSTPORT, True) and make_env.neutral("X", "redis://localhost:6379") == ("redis://localhost:6379", False)
    assert make_env.port_state(70000) == "invalid" and make_env.port_state(0) == "invalid" and make_env.port_state(443) == "privileged"
    assert make_env.lenient_json('{ // c\n "a": [1,], }') == {"a": [1]}


if __name__ == "__main__":
    main()
