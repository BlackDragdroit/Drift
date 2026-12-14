import json
from urllib.parse import parse_qs, quote, urlsplit

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import select

from app.core.deps import DB, CurrentUser, SettingsDep
from app.core.security import hash_token, resolve_session
from app.models.learnharness import LhSession
from app.models.plan import Plan, PlanNode
from app.models.subject import Subject
from app.schemas.api import LhImportedIn, LhPlanOut, LhSessionIn, LhSessionOut, LhStatusOut
from app.services import learnharness as lh

router = APIRouter(prefix="/lh", tags=["learnharness"])


@router.get("/status", response_model=LhStatusOut)
def lh_status(user: CurrentUser) -> LhStatusOut:
    return LhStatusOut(enabled=lh.enabled(), url=lh.public_url())


# ----------------------------------------------------------------------------- access gate


@router.get("/gate", include_in_schema=False)
def gate(request: Request, db: DB, settings: SettingsDep) -> Response:
    """Traefik forward-auth for the LearnHarness host. 2xx lets the request through; any other
    answer (redirect + cookie, 401) goes back to the browser as it is."""
    if not lh.enabled():
        return Response(status_code=503)
    if lh.is_service_request(request.headers.get(lh.SERVICE_HEADER)):
        return Response(status_code=204)

    uri = request.headers.get("x-forwarded-uri", "/")
    parts = urlsplit(uri)
    if parts.path == lh.GATE_PATH:
        query = parse_qs(parts.query)
        session_hash = lh.redeem_handoff(db, (query.get("t") or [""])[0])
        if session_hash is None:
            return Response(
                "This sign-in link has expired. Open LearnHarness from Drift again.",
                status_code=403,
            )
        response = RedirectResponse(lh.safe_next((query.get("next") or [None])[0]), status_code=302)
        response.set_cookie(
            lh.GATE_COOKIE,
            lh.gate_cookie(session_hash),
            max_age=settings.session_ttl_days * 86400,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="lax",
            path="/",
        )
        return response

    if lh.gate_cookie_valid(db, request.cookies.get(lh.GATE_COOKIE)):
        return Response(status_code=204)

    method = request.headers.get("x-forwarded-method", "GET").upper()
    if method == "GET" and "text/html" in request.headers.get("accept", ""):
        host = request.headers.get("x-forwarded-host", "")
        proto = request.headers.get("x-forwarded-proto", "https")
        target = lh.safe_next(f"{proto}://{host}{uri}")
        drift = (settings.public_url or str(request.base_url)).rstrip("/")
        return RedirectResponse(
            f"{drift}/api/lh/handoff?next={quote(target, safe='')}", status_code=302
        )
    return Response(status_code=401)


@router.get("/handoff", include_in_schema=False)
def handoff(request: Request, db: DB, settings: SettingsDep, next: str | None = None) -> Response:
    """Runs on Drift's host, where the browser has its Drift session: send it to LearnHarness with
    a one-time token, or to Drift's login first."""
    if not lh.enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "LearnHarness is not configured.")
    token = request.cookies.get(settings.cookie_name)
    if resolve_session(db, token) is None or token is None:
        back = f"/api/lh/handoff?next={quote(lh.safe_next(next), safe='')}"
        return RedirectResponse(f"/login?next={quote(back, safe='')}", status_code=302)
    return RedirectResponse(lh.handoff_redirect(hash_token(token), next), status_code=302)


# ----------------------------------------------------------------------------- sessions


def _out(row: LhSession, state: lh.LiveState | None = None) -> LhSessionOut:
    out = LhSessionOut(
        id=row.id,
        kind=row.kind,
        title=row.title,
        subject_id=row.subject_id,
        node_id=row.node_id,
        created_at=row.created_at,
        imported_plan_id=row.imported_plan_id,
        url=lh.chat_url(row.chat_id),
    )
    if state is not None:
        out.reachable, out.phase, out.busy = state.reachable, state.phase, state.busy
        out.waiting_for_you, out.node_count = state.waiting_for_you, state.node_count
    return out


def _own(db: DB, user: CurrentUser, session_id: int) -> LhSession:
    row = db.get(LhSession, session_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such session.")
    return row


def _off() -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE, "LearnHarness is not configured on this server."
    )


@router.get("/sessions", response_model=list[LhSessionOut])
def list_sessions(
    db: DB,
    user: CurrentUser,
    subject_id: int | None = None,
    node_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> list[LhSessionOut]:
    if not lh.enabled():
        return []
    q = select(LhSession).where(LhSession.user_id == user.id)
    if subject_id is not None:
        q = q.where(LhSession.subject_id == subject_id)
    if node_id is not None:
        q = q.where(LhSession.node_id == node_id)
    rows = list(db.scalars(q.order_by(LhSession.created_at.desc()).limit(limit)))
    states = lh.live_states(rows)
    return [_out(r, states.get(r.chat_id)) for r in rows]


@router.post("/sessions", response_model=LhSessionOut, status_code=201)
def create_session(body: LhSessionIn, db: DB, user: CurrentUser) -> LhSessionOut:
    if not lh.enabled():
        raise _off()
    subject = node = None
    if body.kind == "plan":
        subject = db.get(Subject, body.subject_id) if body.subject_id else None
        if subject is None or subject.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Subject not found.")
    else:
        node = db.get(PlanNode, body.node_id) if body.node_id else None
        if node is None or node.plan.subject.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found.")
    try:
        row = lh.start_session(
            db,
            user,
            kind=body.kind,
            subject=subject,
            node=node,
            goal=body.goal,
            document_ids=body.document_ids,
        )
    except LookupError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    except lh.LearnHarnessError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e)) from e
    return _out(row)


@router.get("/sessions/{session_id}/plan", response_model=LhPlanOut)
def session_plan(session_id: int, db: DB, user: CurrentUser) -> LhPlanOut:
    if not lh.enabled():
        raise _off()
    row = _own(db, user, session_id)
    try:
        plan = lh.session_plan(db, row)
    except lh.LearnHarnessError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    return LhPlanOut(content=json.dumps(plan, ensure_ascii=False, indent=2))


@router.post("/sessions/{session_id}/imported", status_code=204)
def mark_imported(session_id: int, body: LhImportedIn, db: DB, user: CurrentUser) -> None:
    row = _own(db, user, session_id)
    plan = db.get(Plan, body.plan_id)
    if plan is None or plan.subject.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found.")
    row.imported_plan_id = plan.id
    db.commit()


@router.delete("/sessions/{session_id}", status_code=204)
def forget_session(session_id: int, db: DB, user: CurrentUser) -> None:
    """Removes Drift's link only; the session stays in LearnHarness."""
    db.delete(_own(db, user, session_id))
    db.commit()
