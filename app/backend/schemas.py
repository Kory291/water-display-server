from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from app.backend.models import PumpStatus


class WaterSensorCreate(BaseModel):
    """Eingabedaten beim Registrieren eines Sensors."""

    device_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    location: str | None = Field(default=None, max_length=120)


class WaterSensorRead(BaseModel):
    """Ausgabedaten eines registrierten Sensors."""

    id: int
    device_id: str
    name: str
    location: str | None
    registered_at: datetime
    pump_active: bool
    pump_status: PumpStatus
    pump_requested_at: datetime | None
    pump_acknowledged_at: datetime | None
    pump_expires_at: datetime | None
    pump_reported_at: datetime | None
    last_seen_at: datetime | None

    model_config = {"from_attributes": True}


class PumpStateRead(BaseModel):
    """Antwort auf die Frage: Soll dieser Sensor seine Pumpe aktivieren?"""

    device_id: str
    pump_active: bool
    pump_status: PumpStatus
    pump_requested_at: datetime | None = None
    pump_expires_at: datetime | None = None


class PumpStateUpdate(BaseModel):
    """Setzt bzw. widerruft die Pumpen-Anforderung eines Sensors."""

    pump_active: bool


class PumpReportStatus(str, Enum):
    """Zustände, die ein Sensor selbst melden darf."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class PumpReport(BaseModel):
    """Rückmeldung des Sensors zum laufenden Pumpvorgang."""

    status: PumpReportStatus
