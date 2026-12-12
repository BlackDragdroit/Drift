"""Turn off two-factor login for the owner account, from a shell on the server.

For when the phone and the recovery codes are both gone, or SECRET_KEY was changed (the stored
seed is encrypted with it and becomes unreadable). Shell access to the server is the proof of
ownership here, the same as for APP_PASSWORD.

    docker exec -it <container> python scripts/reset_two_factor.py
    cd backend && uv run python scripts/reset_two_factor.py      # local
"""

from app.core.db import get_sessionmaker
from app.core.security import ensure_owner_user
from app.services.two_factor import disable


def main() -> None:
    with get_sessionmaker()() as db:
        user = ensure_owner_user(db)
        if not user.totp_enabled and not user.totp_pending_enc:
            print("Two-factor login is already off.")
            return
        disable(db, user)
        print("Two-factor login is off. Log in with the password and turn it on again in Settings.")


if __name__ == "__main__":
    main()
