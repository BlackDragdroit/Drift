from fastapi import APIRouter, Request

from app.core.deps import DB, CurrentUser
from app.schemas.api import PushEndpointIn, PushKeyOut, PushSubscriptionIn, PushTestOut
from app.services import push

router = APIRouter(prefix="/push", tags=["push"])


@router.get("/key", response_model=PushKeyOut)
def push_key(user: CurrentUser) -> PushKeyOut:
    return PushKeyOut(public_key=push.public_key())


@router.post("/subscriptions", status_code=204)
def subscribe(body: PushSubscriptionIn, request: Request, db: DB, user: CurrentUser) -> None:
    push.subscribe(
        db,
        user.id,
        body.endpoint,
        body.keys.p256dh,
        body.keys.auth,
        request.headers.get("user-agent", ""),
    )


@router.post("/subscriptions/remove", status_code=204)
def unsubscribe(body: PushEndpointIn, db: DB, user: CurrentUser) -> None:
    push.unsubscribe(db, body.endpoint)


@router.post("/test", response_model=PushTestOut)
def test_push(db: DB, user: CurrentUser) -> PushTestOut:
    sent = push.notify(
        db, user.id, "Drift", "Notifications work on this device.", "/settings", tag="test"
    )
    return PushTestOut(sent=sent)
