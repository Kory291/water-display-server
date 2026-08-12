from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.backend.api import router as api_router
from app.backend.config import get_settings
from app.backend.database import init_db
from app.backend.security import (
    AuthRequiredError,
    auth_required_handler,
    ensure_configured,
    require_login,
    resolve_session_secret,
)
from app.frontend.auth_routes import router as auth_router
from app.frontend.routes import STATIC_DIR
from app.frontend.routes import router as frontend_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    ensure_configured(settings)
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        SessionMiddleware,
        secret_key=resolve_session_secret(settings),
        session_cookie="wds_session",
        max_age=settings.session_max_age_minutes * 60,
        same_site="lax",
        https_only=settings.session_https_only,
    )
    app.add_exception_handler(AuthRequiredError, auth_required_handler)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(api_router)
    app.include_router(auth_router)
    app.include_router(frontend_router, dependencies=[Depends(require_login)])
    return app


app = create_app()


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, reload=True)


if __name__ == "__main__":
    run()
