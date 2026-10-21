"""Run: uv run python tests/test_make_env.py"""
import contextlib, io, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "templates" / "stack"))
import make_env


def main():
    d = Path(tempfile.mkdtemp())
    (d / ".env.example").write_text("APP_PORT=80\nFOLIO_BASE_URL=https://real.example/api\nJWT_SECRET_KEY=abc def\nNOTIFY=chatwork\nSMS_API_TOKEN=t\nHOOK_WEBHOOK_AUTHORIZATION=x\nINVITE_LINK_BASE=https://real.example/i\nGA_SERVICE_ACCOUNT_FILE=/k.json\nMAIL_HOST=smtp.real.example\nDIGITAL_TOKEN_ENDPOINT_URL=https://idp.example/token\nCB_RDS_DATABASE=app\n")
    (d / ".env.dev").write_text("URL_SMS=https://sms.example\nK_NOTI_URL=https://noti.example\nAPP_PORT=3000\nREAL_ONLY_FLAG=1\n")
    (d / "ov.env").write_text("APP_PORT=3020\nNOTIFY=none\n")
    with contextlib.redirect_stdout(io.StringIO()):
        make_env.build(d / ".env.example", [d / ".env.dev", d / "missing"], d / "ov.env", d / "out.env")
    env = make_env.parse(d / "out.env")
    assert env["APP_PORT"] == "3020" and env["NOTIFY"] == "none"                       # overrides win
    assert env["FOLIO_BASE_URL"] == env["URL_SMS"] == env["K_NOTI_URL"] == make_env.DEAD   # endpoints dead, incl. real-only keys
    assert env["SMS_API_TOKEN"] == "" and env["REAL_ONLY_FLAG"] == ""                    # secrets empty; real values never copied
    assert env["HOOK_WEBHOOK_AUTHORIZATION"] == env["GA_SERVICE_ACCOUNT_FILE"] == ""          # secret wins over WEBHOOK
    assert env["DIGITAL_TOKEN_ENDPOINT_URL"] == make_env.DEAD                            # URL by its tail, not a secret
    assert env["CB_RDS_DATABASE"] == "app"                                               # DATABASE is not a URL (_BASE rule)
    assert env["MAIL_HOST"] == "127.0.0.1"                                               # a host, not a URL
    assert env["INVITE_LINK_BASE"] == make_env.DEAD                                      # real URL value, plain name
    assert env["JWT_SECRET_KEY"] == make_env.local_key("JWT_SECRET_KEY") and len(env["JWT_SECRET_KEY"]) == 64                            # own signing keys: local value
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:9"
    import socket
    with socket.socket() as busy:  # a port already in use is reported
        busy.bind(("127.0.0.1", 0)); busy.listen(); port = busy.getsockname()[1]
        (d / "ov2.env").write_text(f"DB_PORT={port}\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            make_env.build(d / ".env.example", [], d / "ov2.env", d / "out2.env")
    assert f"WARN DB_PORT={port} is already in use" in out.getvalue(), out.getvalue()
    # config-file apps: .NET appsettings / Spring application.yml keys are overridden through env
    (d / "appsettings.json").write_text('{"ConnectionStrings": {"Main": "Server=x"}, "PaymentApiUrl": "https://pay.real/v2", '
                                        '"ClientSecret": "s", "APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=1", "Retries": 3}')
    (d / "application.yml").write_text("billing:\n  base-url: https://bill.real\nspring:\n  datasource:\n    url: jdbc:x\n")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        make_env.build(None, [], None, d / "out3.env", [d / "appsettings.json", d / "application.yml"])
    env3 = make_env.parse(d / "out3.env")
    assert env3["PaymentApiUrl"] == env3["BILLING_BASEURL"] == make_env.DEAD and env3["ClientSecret"] == "", env3
    assert env3["APPLICATIONINSIGHTS_CONNECTION_STRING"] == "" and "Retries" not in env3
    assert "WARN ConnectionStrings__Main" in out.getvalue() and "WARN SPRING_DATASOURCE_URL" in out.getvalue(), out.getvalue()
    print("ok")


if __name__ == "__main__":
    main()
