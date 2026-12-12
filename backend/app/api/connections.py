from fastapi import APIRouter, HTTPException, status

from app.core.crypto import CredentialsUnavailable, credentials_available
from app.core.deps import DB, CurrentUser
from app.schemas.api import ConnectionsOut, ExternalAccountIn, ExternalAccountOut
from app.services import connections

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("", response_model=ConnectionsOut)
def list_connections(db: DB, user: CurrentUser) -> ConnectionsOut:
    return ConnectionsOut(
        available=credentials_available(),
        providers=connections.PROVIDERS,
        accounts=[
            ExternalAccountOut.model_validate(a) for a in connections.list_accounts(db, user)
        ],
    )


@router.put("/{provider}", response_model=ExternalAccountOut)
def save_connection(
    provider: str, body: ExternalAccountIn, db: DB, user: CurrentUser
) -> ExternalAccountOut:
    try:
        account = connections.save_account(db, user, provider, body.username.strip(), body.password)
    except CredentialsUnavailable as e:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Connections are off: set CREDENTIALS_KEY on the server first.",
        ) from e
    except connections.ConnectionInputError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return ExternalAccountOut.model_validate(account)


@router.delete("/{provider}", status_code=204)
def delete_connection(provider: str, db: DB, user: CurrentUser) -> None:
    if not connections.delete_account(db, user, provider):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such connection.")
