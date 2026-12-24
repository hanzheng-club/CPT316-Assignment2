"""Store room readings in SQLite and analyse them: energy, cost, average, peak and alerts."""
import json
import math
import os
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATABASE = Path(__file__).with_name("energy.sqlite3")
MALAYSIA = timezone(timedelta(hours=8))
DEFAULT_MINUTES = 15
MAX_MINUTES = 1440  # One day. Longer replies would delay saving.
MAX_WATTS = 10000
ALERT_READINGS = 3  # Consecutive readings that raise an alert.
MAX_GAP_SECONDS = 15  # Longer gaps are outages, so no energy is estimated across them.

SCHEMA = """
CREATE TABLE IF NOT EXISTS tariffs (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    peak_rate REAL NOT NULL,      -- RM per kWh
    offpeak_rate REAL NOT NULL,
    peak_start INTEGER NOT NULL,  -- Hour of a weekday, Malaysian time
    peak_end INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rooms (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tariff_id INTEGER NOT NULL REFERENCES tariffs(id),
    alert_watts REAL NOT NULL,    -- "High usage" above this
    empty_watts REAL NOT NULL     -- "Left on" above this while nobody is there
);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id),
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('appliance', 'motion'))
);
CREATE TABLE IF NOT EXISTS readings (
    id INTEGER PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES devices(id),
    value REAL NOT NULL,          -- Watts for an appliance, 0 or 1 for a motion sensor
    recorded_at TEXT NOT NULL,
    UNIQUE (device_id, recorded_at)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    room_id TEXT NOT NULL REFERENCES rooms(id),
    kind TEXT NOT NULL CHECK (kind IN ('High usage', 'Left on')),
    started_at TEXT NOT NULL,
    ended_at TEXT,                -- Empty while the alert is ongoing
    peak_watts REAL NOT NULL,
    limit_watts REAL              -- The room's limit when the alert started
);
CREATE INDEX IF NOT EXISTS alert_room_time ON alerts(room_id, started_at);
"""

# TNB domestic energy charges from July 2025, up to 1500 kWh a month.
TARIFFS = [
    (1, "General", 0.2703, 0.2703, 0, 0),
    (2, "Time of Use", 0.2852, 0.2443, 14, 22),
]
ROOMS = [("room-a", "Room A", 2, 100), ("room-b", "Room B", 1, 200)]
DEVICES = [
    ("a-aircon", "room-a", "Air conditioner", "appliance"),
    ("a-kettle", "room-a", "Kettle", "appliance"),
    ("a-projector", "room-a", "Projector", "appliance"),
    ("a-lights", "room-a", "Lights", "appliance"),
    ("a-motion", "room-a", "Motion sensor", "motion"),
    ("b-computers", "room-b", "Computers", "appliance"),
    ("b-fridge", "room-b", "Fridge", "appliance"),
    ("b-lights", "room-b", "Lights", "appliance"),
    ("b-fan", "room-b", "Fan", "appliance"),
    ("b-motion", "room-b", "Motion sensor", "motion"),
]

# Each alert kind: the room's limit that it uses, and whether one sample exceeds it.
ALERT_RULES = {
    "High usage": ("alert_watts", lambda sample, limit: sample["watts"] > limit),
    "Left on": ("empty_watts", lambda sample, limit: not sample["occupied"] and sample["watts"] > limit),
}


def load_threshold():
    """Read the high usage threshold in watts from ALERT_THRESHOLD."""
    try:
        value = float(os.environ.get("ALERT_THRESHOLD", "1500"))
        if not math.isfinite(value) or not 0 < value <= MAX_WATTS:
            raise ValueError
        return value
    except ValueError:
        raise ValueError("ALERT_THRESHOLD must be a number of watts above 0 and up to 10000") from None


