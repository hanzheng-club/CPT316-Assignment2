"""Store power readings in SQLite and analyse them: energy, average, peak and alerts."""
import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATABASE = Path(__file__).with_name("readings.sqlite3")
ROOMS = {"room-a", "room-b"}
MAX_MINUTES = 10080  # Seven days.
MAX_WATTS = 10000
ALERT_READINGS = 3  # Consecutive readings above the threshold that raise an alert.
MAX_GAP_SECONDS = 15  # Longer gaps are outages, so no energy is estimated across them.


def load_threshold():
    """Read the alert threshold in watts from ALERT_THRESHOLD."""
    try:
        value = float(os.environ.get("ALERT_THRESHOLD", "1500"))
        if not math.isfinite(value) or not 0 < value <= MAX_WATTS:
            raise ValueError
        return value
    except ValueError:
        raise ValueError("ALERT_THRESHOLD must be a number of watts above 0 and up to 10000") from None


def initialize(db):
    """Create the table. Databases from the temperature prototype keep their old table."""
    db.execute("""CREATE TABLE IF NOT EXISTS power_readings (
        id INTEGER PRIMARY KEY, room TEXT NOT NULL,
        watts REAL NOT NULL, recorded_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX IF NOT EXISTS power_room_time ON power_readings(room, recorded_at)")


def parse_minutes(query):
    """Return the validated minutes parameter, or None when it is absent."""
    values = query.get("minutes")
    if values is None:
        return None
    if len(values) != 1 or not values[0].isascii() or not values[0].isdigit():
        raise ValueError("minutes must be an integer from 1 to 10080")
    # Bound length before conversion, including for excessively large inputs.
    if len(values[0]) > 5 or not 1 <= int(values[0]) <= MAX_MINUTES:
        raise ValueError("minutes must be an integer from 1 to 10080")
    return int(values[0])


def energy_kwh(rows):
    """Integrate power over the time between readings using the trapezoidal rule."""
    joules = 0
    for (watts_1, time_1), (watts_2, time_2) in zip(rows, rows[1:]):
        seconds = (datetime.fromisoformat(time_2) - datetime.fromisoformat(time_1)).total_seconds()
        if seconds <= MAX_GAP_SECONDS:
            joules += (watts_1 + watts_2) / 2 * seconds
    return joules / 3_600_000


def find_alerts(rows, threshold):
    """Return each run of high readings long enough to alert, oldest first.

    An alert starts at the reading that confirms it and ends at the next normal reading.
    """
    alerts = []
    count = peak = 0
    for watts, recorded_at in rows:
        if watts > threshold:
            count += 1
            peak = max(peak, watts)
            if count == ALERT_READINGS:
                alerts.append({"started_at": recorded_at, "ended_at": None})
            if count >= ALERT_READINGS:
                alerts[-1]["peak_watts"] = peak
        else:
            if count >= ALERT_READINGS:
                alerts[-1]["ended_at"] = recorded_at
            count = peak = 0
    return alerts


def get_history(db, room, minutes=None, threshold=1500, now=None):
    """Return readings, oldest first, with their analysis.

    Without minutes this covers the latest 60 readings. The alert flag always
    describes the room's latest readings, whatever period is requested.
    """
    if minutes is None:
        rows = db.execute(
            """SELECT watts, recorded_at FROM power_readings WHERE room = ?
               ORDER BY recorded_at DESC, id DESC LIMIT 60""", (room,)
        ).fetchall()[::-1]
    else:
        now = now or datetime.now(timezone.utc)
        cutoff = now - timedelta(minutes=minutes)
        rows = db.execute(
            """SELECT watts, recorded_at FROM power_readings
               WHERE room = ? AND recorded_at >= ? AND recorded_at <= ?
               ORDER BY recorded_at, id""",
            (room, cutoff.isoformat(timespec="microseconds"), now.isoformat(timespec="microseconds")),
        ).fetchall()
    values = [watts for watts, _ in rows]
    latest = db.execute(
        "SELECT watts FROM power_readings WHERE room = ? ORDER BY recorded_at DESC, id DESC LIMIT ?",
        (room, ALERT_READINGS),
    ).fetchall()
    return {
        "room": room,
        "readings": [{"watts": watts, "recorded_at": recorded_at} for watts, recorded_at in rows],
        "energy_kwh": energy_kwh(rows),
        "average_watts": sum(values) / len(values) if values else None,
        "peak_watts": max(values, default=None),
        "alert": len(latest) == ALERT_READINGS and all(watts > threshold for (watts,) in latest),
        "alerts": find_alerts(rows, threshold),
        "threshold": threshold,
    }


class Handler(BaseHTTPRequestHandler):
    """GET /history returns a room's analysis. POST /readings stores one reading."""

    def respond(self, code, result):
        body = json.dumps(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path != "/history":
            return self.respond(404, {"error": "Unknown route"})
        query = parse_qs(url.query, keep_blank_values=True)
        room = query.get("room", [""])[0]
        if room not in ROOMS:
            return self.respond(400, {"error": "Unknown room"})
        try:
            minutes = parse_minutes(query)
        except ValueError as error:
            return self.respond(400, {"error": str(error)})
        with closing(sqlite3.connect(DATABASE)) as db:
            return self.respond(200, get_history(db, room, minutes, self.server.alert_threshold))

    def do_POST(self):
        if self.path != "/readings":
            return self.respond(404, {"error": "Unknown route"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError
            reading = json.loads(self.rfile.read(length))
            room = reading["room"]
            watts = reading["watts"]
            if not isinstance(room, str) or room not in ROOMS:
                raise ValueError
            if type(watts) not in (int, float) or not 0 <= watts <= MAX_WATTS:
                raise ValueError
        except (KeyError, TypeError, ValueError, UnicodeDecodeError):
            return self.respond(400, {"error": "Invalid reading"})
        with closing(sqlite3.connect(DATABASE)) as db, db:
            db.execute(
                "INSERT INTO power_readings (room, watts, recorded_at) VALUES (?, ?, ?)",
                (room, watts, datetime.now(timezone.utc).isoformat(timespec="microseconds")),
            )
        return self.respond(201, {"saved": True})


if __name__ == "__main__":
    try:
        threshold = load_threshold()
    except ValueError as error:
        raise SystemExit(str(error))
    with closing(sqlite3.connect(DATABASE)) as db, db:
        initialize(db)
    server = HTTPServer(("127.0.0.1", 8001), Handler)
    server.alert_threshold = threshold
    server.serve_forever()
