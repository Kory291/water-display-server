from datetime import datetime, timezone
from enum import Enum

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """UTC-Zeitstempel ohne tzinfo, damit Vergleiche mit SQLite-Werten funktionieren."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PumpStatus(str, Enum):
    """Lebenszyklus eines Pumpen-Kommandos."""

    IDLE = "idle"
    """Kein Kommando offen."""

    REQUESTED = "requested"
    """Im Frontend angefordert, der Sensor schläft noch."""

    ACKNOWLEDGED = "acknowledged"
    """Der Sensor hat das Kommando abgeholt ("verstanden, ich pumpe")."""

    RUNNING = "running"
    """Der Sensor meldet, dass die Pumpe tatsächlich läuft."""

    DONE = "done"
    """Der Sensor meldet den Pumpvorgang als abgeschlossen."""

    FAILED = "failed"
    """Der Sensor meldet einen Fehler (z. B. Relais/Stromversorgung)."""

    EXPIRED = "expired"
    """Der Sensor hat sich nicht rechtzeitig gemeldet, das Kommando verfiel."""


OPEN_PUMP_STATES = {PumpStatus.REQUESTED, PumpStatus.ACKNOWLEDGED}
"""Zustände, in denen der Sensor beim nächsten Aufwachen pumpen soll."""


class WaterSensor(SQLModel, table=True):
    """Ein registrierter Wassersensor."""

    __tablename__ = "water_sensors"

    id: int | None = Field(default=None, primary_key=True)
    device_id: str = Field(index=True, unique=True, max_length=64)
    name: str = Field(max_length=120)
    location: str | None = Field(default=None, max_length=120)
    registered_at: datetime = Field(default_factory=utcnow)

    pump_status: PumpStatus = Field(default=PumpStatus.IDLE)
    pump_requested_at: datetime | None = Field(default=None)
    pump_acknowledged_at: datetime | None = Field(default=None)
    pump_expires_at: datetime | None = Field(default=None)
    pump_reported_at: datetime | None = Field(default=None)
    last_seen_at: datetime | None = Field(default=None)

    @property
    def pump_active(self) -> bool:
        """Was der Sensor beim nächsten Poll tun soll."""
        return self.pump_status in OPEN_PUMP_STATES
