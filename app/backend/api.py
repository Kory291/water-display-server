from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session

from app.backend.database import get_session
from app.backend.models import PumpStatus, WaterSensor
from app.backend.schemas import (
    PumpReport,
    PumpStateRead,
    PumpStateUpdate,
    WaterSensorCreate,
    WaterSensorRead,
)
from app.backend.security import require_login
from app.backend.service import (
    DuplicateSensorError,
    SensorNotFoundError,
    create_sensor,
    fetch_pump_command,
    list_sensors,
    report_pump_status,
    set_pump_active,
)

router = APIRouter(prefix="/api/sensors", tags=["sensors"])

SessionDep = Annotated[Session, Depends(get_session)]
LoginRequired = Depends(require_login)
"""Schützt die Verwaltungs-Endpunkte; die Sensor-Endpunkte bleiben offen."""


def _pump_state(sensor: WaterSensor) -> PumpStateRead:
    return PumpStateRead(
        device_id=sensor.device_id,
        pump_active=sensor.pump_active,
        pump_status=sensor.pump_status,
        pump_requested_at=sensor.pump_requested_at,
        pump_expires_at=sensor.pump_expires_at,
    )


@router.get(
    "",
    response_model=list[WaterSensorRead],
    summary="Alle registrierten Sensoren",
    dependencies=[LoginRequired],
)
def get_sensors(session: SessionDep) -> list[WaterSensorRead]:
    return [WaterSensorRead.model_validate(sensor) for sensor in list_sensors(session)]


@router.post(
    "",
    response_model=WaterSensorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Neuen Sensor registrieren",
    dependencies=[LoginRequired],
)
def post_sensor(payload: WaterSensorCreate, session: SessionDep) -> WaterSensorRead:
    try:
        sensor = create_sensor(session, payload)
    except DuplicateSensorError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return WaterSensorRead.model_validate(sensor)


@router.get(
    "/{device_id}/pump",
    response_model=PumpStateRead,
    summary="Soll dieser Sensor seine Pumpe aktivieren?",
    description=(
        "Poll-Endpunkt für den Sensor. Der Aufruf gilt zugleich als Quittung: "
        "eine offene Anforderung wechselt dadurch auf 'acknowledged'."
    ),
)
def get_pump_state(device_id: str, session: SessionDep) -> PumpStateRead:
    try:
        sensor = fetch_pump_command(session, device_id)
    except SensorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _pump_state(sensor)


@router.put(
    "/{device_id}/pump",
    response_model=PumpStateRead,
    summary="Pumpen-Anforderung setzen oder zurücknehmen",
    dependencies=[LoginRequired],
)
def put_pump_state(device_id: str, payload: PumpStateUpdate, session: SessionDep) -> PumpStateRead:
    try:
        sensor = set_pump_active(session, device_id, payload.pump_active)
    except SensorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _pump_state(sensor)


@router.post(
    "/{device_id}/pump/report",
    response_model=PumpStateRead,
    summary="Rückmeldung des Sensors zum Pumpvorgang",
    description="Der Sensor meldet, dass die Pumpe läuft ('running'), fertig ist ('done') "
    "oder nicht anlief ('failed').",
)
def post_pump_report(device_id: str, payload: PumpReport, session: SessionDep) -> PumpStateRead:
    try:
        sensor = report_pump_status(session, device_id, PumpStatus(payload.status.value))
    except SensorNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _pump_state(sensor)
