"""Passwort-Hashing und Sitzungsschutz für die Weboberfläche."""

from __future__ import annotations

import getpass
import hmac
import logging
import secrets
import sys
from base64 import urlsafe_b64decode, urlsafe_b64encode
from hashlib import scrypt

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.backend.config import Settings, get_settings

logger = logging.getLogger(__name__)

SESSION_USER_KEY = "user"
LOGIN_PATH = "/login"

_SCHEME = "scrypt"
_N = 2**14
_R = 8
_P = 1
_DKLEN = 32


class AuthRequiredError(Exception):
    """Wird ausgelöst, wenn eine geschützte Route ohne gültige Sitzung aufgerufen wird."""


def _b64(raw: bytes) -> str:
    return urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    """Erzeugt einen scrypt-Hash im Format `scrypt:n:r:p:salt:hash`.

    Trennzeichen ist `:` und nicht `$`, damit der Wert in `.env`-Dateien, Compose und
    Shell-Aufrufen nicht als Variable interpretiert wird.
    """
    salt = secrets.token_bytes(16)
    digest = scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    return ":".join([_SCHEME, str(_N), str(_R), str(_P), _b64(salt), _b64(digest)])


def verify_password(password: str, encoded: str) -> bool:
    """Prüft ein Passwort gegen einen gespeicherten Hash."""
    try:
        scheme, n, r, p, salt, expected = encoded.split(":")
        if scheme != _SCHEME:
            return False
        expected_raw = _unb64(expected)
        actual = scrypt(
            password.encode(),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected_raw),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected_raw)


def authenticate(username: str, password: str, settings: Settings | None = None) -> bool:
    """Prüft Benutzername und Passwort; beide Vergleiche laufen immer vollständig."""
    settings = settings or get_settings()
    user_ok = hmac.compare_digest(username.strip(), settings.auth_username)
    password_ok = verify_password(password, settings.auth_password_hash)
    return user_ok and password_ok


def current_user(request: Request) -> str | None:
    return request.session.get(SESSION_USER_KEY)


def start_session(request: Request, username: str) -> None:
    request.session[SESSION_USER_KEY] = username


def end_session(request: Request) -> None:
    request.session.clear()


def require_login(request: Request) -> str:
    """FastAPI-Abhängigkeit für geschützte Routen."""
    user = current_user(request)
    if not user:
        raise AuthRequiredError
    return user


async def auth_required_handler(request: Request, _: Exception) -> Response:
    """Antwortet je nach Aufrufer mit 401 (API/HTMX) oder einer Weiterleitung."""
    if request.url.path.startswith("/api/"):
        return JSONResponse(
            {"detail": "Nicht angemeldet"}, status_code=status.HTTP_401_UNAUTHORIZED
        )
    if request.headers.get("HX-Request") == "true":
        return Response(
            status_code=status.HTTP_401_UNAUTHORIZED, headers={"HX-Redirect": LOGIN_PATH}
        )
    return RedirectResponse(LOGIN_PATH, status_code=status.HTTP_303_SEE_OTHER)


def resolve_session_secret(settings: Settings) -> str:
    if settings.session_secret:
        return settings.session_secret
    logger.warning(
        "WDS_SESSION_SECRET ist nicht gesetzt - es wird ein flüchtiges Secret erzeugt. "
        "Alle Sitzungen enden mit dem nächsten Neustart."
    )
    return secrets.token_urlsafe(32)


def ensure_configured(settings: Settings) -> None:
    if not settings.auth_password_hash:
        raise RuntimeError(
            "WDS_AUTH_PASSWORD_HASH ist nicht gesetzt. "
            "Hash erzeugen mit: uv run water-display-hash-password"
        )


def main() -> None:
    """CLI: fragt ein Passwort ab und gibt die passende Umgebungsvariable aus."""
    password = getpass.getpass("Passwort: ")
    if not password:
        sys.exit("Kein Passwort eingegeben.")
    if password != getpass.getpass("Passwort wiederholen: "):
        sys.exit("Die Passwörter stimmen nicht überein.")
    print(f"WDS_AUTH_PASSWORD_HASH={hash_password(password)}")


if __name__ == "__main__":
    main()
