# Water Display Server

Server zur Verwaltung von Wassersensoren. Die Sensor-Firmware liegt in einem separaten Repository
und kommuniziert über die REST-API mit diesem Server.

**Actung:** Der Großteil hier ist mithilfe von KI erstellt worden.

## Struktur

```
app/
├── main.py              # Komposition: mountet Backend-API + Frontend
├── backend/             # REST-API, Persistenz, Geschäftslogik
│   ├── api.py           # /api/sensors Endpunkte
│   ├── config.py        # Einstellungen (WDS_* Umgebungsvariablen)
│   ├── database.py      # SQLModel Engine + Session
│   ├── models.py        # Tabellen-Modell WaterSensor
│   ├── schemas.py       # Pydantic Ein-/Ausgabe-Schemas
│   └── service.py       # Geschäftslogik (von API und Frontend genutzt)
└── frontend/            # HTMX-Oberfläche
    ├── routes.py        # HTML-Routen, liefern Fragmente für HTMX
    ├── templates/       # Jinja2-Templates (base, index, partials)
    └── static/          # CSS + lokal eingebundenes htmx.min.js
```

Stack: **FastAPI** + **SQLModel** (SQLite) im Backend, **Jinja2 + HTMX** im Frontend.

## Setup

```bash
uv sync
uv run uvicorn app.main:app --reload
```

- Oberfläche: http://localhost:8000/
- API-Dokumentation: http://localhost:8000/docs

## Docker

```bash
docker compose up --build
```

Oder ohne Compose:

```bash
docker build -t water-display-server .
docker run -d -p 8000:8000 -v water-data:/data water-display-server
```

- Das Image läuft als unprivilegierter Benutzer `app` (UID 1000).
- Die SQLite-Datei liegt im Volume unter `/data`, überlebt also Neustarts und Updates.
- Abhängigkeiten werden aus `uv.lock` installiert (Export nach `requirements.txt` inklusive
  Hash-Prüfung), das Ergebnis ist damit reproduzierbar.
- Konfiguration wie unten beschrieben per `-e WDS_...` bzw. `environment:` in der Compose-Datei.

## REST-Endpunkte (für die Sensoren)

| Methode | Pfad                                   | Beschreibung                                |
| ------- | -------------------------------------- | ------------------------------------------- |
| `POST`  | `/api/sensors`                         | Neuen Sensor registrieren                   |
| `GET`   | `/api/sensors`                         | Alle registrierten Sensoren                 |
| `GET`   | `/api/sensors/{device_id}/pump`        | Soll dieser Sensor seine Pumpe aktivieren?  |
| `PUT`   | `/api/sensors/{device_id}/pump`        | Anforderung setzen oder zurücknehmen        |
| `POST`  | `/api/sensors/{device_id}/pump/report` | Rückmeldung des Sensors zum Pumpvorgang     |

Registrierung:

```bash
curl -X POST http://localhost:8000/api/sensors \
  -H "Content-Type: application/json" \
  -d '{"device_id": "sensor-keller-01", "name": "Keller Nord", "location": "Heizungsraum"}'
```

Antwort `201 Created`:

```json
{
  "id": 1,
  "device_id": "sensor-keller-01",
  "name": "Keller Nord",
  "location": "Heizungsraum",
  "registered_at": "2026-08-12T12:00:00Z",
  "pump_active": false
}
```

Eine bereits vergebene `device_id` führt zu `409 Conflict`.

Abfrage aller Sensoren:

```bash
curl http://localhost:8000/api/sensors
```

### Pumpensteuerung

Die Sensoren schlafen zwischen den Messungen (Deep Sleep), es gibt also keinen Push-Kanal
zum Gerät. Stattdessen wird ein Kommando im Server hinterlegt und der Sensor holt es beim
nächsten Aufwachen ab. Der Zustand des Kommandos ist der Rückkanal ins Frontend:

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> requested: Klick im Frontend / PUT pump
    requested --> acknowledged: Sensor pollt GET pump
    requested --> expired: TTL abgelaufen
    requested --> idle: Anforderung zurückgenommen
    acknowledged --> running: POST pump/report {"status": "running"}
    acknowledged --> failed: POST pump/report {"status": "failed"}
    running --> done: POST pump/report {"status": "done"}
```

- **`acknowledged`** wird automatisch gesetzt, sobald der Sensor das Kommando abholt – das ist
  die implizite Quittung „ich habe deine Anfrage gelesen“.
- **`running` / `done` / `failed`** meldet die Firmware aktiv, denn zwischen „gelesen“ und
  „Pumpe läuft wirklich“ kann noch ein Fehler liegen (Relais, Stromversorgung).
- **`expired`** verhindert, dass eine Pumpe Stunden später noch anspringt, wenn der Sensor
  zwischenzeitlich offline war (TTL über `WDS_PUMP_REQUEST_TTL_MINUTES`).
- **`last_seen_at`** wird bei jedem Poll aktualisiert, das Frontend zeigt daraus „Zuletzt gesehen“.

Poll des Sensors (gilt zugleich als Quittung):

```bash
curl http://localhost:8000/api/sensors/sensor-keller-01/pump
# {"device_id": "sensor-keller-01", "pump_active": true, "pump_status": "acknowledged", ...}
```

Rückmeldung der Firmware:

```bash
curl -X POST http://localhost:8000/api/sensors/sensor-keller-01/pump/report \
  -H "Content-Type: application/json" \
  -d '{"status": "running"}'   # danach: {"status": "done"} bzw. {"status": "failed"}
```

Anfordern geschieht über die Oberfläche (Spalte „Pumpe“) oder per API:

```bash
curl -X PUT http://localhost:8000/api/sensors/sensor-keller-01/pump \
  -H "Content-Type: application/json" \
  -d '{"pump_active": true}'   # false nimmt die Anforderung zurück
```

Unbekannte `device_id` führt bei allen Pumpen-Endpunkten zu `404 Not Found`.

Das Frontend pollt das Sensor-Panel per HTMX alle 5 Sekunden und zeigt den Status je Sensor
als Badge an – ein zusätzlicher Push-Kanal (SSE/WebSocket) lohnt sich bei einem 10-Minuten-
Schlafzyklus nicht.

## Konfiguration

Über Umgebungsvariablen oder eine `.env`-Datei:

| Variable                        | Standard                       |
| ------------------------------- | ------------------------------ |
| `WDS_DATABASE_URL`              | `sqlite:///./water_display.db` |
| `WDS_HOST`                      | `0.0.0.0`                      |
| `WDS_PORT`                      | `8000`                         |
| `WDS_PUMP_REQUEST_TTL_MINUTES`  | `30`                           |

Im Container ist `WDS_DATABASE_URL` auf `sqlite:////data/water_display.db` gesetzt
(vier Schrägstriche = absoluter Pfad).