def connect(path=None):
    db = sqlite3.connect(path or DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")  # SQLite leaves this off by default.
    return db


def initialize(db, threshold=1500):
    """Create the tables and add the tariffs, rooms and devices. The threshold is for new rooms only."""
    db.executescript(SCHEMA)
    # Databases made before limits were recorded get the column. Their old alerts stay without one.
    if "limit_watts" not in [column["name"] for column in db.execute("PRAGMA table_info(alerts)")]:
        db.execute("ALTER TABLE alerts ADD COLUMN limit_watts REAL")
    db.executemany("INSERT OR IGNORE INTO tariffs VALUES (?, ?, ?, ?, ?, ?)", TARIFFS)
    db.executemany(
        "INSERT OR IGNORE INTO rooms (id, name, tariff_id, empty_watts, alert_watts) VALUES (?, ?, ?, ?, ?)",
        [(*room, threshold) for room in ROOMS],
    )
    db.executemany("INSERT OR IGNORE INTO devices VALUES (?, ?, ?, ?)", DEVICES)


def set_threshold(db, room_id, watts):
    """Change one room's high usage limit."""
    if type(watts) not in (int, float) or not 0 < watts <= MAX_WATTS:
        raise ValueError
    result = db.execute("UPDATE rooms SET alert_watts = ? WHERE id = ?", (watts, room_id))
    if result.rowcount == 0:
        raise ValueError  # Unknown room


def to_text(time):
    """Format a UTC time so that sorting the text also sorts the times."""
    return time.isoformat(timespec="microseconds")


def parse_minutes(query):
    """Return the validated minutes parameter, or the default when it is absent."""
    values = query.get("minutes", [str(DEFAULT_MINUTES)])
    if len(values) != 1 or not values[0].isascii() or not values[0].isdigit():
        raise ValueError("minutes must be an integer from 1 to 1440")
    # Bound length before conversion, including for excessively large inputs.
    if len(values[0]) > 5 or not 1 <= int(values[0]) <= MAX_MINUTES:
        raise ValueError("minutes must be an integer from 1 to 1440")
    return int(values[0])


def rate_at(tariff, time):
    """Return the price in RM per kWh. Peak hours apply on weekdays only."""
    local = time.astimezone(MALAYSIA)
    peak = local.weekday() < 5 and tariff["peak_start"] <= local.hour < tariff["peak_end"]
    return tariff["peak_rate"] if peak else tariff["offpeak_rate"]


def energy_and_cost(rows, tariff):
    """Integrate power over time with the trapezoidal rule. Returns kWh and RM."""
    energy = cost = 0
    for (time_1, watts_1), (time_2, watts_2) in zip(rows, rows[1:]):
        seconds = (time_2 - time_1).total_seconds()
        if seconds <= MAX_GAP_SECONDS:
            kwh = (watts_1 + watts_2) / 2 * seconds / 3_600_000
            energy += kwh
            cost += kwh * rate_at(tariff, time_1)
    return energy, cost


def get_samples(db, room_id, start, end):
    """Return the room's total power and occupancy at each time, oldest first."""
    return db.execute(
        """SELECT r.recorded_at,
                  SUM(CASE d.kind WHEN 'appliance' THEN r.value ELSE 0 END) AS watts,
                  MAX(CASE d.kind WHEN 'motion' THEN r.value ELSE 0 END) AS occupied
           FROM devices d JOIN readings r ON r.device_id = d.id
           WHERE d.room_id = ? AND r.recorded_at BETWEEN ? AND ?
           GROUP BY r.recorded_at ORDER BY r.recorded_at""",
        (room_id, to_text(start), to_text(end)),
    ).fetchall()


def validate(db, room_id, values):
    """A room must report every one of its devices, so that its total is complete."""
    kinds = dict(db.execute("SELECT id, kind FROM devices WHERE room_id = ?", (room_id,)).fetchall())
    if not kinds or not isinstance(values, dict) or values.keys() != kinds.keys():
        raise ValueError
    for device_id, value in values.items():
        limit = MAX_WATTS if kinds[device_id] == "appliance" else 1
        if type(value) not in (int, float) or not 0 <= value <= limit:
            raise ValueError
        if limit == 1 and value not in (0, 1):
            raise ValueError


def save_readings(db, room_id, values, now=None):
    """Store one reading per device, all with the same time, and update the room's alerts."""
    now = now or datetime.now(timezone.utc)
    validate(db, room_id, values)
    db.executemany(
        "INSERT INTO readings (device_id, value, recorded_at) VALUES (?, ?, ?)",
        [(device_id, value, to_text(now)) for device_id, value in values.items()],
    )
    update_alerts(db, room_id, now)


def update_alerts(db, room_id, now):
    """Start an alert after three matching readings and end it at the next normal one."""
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    recent = get_samples(db, room_id, now - timedelta(seconds=MAX_GAP_SECONDS), now)[-ALERT_READINGS:]
    if len(recent) == 1:
        # First reading after an outage. Nothing is known about the time in between.
        db.execute(
            """UPDATE alerts SET ended_at = (
                   SELECT MAX(r.recorded_at) FROM devices d JOIN readings r ON r.device_id = d.id
                   WHERE d.room_id = alerts.room_id AND r.recorded_at < ?)
               WHERE room_id = ? AND ended_at IS NULL""", (to_text(now), room_id))
    for kind, (column, matches) in ALERT_RULES.items():
        limit = room[column]
        ongoing = db.execute(
            "SELECT id FROM alerts WHERE room_id = ? AND kind = ? AND ended_at IS NULL", (room_id, kind)
        ).fetchone()
        if ongoing and matches(recent[-1], limit):
            db.execute("UPDATE alerts SET peak_watts = MAX(peak_watts, ?) WHERE id = ?",
                       (recent[-1]["watts"], ongoing["id"]))
        elif ongoing:
            db.execute("UPDATE alerts SET ended_at = ? WHERE id = ?", (to_text(now), ongoing["id"]))
        elif len(recent) == ALERT_READINGS and all(matches(sample, limit) for sample in recent):
            db.execute(
                "INSERT INTO alerts (room_id, kind, started_at, peak_watts, limit_watts) VALUES (?, ?, ?, ?, ?)",
                (room_id, kind, to_text(now), max(sample["watts"] for sample in recent), limit))


def get_history(db, room_id, minutes=DEFAULT_MINUTES, now=None):
    """Return the room's readings, oldest first, with its analysis. None for an unknown room."""
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room is None:
        return None
    tariff = db.execute("SELECT * FROM tariffs WHERE id = ?", (room["tariff_id"],)).fetchone()
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(minutes=minutes)

    samples = get_samples(db, room_id, start, now)
    series = defaultdict(list)
    for device_id, recorded_at, value in db.execute(
        """SELECT r.device_id, r.recorded_at, r.value FROM devices d JOIN readings r ON r.device_id = d.id
           WHERE d.room_id = ? AND d.kind = 'appliance' AND r.recorded_at BETWEEN ? AND ?
           ORDER BY r.recorded_at""", (room_id, to_text(start), to_text(now))
    ):
        series[device_id].append((datetime.fromisoformat(recorded_at), value))

    appliances = []
    for device in db.execute("SELECT id, name FROM devices WHERE room_id = ? AND kind = 'appliance'", (room_id,)):
        rows = series[device["id"]]
        energy, cost = energy_and_cost(rows, tariff)
        appliances.append({"id": device["id"], "name": device["name"],
                           "watts": rows[-1][1] if rows else None, "energy_kwh": energy, "cost": cost})
    alerts = db.execute(
        """SELECT kind, started_at, ended_at, peak_watts, limit_watts FROM alerts
           WHERE room_id = ? AND started_at <= ? AND (ended_at IS NULL OR ended_at >= ?)
           ORDER BY started_at, id""", (room_id, to_text(now), to_text(start)))
    totals = [sample["watts"] for sample in samples]
    return {
        "room": room_id,
        "readings": [{**sample, "occupied": bool(sample["occupied"])} for sample in map(dict, samples)],
        "appliances": appliances,
        "energy_kwh": sum(appliance["energy_kwh"] for appliance in appliances),
        "cost": sum(appliance["cost"] for appliance in appliances),
        "tariff": tariff["name"],
        "average_watts": sum(totals) / len(totals) if totals else None,
        "peak_watts": max(totals, default=None),
        "alerts": [dict(alert) for alert in alerts],
        "threshold": room["alert_watts"],
    }


class Handler(BaseHTTPRequestHandler):
    """GET /history returns a room's analysis. POST /readings stores one message."""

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
        try:
            minutes = parse_minutes(query)
        except ValueError as error:
            return self.respond(400, {"error": str(error)})
        with closing(connect()) as db:
            result = get_history(db, query.get("room", [""])[0], minutes)
        if result is None:
            return self.respond(400, {"error": "Unknown room"})
        return self.respond(200, result)

    def do_POST(self):
        if self.path not in ("/readings", "/threshold"):
            return self.respond(404, {"error": "Unknown route"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError
            message = json.loads(self.rfile.read(length))
            if not isinstance(message["room"], str):
                raise ValueError
            with closing(connect()) as db, db:
                if self.path == "/threshold":
                    set_threshold(db, message["room"], message["watts"])
                else:
                    save_readings(db, message["room"], message["readings"])
        except (KeyError, TypeError, ValueError):
            return self.respond(400, {"error": "Invalid reading"})
        return self.respond(201, {"saved": True})


if __name__ == "__main__":
    try:
        threshold = load_threshold()
    except ValueError as error:
        raise SystemExit(str(error))
    with closing(connect()) as db, db:
        initialize(db, threshold)
    HTTPServer(("127.0.0.1", 8001), Handler).serve_forever()
