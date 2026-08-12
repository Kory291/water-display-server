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
uv run water-display-hash-password   # Passwort-Hash erzeugen, Ausgabe in .env eintragen
uv run uvicorn app.main:app --reload
```

- Oberfläche: http://localhost:8000/
- API-Dokumentation: http://localhost:8000/docs

## Authentifizierung

Die Oberfläche ist durch einen Login geschützt (Sitzungs-Cookie, signiert, `HttpOnly`,
`SameSite=Lax`). Ohne gültige Sitzung leitet jeder HTML-Aufruf auf `/login` um, HTMX-Anfragen
erhalten `401` mit `HX-Redirect`, API-Aufrufe `401` als JSON.

```bash
uv run water-display-hash-password
# WDS_AUTH_PASSWORD_HASH=scrypt:16384:8:1:jV79xerjvmvkWAZj3K-PRQ:X_6krToBXF-...
```

Den ausgegebenen Wert zusammen mit einem festen `WDS_SESSION_SECRET` in eine `.env`-Datei im
Projektverzeichnis schreiben:

```bash
uv run water-display-hash-password >> .env
python3 -c "import secrets; print('WDS_SESSION_SECRET=' + secrets.token_urlsafe(32))" >> .env
```

`.env` wird von `git` und vom Docker-Build ignoriert und von Compose automatisch gelesen, die
Werte landen dadurch in [compose.yaml](compose.yaml). Für `docker run` stattdessen
`--env-file .env` verwenden. Ohne `WDS_AUTH_PASSWORD_HASH` startet die Anwendung nicht; ohne
`WDS_SESSION_SECRET` wird ein flüchtiges Secret erzeugt und alle Sitzungen enden beim Neustart.
Das Passwort wird als scrypt-Hash gespeichert, nie im Klartext.

**Nicht geschützt sind die beiden Endpunkte, die die Sensor-Firmware aufruft**
(`GET /api/sensors/{device_id}/pump` und `POST /api/sensors/{device_id}/pump/report`) – Geräte
können sich nicht interaktiv anmelden. Sie geben nur den Pumpenzustand eines bekannten
`device_id` preis. Wer auch das absichern will, ergänzt einen Geräte-Token per `X-API-Key`-Header.

Weitere Empfehlungen für den öffentlichen Betrieb:

- Die Anwendung nur über HTTPS erreichbar machen (Reverse Proxy, z. B. Caddy oder nginx) und
  `WDS_SESSION_HTTPS_ONLY=true` setzen, damit das Cookie nur über TLS gesendet wird.
- Login-Versuche im Reverse Proxy begrenzen (Rate Limiting)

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
- Abhängigkeiten werden mit `uv sync` aus `uv.lock` installiert, der Build ist damit reproduzierbar.
- Konfiguration wie unten beschrieben per `-e WDS_...` bzw. `environment:` in der Compose-Datei.
  `WDS_AUTH_PASSWORD_HASH` und `WDS_SESSION_SECRET` müssen dabei gesetzt sein.

## REST-Endpunkte (für die Sensoren)

| Methode | Pfad                                   | Beschreibung                                | Login |
| ------- | -------------------------------------- | ------------------------------------------- | ----- |
| `POST`  | `/api/sensors`                         | Neuen Sensor registrieren                   | ja    |
| `GET`   | `/api/sensors`                         | Alle registrierten Sensoren                 | ja    |
| `GET`   | `/api/sensors/{device_id}/pump`        | Soll dieser Sensor seine Pumpe aktivieren?  | nein  |
| `PUT`   | `/api/sensors/{device_id}/pump`        | Anforderung setzen oder zurücknehmen        | ja    |
| `POST`  | `/api/sensors/{device_id}/pump/report` | Rückmeldung des Sensors zum Pumpvorgang     | nein  |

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
| `WDS_AUTH_USERNAME`             | `admin`                        |
| `WDS_AUTH_PASSWORD_HASH`        | – (erforderlich)               |
| `WDS_SESSION_SECRET`            | – (sonst flüchtig)             |
| `WDS_SESSION_MAX_AGE_MINUTES`   | `720`                          |
| `WDS_SESSION_HTTPS_ONLY`        | `false`                        |

Im Container ist `WDS_DATABASE_URL` auf `sqlite:////data/water_display.db` gesetzt
(vier Schrägstriche = absoluter Pfad).
