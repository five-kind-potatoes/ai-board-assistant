"""구글 로그인과 로그인 검사.

- 구글로 로그인하면, 그 구글 이메일이 등록된 팀원(members.email)만 들어올 수 있어요.
- 로그인한 팀원 id는 세션 쿠키(서버가 SECRET_KEY로 서명)에 들어가요.
  글·댓글·기록·코어타임의 작성자는 브라우저가 보낸 값이 아니라 이 세션에서 정해요.
- 로그인하지 않으면 화면은 /login으로 보내고, /api/... 는 401을 돌려줘요.

필요한 환경 변수 (.env.example 참고)
  SECRET_KEY              세션 쿠키 서명 키 (긴 무작위 문자열)
  GOOGLE_CLIENT_ID        구글 OAuth 클라이언트 ID
  GOOGLE_CLIENT_SECRET    구글 OAuth 클라이언트 보안 비밀
  SESSION_COOKIE_SECURE   HTTPS로 배포하면 1 (쿠키를 HTTPS로만 보내요)
  BEHIND_PROXY            Nginx 같은 프록시 뒤에서 띄우면 1 (https 주소를 제대로 만들어요)
"""
import os
from datetime import timedelta

from authlib.integrations.flask_client import OAuth
from flask import Blueprint, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

from repositories import members as members_repo

bp = Blueprint("auth", __name__)
oauth = OAuth()

GOOGLE_METADATA_URL = "https://accounts.google.com/.well-known/openid-configuration"
SESSION_KEY = "member_id"

# 로그인하지 않아도 열리는 주소 (endpoint 이름)
PUBLIC_ENDPOINTS = {"static", "auth.login", "auth.login_google", "auth.callback", "auth.logout"}

ERROR_MESSAGES = {
    "not_member": "등록된 팀원 이메일이 아니에요. 설정에서 내 구글 이메일을 등록해 달라고 팀원에게 부탁해 주세요.",
    "unverified": "구글에서 확인된 이메일이 아니에요.",
    "failed": "구글 로그인에 실패했어요. 다시 시도해 주세요.",
    "not_configured": "서버에 구글 로그인 설정(GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET)이 없어요.",
}


def init_auth(app):
    """앱에 세션 설정, 구글 OAuth, 로그인 검사를 붙여요. app.py에서 한 번 불러요."""
    secret = os.getenv("SECRET_KEY")
    if not secret:
        # 키가 없으면 누구나 세션 쿠키를 만들어 다른 팀원인 척할 수 있어서 시작하지 않아요
        raise RuntimeError(".env에 SECRET_KEY를 넣어 주세요. "
                           "만들기: python -c \"import secrets; print(secrets.token_hex(32))\"")
    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    )
    if os.getenv("BEHIND_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    oauth.init_app(app)
    oauth.register(
        name="google",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        server_metadata_url=GOOGLE_METADATA_URL,
        client_kwargs={"scope": "openid email profile"},
    )
    app.register_blueprint(bp)
    app.before_request(load_logged_in_member)
    app.context_processor(lambda: {"me": g.get("me")})


def load_logged_in_member():
    """요청마다 세션의 팀원을 불러와 g.me에 둬요. 로그인하지 않았으면 막아요."""
    g.me = None
    member_id = session.get(SESSION_KEY)
    if member_id:
        oid = members_repo.find_id(member_id)
        if oid is None:
            session.clear()  # 그 사이 팀원이 지워졌어요
        else:
            g.me = members_repo.get(oid)
    if g.me is None and request.endpoint not in PUBLIC_ENDPOINTS:
        if request.path.startswith("/api/"):
            return jsonify({"error": "로그인이 필요해요."}), 401
        return redirect(url_for("auth.login", next=request.full_path if request.query_string else request.path))
    return None


def current_member_id():
    """로그인한 팀원의 ObjectId. (load_logged_in_member가 로그인을 이미 확인했어요)"""
    return g.me["_id"]


def _safe_next(value):
    """로그인 뒤 돌아갈 주소. 다른 사이트로 보내지 않게 이 사이트 안의 경로만 받아요."""
    if isinstance(value, str) and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return "/"


@bp.get("/login")
def login():
    if g.me is not None:
        return redirect("/")
    message = ERROR_MESSAGES.get(request.args.get("error", ""))
    return render_template("login.html", message=message, next=_safe_next(request.args.get("next")))


@bp.get("/login/google")
def login_google():
    if not (os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET")):
        return redirect(url_for("auth.login", error="not_configured"))
    session["next"] = _safe_next(request.args.get("next"))
    redirect_uri = url_for("auth.callback", _external=True)
    return oauth.google.authorize_redirect(redirect_uri, prompt="select_account")


@bp.get("/auth/callback")
def callback():
    try:
        token = oauth.google.authorize_access_token()
    except Exception:  # noqa: BLE001  (사용자가 취소했거나 state가 맞지 않을 때 등)
        return redirect(url_for("auth.login", error="failed"))
    info = token.get("userinfo") or {}
    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified"):
        return redirect(url_for("auth.login", error="unverified"))
    member = members_repo.find_by_email(email)
    if member is None:
        return redirect(url_for("auth.login", error="not_member"))

    next_url = session.pop("next", "/")
    session.clear()  # 로그인 전 세션 값을 버려요 (세션 고정 방지)
    session.permanent = True
    session[SESSION_KEY] = str(member["_id"])
    return redirect(_safe_next(next_url))


@bp.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/api/me")
def me():
    member = g.me
    return jsonify({"id": str(member["_id"]), "name": member["name"],
                    "color": member.get("color"), "email": member.get("email")})
