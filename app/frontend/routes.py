from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlmodel import Session

from app.backend.database import get_session
from app.backend.models import PumpStatus, utcnow
from app.backend.schemas import WaterSensorCreate
from app.backend.service import (
    DuplicateSensorError,
    SensorNotFoundError,
    create_sensor,
    list_sensors,
    toggle_pump_active,
)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

PUMP_LABELS = {
    PumpStatus.IDLE: "Aus",
    PumpStatus.REQUESTED: "Angefordert",
    PumpStatus.ACKNOWLEDGED: "Bestätigt",
    PumpStatus.RUNNING: "Läuft",
    PumpStatus.DONE: "Fertig",
    PumpStatus.FAILED: "Fehler",
    PumpStatus.EXPIRED: "Verfallen",
}

PUMP_HINTS = {
    PumpStatus.IDLE: "",
    PumpStatus.REQUESTED: "wartet auf den Sensor",
    PumpStatus.ACKNOWLEDGED: "Sensor hat das Kommando abgeholt",
    PumpStatus.RUNNING: "Sensor meldet: Pumpe läuft",
    PumpStatus.DONE: "Sensor meldet: Pumpvorgang beendet",
    PumpStatus.FAILED: "Sensor meldet einen Fehler",
    PumpStatus.EXPIRED: "Sensor hat sich nicht rechtzeitig gemeldet",
}


def _countdown(value: datetime | None) -> str:
    """Formatiert einen UTC-Zeitstempel in der Zukunft als 'in X min'."""
    if value is None:
        return "–"

    seconds = int((value - utcnow()).total_seconds())
    if seconds <= 0:
        return "jeden Moment"
    if seconds < 60:
        return f"in {seconds} s"
    if seconds < 3600:
        return f"in {seconds // 60} min"
    if seconds < 86400:
        return f"in {seconds // 3600} h"
    return f"in {seconds // 86400} d"


def _relative_time(value: datetime | None) -> str:
    """Formatiert einen UTC-Zeitstempel als 'vor X min'."""
    if value is None:
        return "nie"

    seconds = int((utcnow() - value).total_seconds())
    if seconds < 0:
        return _countdown(value)
    if seconds < 60:
        return "gerade eben"
    if seconds < 3600:
        return f"vor {seconds // 60} min"
    if seconds < 86400:
        return f"vor {seconds // 3600} h"
    return f"vor {seconds // 86400} d"


templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["relative"] = _relative_time
templates.env.filters["countdown"] = _countdown
templates.env.globals["pump_labels"] = PUMP_LABELS
templates.env.globals["pump_hints"] = PUMP_HINTS

router = APIRouter(tags=["frontend"], include_in_schema=False)

SessionDep = Annotated[Session, Depends(get_session)]


def _sensor_panel(request: Request, session: Session, error: str | None = None) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "partials/sensor_panel.html",
        {"sensors": list_sensors(session), "error": error},
    )


@router.get("/", response_class=HTMLResponse)
def index(request: Request, session: SessionDep) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {"sensors": list_sensors(session), "error": None},
    )


@router.get("/sensors", response_class=HTMLResponse)
def sensor_panel(request: Request, session: SessionDep) -> HTMLResponse:
    return _sensor_panel(request, session)


@router.post("/sensors", response_class=HTMLResponse)
def add_sensor(
    request: Request,
    session: SessionDep,
    device_id: Annotated[str, Form()],
    name: Annotated[str, Form()],
    location: Annotated[str, Form()] = "",
) -> HTMLResponse:
    try:
        payload = WaterSensorCreate(
            device_id=device_id.strip(),
            name=name.strip(),
            location=location.strip() or None,
        )
        create_sensor(session, payload)
    except ValidationError:
        return _sensor_panel(request, session, error="Geräte-ID und Name dürfen nicht leer sein.")
    except DuplicateSensorError as exc:
        return _sensor_panel(request, session, error=str(exc))

    return _sensor_panel(request, session)


@router.post("/sensors/{device_id}/pump", response_class=HTMLResponse)
def toggle_pump(request: Request, session: SessionDep, device_id: str) -> HTMLResponse:
    try:
        toggle_pump_active(session, device_id)
    except SensorNotFoundError as exc:
        return _sensor_panel(request, session, error=str(exc))

    return _sensor_panel(request, session)
