import time

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.crypto import DecryptionFailed
from app.core.deps import DB, CurrentUser, SettingsDep
from app.core.security import (
    create_session,
    destroy_session,
    ensure_owner_user,
    login_limiter,
    verify_password,
)
from app.schemas.api import (
    LoginRequest,
    TotpCodeIn,
    TotpDisableIn,
    TotpEnabledOut,
    TotpSetupOut,
    UserOut,
)
from app.services import two_factor

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    return (
        forwarded.split(",")[0].strip()
        if forwarded
        else request.client.host
        if request.client
        else "unknown"
    )


@router.post("/login", response_model=UserOut)
def login(
    body: LoginRequest, request: Request, response: Response, db: DB, settings: SettingsDep
) -> UserOut:
    key = _client_key(request)
    if login_limiter.is_blocked(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in a minute."
        )
    if not verify_password(body.password):
        login_limiter.record_failure(key)
        time.sleep(0.5)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong password.")
    user = ensure_owner_user(db)
    if user.totp_enabled:
        if not body.code:
            # Password was right; the client now asks for the authenticator code.
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "code_required")
        try:
            ok = two_factor.check_code(db, user, body.code)
        except DecryptionFailed as e:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "The two-factor key cannot be read (was SECRET_KEY changed?). "
                "Run scripts/reset_two_factor.py on the server.",
            ) from e
        if not ok:
            login_limiter.record_failure(key)
            time.sleep(0.5)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong code.")
    login_limiter.reset(key)
    token = create_session(db, user, request.headers.get("user-agent", ""))
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: DB, settings: SettingsDep) -> Response:
    destroy_session(db, request.cookies.get(settings.cookie_name))
    response.delete_cookie(settings.cookie_name, path="/")
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


def _two_factor_error(e: two_factor.TwoFactorError) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(e))


@router.post("/totp/setup", response_model=TotpSetupOut)
def totp_setup(db: DB, user: CurrentUser) -> TotpSetupOut:
    try:
        secret, uri = two_factor.begin_setup(db, user)
    except two_factor.TwoFactorError as e:
        raise _two_factor_error(e) from e
    return TotpSetupOut(secret=secret, uri=uri)


@router.post("/totp/enable", response_model=TotpEnabledOut)
def totp_enable(body: TotpCodeIn, db: DB, user: CurrentUser) -> TotpEnabledOut:
    try:
        codes = two_factor.confirm_setup(db, user, body.code)
    except two_factor.TwoFactorError as e:
        raise _two_factor_error(e) from e
    return TotpEnabledOut(recovery_codes=codes)


@router.post("/totp/disable", status_code=204)
def totp_disable(body: TotpDisableIn, request: Request, db: DB, user: CurrentUser) -> Response:
    key = _client_key(request)
    if login_limiter.is_blocked(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again in a minute."
        )
    if not verify_password(body.password) or not two_factor.check_code(db, user, body.code):
        login_limiter.record_failure(key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Password or code is wrong.")
    two_factor.disable(db, user)
    return Response(status_code=204)
