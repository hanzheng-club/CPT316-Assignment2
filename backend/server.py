import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

DATABASE = Path(__file__).with_name("readings.sqlite3")
ROOMS = {"room-a", "room-b"}
THRESHOLD = 30


def get_history(db, room):
    rows = db.execute(
        """SELECT celsius, recorded_at FROM readings
           WHERE room = ? ORDER BY id DESC LIMIT 60""",
        (room,),
    ).fetchall()
    readings = [{"celsius": value, "recorded_at": ts} for value, ts in reversed(rows)]
    latest = readings[-3:]
    alert = len(latest) == 3 and all(row["celsius"] > THRESHOLD for row in latest)
    return {"room": room, "readings": readings, "alert": alert}


class Handler(BaseHTTPRequestHandler):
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
        room = parse_qs(url.query).get("room", [""])[0]
        if room not in ROOMS:
            return self.respond(400, {"error": "Unknown room"})
        with closing(sqlite3.connect(DATABASE)) as db:
            return self.respond(200, get_history(db, room))

    def do_POST(self):
        if self.path != "/readings":
            return self.respond(404, {"error": "Unknown route"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 4096:
                raise ValueError
            reading = json.loads(self.rfile.read(length))
            room = reading["room"]
            value = reading["celsius"]
            if not isinstance(room, str) or room not in ROOMS:
                raise ValueError
            if type(value) not in (int, float) or not -80 <= value <= 100:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            return self.respond(400, {"error": "Invalid reading"})
        with closing(sqlite3.connect(DATABASE)) as db, db:
            db.execute(
                "INSERT INTO readings (room, celsius, recorded_at) VALUES (?, ?, ?)",
                (room, value, datetime.now(timezone.utc).isoformat()),
            )
        return self.respond(201, {"saved": True})


if __name__ == "__main__":
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS readings (
            id INTEGER PRIMARY KEY, room TEXT NOT NULL,
            celsius REAL NOT NULL, recorded_at TEXT NOT NULL
        )""")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
