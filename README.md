# CPT316 IoT Energy Usage Monitor

CPT316 Assignment 2, Semester 1 2026/2027, **Option 1: Clean energy generation or energy usage monitoring**.

Two simulated rooms report their power use. The dashboard shows live power (W), power history, estimated energy (kWh) for a chosen period, and alerts for sustained high usage.

## Architecture

```
C++ simulator → MQTT (Mosquitto) → Node-RED → HTTP → Python → SQLite
Browser dashboard ⇄ HTTP and WebSocket ⇄ Node-RED → HTTP → Python
```

| Part | Language | Main paradigm | Role |
| --- | --- | --- | --- |
| [simulator/main.cpp](simulator/main.cpp) | C++ | Object-oriented | Each `PowerMeter` holds a room's state and publishes its readings |
| [node-red/flows.json](node-red/flows.json) | JavaScript | Flow-based, event-driven | Validates and routes messages, serves the dashboard, reports connection status |
| [backend/server.py](backend/server.py) | Python and SQL | Procedural, declarative (SQL) | Stores readings and calculates energy, average, peak and alerts |
| [dashboard/](dashboard) | HTML, CSS, JavaScript | Declarative, event-driven | Displays the data |

## Run on Windows

Install Mosquitto, Node.js, Python 3 and GCC. Add `C:\Program Files\mosquitto` to PATH. Open four PowerShell terminals in this folder and run one command in each, in this order:

```powershell
mosquitto -p 1883
```

```powershell
python backend/server.py
```

```powershell
npx.cmd --yes --package node-red@4.1.2 node-red --userDir ./node-red flows.json
```

```powershell
g++ -std=c++17 simulator/main.cpp -o simulator/sensor.exe; .\simulator\sensor.exe
```

## Run on macOS or Linux

With Mosquitto, Node-RED, Python 3 and a C++ compiler installed:

```bash
python3 run.py
```

This starts all four parts and stops them on Ctrl+C. Ports 1883, 8001 and 1880 must be free.

## Open

- Dashboard: http://localhost:1880/monitor
- Node-RED editor: http://localhost:1880

## Demo scenarios

The simulator takes a scenario and an interval in seconds (1 to 5, default 2): `sensor [cycle|normal|high] [interval]`. `run.py` accepts the same arguments, for example `python3 run.py high 1`.

| To show | Do this |
| --- | --- |
| Alert starting and clearing | Run `cycle` (default). Room A switches on a heavy load for 8 of every 30 readings. The alert starts at the third high reading and clears at the next normal one. |
| Normal use | Run `normal` |
| Continuous alert | Run `high` |
| Simulator outage | Stop the simulator. After 10 seconds both rooms show "No recent data". |
| Backend outage | Stop Python. The dashboard shows "Backend offline" and recovers after a restart. |
| Broker outage | Stop Mosquitto. The dashboard shows "MQTT offline". Node-RED and the simulator reconnect after a restart. |

## Calculations

- **Energy** uses the trapezoidal rule: average power of two neighbouring readings × seconds between them, summed and divided by 3,600,000 to give kWh. Gaps over 15 seconds are treated as outages and add nothing.
- **Alert**: three consecutive readings above 1500 W. Set the `ALERT_THRESHOLD` environment variable before starting Python to change the limit.

## Interfaces

MQTT topic `rooms/<room>/power`, with room `room-a` or `room-b`:

```json
{"room": "room-a", "watts": 712}
```

| Endpoint | Served by | Purpose |
| --- | --- | --- |
| `GET /api/history?room=room-a&minutes=15` | Node-RED, port 1880 | Readings, energy, average, peak and alerts. `minutes` is 1 to 10080. Without it, covers the latest 60 readings. |
| `GET /api/status` | Node-RED, port 1880 | MQTT and backend state, last save time and lost reading count |
| `ws://localhost:1880/ws/readings` | Node-RED, port 1880 | One message per saved reading |
| `POST /readings`, `GET /history` | Python, port 8001 | Used by Node-RED only |

Python timestamps readings in UTC when they arrive. Readings sent while Python is down are counted as lost and not replayed, because late timestamps would distort the energy estimate.

## Tests

```bash
python -m unittest discover -s tests -p test_backend.py
```

`tests/smoke.py` runs the whole system end to end, including a backend outage. GitHub Actions runs both on every push.
