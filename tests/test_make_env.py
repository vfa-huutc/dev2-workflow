"""Run: uv run python tests/test_make_env.py"""
import contextlib, io, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "templates" / "stack"))
import make_env


def main():
    d = Path(tempfile.mkdtemp())
    (d / ".env.example").write_text("APP_PORT=80\nFOLIO_BASE_URL=https://real.example/api\nJWT_SECRET_KEY=abc def\nNOTIFY=chatwork\nSMS_API_TOKEN=t\nHOOK_WEBHOOK_AUTHORIZATION=x\nINVITE_LINK_BASE=https://real.example/i\nGA_SERVICE_ACCOUNT_FILE=/k.json\nMAIL_HOST=smtp.real.example\n")
    (d / ".env.dev").write_text("URL_SMS=https://sms.example\nK_NOTI_URL=https://noti.example\nAPP_PORT=3000\nREAL_ONLY_FLAG=1\n")
    (d / "ov.env").write_text("APP_PORT=3020\nNOTIFY=none\n")
    with contextlib.redirect_stdout(io.StringIO()):
        make_env.build(d / ".env.example", [d / ".env.dev", d / "missing"], d / "ov.env", d / "out.env")
    env = make_env.parse(d / "out.env")
    assert env["APP_PORT"] == "3020" and env["NOTIFY"] == "none"                       # overrides win
    assert env["FOLIO_BASE_URL"] == env["URL_SMS"] == env["K_NOTI_URL"] == make_env.DEAD   # endpoints dead, incl. real-only keys
    assert env["SMS_API_TOKEN"] == "" and env["REAL_ONLY_FLAG"] == ""                    # secrets empty; real values never copied
    assert env["HOOK_WEBHOOK_AUTHORIZATION"] == env["GA_SERVICE_ACCOUNT_FILE"] == ""          # secret wins over WEBHOOK
    assert env["MAIL_HOST"] == "127.0.0.1"                                               # a host, not a URL
    assert env["INVITE_LINK_BASE"] == make_env.DEAD                                      # real URL value, plain name
    assert env["JWT_SECRET_KEY"] == "qa-local-jwt_secret_key"                            # own signing keys: local value
    assert env["HTTPS_PROXY"] == "http://127.0.0.1:9"
    print("ok")


if __name__ == "__main__":
    main()
