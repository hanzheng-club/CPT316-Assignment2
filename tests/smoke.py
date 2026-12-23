"""Exercise the real broker, simulator, Node-RED flow and Python service."""
import json
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from shutil import copyfile, copytree
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:1880"


def get(path):
    with urlopen(BASE + path, timeout=2) as response:
        return response.read()


def history(room):
    return json.loads(get("/api/history?room=" + room))


def wait_for(check, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except (URLError, TimeoutError):
            pass
        time.sleep(0.25)
    raise AssertionError("Timed out waiting for " + check.__name__)


def dashboard_ready():
    return b"Energy Monitor" in get("/monitor")


def backend_ready():
    return history("room-a")["readings"] == []


def both_rooms_report():
    return all(history(room)["readings"] for room in ("room-a", "room-b"))


def high_usage_detected():
    high = history("room-a")
    return high["alert"] and all(
        reading["watts"] > 1500 for reading in high["readings"][-3:]
    )


def usage_recovered():
    high = history("room-a")
    return not high["alert"] and high["readings"][-1]["watts"] <= 1500


def status():
    return json.loads(get("/api/status"))


def services_connected():
    state = status()
    return state["mqtt"] == "connected" and state["backend"] == "up"


def outage_reported():
    return status()["backend"] == "down"


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main():
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        work = Path(directory)
        copyfile(ROOT / "backend/server.py", work / "server.py")
        copyfile(ROOT / "node-red/flows.json", work / "flows.json")
        copytree(ROOT / "dashboard", work / "dashboard")

        def start(*command):
            process = subprocess.Popen(command, cwd=work)
            stack.callback(stop, process)
            return process

        start("mosquitto", "-p", "1883")
        backend = start(sys.executable, str(work / "server.py"))
        start(str(ROOT / "node_modules/.bin/node-red"), "--userDir", directory, "flows.json")
        wait_for(dashboard_ready)
        assert b"refresh" in get("/monitor/app.js")
        assert b"--room-a" in get("/monitor/style.css")
        wait_for(backend_ready)
        try:
            history("missing")
        except HTTPError as error:
            assert error.code == 400
        else:
            raise AssertionError("Unknown room should return HTTP 400")

        start(str(ROOT / "node_modules/.bin/sensor.exe"), "cycle", "1")
        wait_for(both_rooms_report)
        wait_for(high_usage_detected)
        normal = history("room-b")
        assert not normal["alert"] and all(
            reading["watts"] <= 1500 for reading in normal["readings"]
        )
        wait_for(usage_recovered)
        high = history("room-a")
        assert high["energy_kwh"] > normal["energy_kwh"] > 0
        assert high["alerts"][-1]["ended_at"]
        wait_for(services_connected)
        stop(backend)
        wait_for(outage_reported)
        try:
            history("room-a")
        except HTTPError as error:
            assert error.code == 502
        else:
            raise AssertionError("History should return HTTP 502 while Python is down")
        start(sys.executable, str(work / "server.py"))
        wait_for(services_connected)
        assert history("room-a")["readings"]
        print("Smoke test passed")


if __name__ == "__main__":
    main()
