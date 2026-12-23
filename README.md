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

## Run

Works on Windows, macOS and Linux.

1. Install [Node.js](https://nodejs.org), [Python 3](https://www.python.org), [Mosquitto](https://mosquitto.org/download/) and a C++ compiler (`g++`; on Windows, MinGW-w64).
2. On Windows, add `C:\Program Files\mosquitto` to PATH, then reopen the terminal.
3. In this folder, install Node-RED and the launcher once:

```bash
npm install
```

4. Start everything. Ctrl+C stops it.

```bash
npm run dev
```

Ports 1883, 8001 and 1880 must be free. On Windows, Mosquitto may already run as a service. The `mqtt` line then reports that port 1883 is in use, but everything else works with the service.

To stop and restart one part during a demo, run each in its own terminal instead: `npm run mqtt`, `npm run backend`, `npm run flow`, and `npm run build` followed by `npm run sensor`.

## Open

- Dashboard: http://localhost:1880/monitor
- Node-RED editor: http://localhost:1880

## Demo scenarios

Add a scenario (`cycle`, `normal` or `high`) and an interval in seconds (1 to 5, default 2) after `--`, for example `npm run dev -- high 1` or `npm run sensor -- high 1`. In PowerShell, quote the dashes: `npm run dev '--' high 1`.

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
npm test
```

`tests/smoke.py` runs the whole system end to end, including a backend outage, on macOS or Linux after `npm run build`. GitHub Actions runs both on every push, and checks `npm run dev` on Windows and Linux.
