"""Optional single-account login. Session IDs are valid only in this process."""
import secrets
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.config import get_settings

COOKIE = "am_copilot_session"
TTL = 8 * 60 * 60
router = APIRouter(prefix="/api/auth")
PUBLIC = {"/api/auth/status", "/api/auth/login", "/api/auth/logout"}
INCOMPLETE = "登录配置不完整，请在 .env 中同时填写 DEMO_USER 和 DEMO_PASSWORD，保存后重启服务。"


def remaining(request: Request) -> float:
    token = request.cookies.get(COOKIE)
    sessions = request.app.state.sessions
    left = sessions.get(token, 0) - monotonic()
    if left <= 0:
        sessions.pop(token, None)
        return 0
    return left


async def protect(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    cfg = get_settings()
    error = None
    if bool(cfg.demo_user) != bool(cfg.demo_password):
        error = (503, INCOMPLETE)
    elif cfg.demo_user:
        # Browser requests use the same origin, including through Vite / Nginx.
        if request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
            error = (403, "请从工作台所在地址访问")
        elif path not in PUBLIC and not remaining(request):
            error = (401, "请先登录")
    if error:
        response = JSONResponse({"detail": error[1]}, status_code=error[0])
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def session_info(seconds):
    cfg = get_settings()
    return {"enabled": bool(cfg.demo_user), "authenticated": bool(seconds),
            "username": cfg.demo_user if seconds else None, "expires_in": seconds}


@router.get("/status")
async def status(request: Request):
    return session_info(remaining(request) if get_settings().demo_user else 0)


@router.post("/login")
async def login(request: Request, response: Response):
    cfg = get_settings()
    if not cfg.demo_user:
        raise HTTPException(400, "当前未启用登录")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "请使用 JSON 提交登录信息")
    # Avoid reflecting submitted credentials in validation errors.
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "登录信息格式错误") from None
    if not isinstance(data, dict) or not all(isinstance(data.get(k), str) for k in ("username", "password")):
        raise HTTPException(400, "请填写账号和密码")

    now = monotonic()
    attempts = request.app.state.failed_logins
    attempts[:] = [stamp for stamp in attempts if now - stamp < 60]
    if len(attempts) >= 10:
        raise HTTPException(429, "尝试次数过多，请稍后再试")
    user_ok = secrets.compare_digest(data["username"].strip().encode(errors="surrogatepass"), cfg.demo_user.encode())
    password_ok = secrets.compare_digest(data["password"].encode(errors="surrogatepass"), cfg.demo_password.encode())
    if not (user_ok and password_ok):
        attempts.append(now)
        raise HTTPException(401, "账号或密码错误，请重新输入")
    attempts.clear()
    sessions = request.app.state.sessions
    for old in [key for key, end in sessions.items() if end <= now]:
        del sessions[old]
    sessions.pop(request.cookies.get(COOKIE), None)
    token = secrets.token_urlsafe(32)
    sessions[token] = now + TTL
    response.set_cookie(COOKIE, token, max_age=TTL, path="/api", httponly=True,
                        secure=request.url.scheme == "https", samesite="strict")
    return session_info(TTL)


@router.post("/logout")
async def logout(request: Request, response: Response):
    request.app.state.sessions.pop(request.cookies.get(COOKIE), None)
    response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="strict",
                           secure=request.url.scheme == "https")
    return session_info(0)
