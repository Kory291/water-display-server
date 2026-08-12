from datetime import timedelta

from sqlmodel import Session, select

from app.backend.config import get_settings
from app.backend.models import OPEN_PUMP_STATES, PumpStatus, WaterSensor, utcnow
from app.backend.schemas import WaterSensorCreate


class DuplicateSensorError(Exception):
    """Wird ausgelöst, wenn eine device_id bereits registriert ist."""

    def __init__(self, device_id: str) -> None:
        super().__init__(f"Sensor mit device_id '{device_id}' ist bereits registriert.")
        self.device_id = device_id


class SensorNotFoundError(Exception):
    """Wird ausgelöst, wenn keine device_id auf einen Sensor passt."""

    def __init__(self, device_id: str) -> None:
        super().__init__(f"Kein Sensor mit device_id '{device_id}' registriert.")
        self.device_id = device_id


def list_sensors(session: Session) -> list[WaterSensor]:
    statement = select(WaterSensor).order_by(WaterSensor.registered_at.desc())
    return [_expire_if_due(session, sensor) for sensor in session.exec(statement).all()]


def create_sensor(session: Session, data: WaterSensorCreate) -> WaterSensor:
    existing = session.exec(
        select(WaterSensor).where(WaterSensor.device_id == data.device_id)
    ).first()
    if existing is not None:
        raise DuplicateSensorError(data.device_id)

    sensor = WaterSensor(
        device_id=data.device_id,
        name=data.name,
        location=data.location or None,
    )
    session.add(sensor)
    session.commit()
    session.refresh(sensor)
    return sensor


def get_sensor(session: Session, device_id: str) -> WaterSensor:
    sensor = session.exec(select(WaterSensor).where(WaterSensor.device_id == device_id)).first()
    if sensor is None:
        raise SensorNotFoundError(device_id)
    return _expire_if_due(session, sensor)


def _save(session: Session, sensor: WaterSensor) -> WaterSensor:
    session.add(sensor)
    session.commit()
    session.refresh(sensor)
    return sensor


def _expire_if_due(session: Session, sensor: WaterSensor) -> WaterSensor:
    """Lässt ein Kommando verfallen, das der Sensor nicht rechtzeitig abgeholt hat."""
    if (
        sensor.pump_status in OPEN_PUMP_STATES
        and sensor.pump_expires_at is not None
        and sensor.pump_expires_at <= utcnow()
    ):
        sensor.pump_status = PumpStatus.EXPIRED
        return _save(session, sensor)
    return sensor


def request_pump(session: Session, device_id: str) -> WaterSensor:
    """Fordert das Pumpen an. Der Sensor holt das Kommando beim nächsten Aufwachen ab."""
    sensor = get_sensor(session, device_id)
    now = utcnow()
    sensor.pump_status = PumpStatus.REQUESTED
    sensor.pump_requested_at = now
    sensor.pump_expires_at = now + timedelta(minutes=get_settings().pump_request_ttl_minutes)
    sensor.pump_acknowledged_at = None
    sensor.pump_reported_at = None
    return _save(session, sensor)


def cancel_pump(session: Session, device_id: str) -> WaterSensor:
    """Nimmt eine Anforderung zurück, solange der Sensor sie noch nicht abgeholt hat."""
    sensor = get_sensor(session, device_id)
    sensor.pump_status = PumpStatus.IDLE
    sensor.pump_requested_at = None
    sensor.pump_expires_at = None
    sensor.pump_acknowledged_at = None
    sensor.pump_reported_at = None
    return _save(session, sensor)


def set_pump_active(session: Session, device_id: str, pump_active: bool) -> WaterSensor:
    if pump_active:
        return request_pump(session, device_id)
    return cancel_pump(session, device_id)


def toggle_pump_active(session: Session, device_id: str) -> WaterSensor:
    sensor = get_sensor(session, device_id)
    return set_pump_active(session, device_id, not sensor.pump_active)


def fetch_pump_command(session: Session, device_id: str) -> WaterSensor:
    """Poll des Sensors: aktualisiert `last_seen_at` und quittiert eine offene Anforderung."""
    sensor = get_sensor(session, device_id)
    now = utcnow()
    sensor.last_seen_at = now
    if sensor.pump_status is PumpStatus.REQUESTED:
        sensor.pump_status = PumpStatus.ACKNOWLEDGED
        sensor.pump_acknowledged_at = now
    return _save(session, sensor)


def report_pump_status(session: Session, device_id: str, status: PumpStatus) -> WaterSensor:
    """Rückmeldung des Sensors, ob die Pumpe wirklich läuft, fertig ist oder versagt hat."""
    sensor = get_sensor(session, device_id)
    now = utcnow()
    sensor.pump_status = status
    sensor.pump_reported_at = now
    sensor.last_seen_at = now
    return _save(session, sensor)
