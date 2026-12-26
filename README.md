# CPT316 IoT Energy Usage Monitor

CPT316 Assignment 2, Semester 1 2026/2027, **Option 1: Clean energy generation or energy usage monitoring**.

Two simulated rooms report the power of every appliance and whether anyone is there. The dashboard shows live power (W), power history, occupancy, energy (kWh) and cost (RM) per appliance, and alerts for high usage and for appliances left on in an empty room. The high usage limit of each room can be changed on the dashboard.

## Architecture

```
C++ simulator → MQTT (Mosquitto) → Node-RED → HTTP → Python → SQLite
Browser dashboard ⇄ HTTP and WebSocket ⇄ Node-RED → HTTP → Python
```

| Part | Language | Main paradigm | Role |
| --- | --- | --- | --- |
| [simulator/main.cpp](simulator/main.cpp) | C++ | Object-oriented | Each `Room` holds its devices and publishes their readings. Appliance types inherit from `Device` |
| [node-red/flows.json](node-red/flows.json) | JavaScript | Flow-based, event-driven | Validates and routes messages, serves the dashboard, reports connection status |
| [backend/server.py](backend/server.py) | Python and SQL | Procedural, declarative (SQL) | Stores readings, raises alerts and calculates energy, cost, average and peak |
| [dashboard/](dashboard) | HTML, CSS, JavaScript | Declarative, event-driven | Displays the data |

## Database

```mermaid
erDiagram
    TARIFF ||--o{ ROOM : prices
    ROOM ||--|{ DEVICE : contains
    ROOM ||--o{ ALERT : triggers
    DEVICE ||--o{ READING : records
    TARIFF {
        INTEGER id PK
        TEXT name
        REAL peak_rate
        REAL offpeak_rate
        INTEGER peak_start
        INTEGER peak_end
    }
    ROOM {
        TEXT id PK
        TEXT name
        INTEGER tariff_id FK
        REAL alert_watts
        REAL empty_watts
    }
    DEVICE {
        TEXT id PK
        TEXT room_id FK
        TEXT name
        TEXT kind
    }
    READING {
        INTEGER id PK
        TEXT device_id FK
        REAL value
        TEXT recorded_at
    }
    ALERT {
        INTEGER id PK
        TEXT room_id FK
        TEXT kind
        TEXT started_at
        TEXT ended_at
        REAL peak_watts
        REAL limit_watts
    }
```

Python creates `backend/energy.sqlite3` with the tariffs, rooms and devices on its first start. To start again with no readings, stop everything and delete that file.

## Setup on Windows

### 1. Install the programs

`npm install` only adds Node-RED and the launcher. These four must be installed first. Run in PowerShell:

```powershell
winget install -e --id OpenJS.NodeJS.LTS
```

```powershell
winget install -e --id Python.Python.3.13
```

```powershell
winget install -e --id EclipseFoundation.Mosquitto
```

```powershell
winget install -e --id BrechtSanders.WinLibs.POSIX.UCRT
```

The last one is the C++ compiler (`g++`). Without winget, use the installers from [Node.js](https://nodejs.org), [Python](https://www.python.org/downloads/) (tick **Add python.exe to PATH**), [Mosquitto](https://mosquitto.org/download/) and [WinLibs](https://winlibs.com).

### 2. Add Mosquitto to PATH

The Mosquitto installer does not do this itself.

1. Press Start, search for **Edit environment variables for your account** and open it.
2. Select **Path** under user variables, then **Edit**, then **New**.
3. Enter `C:\Program Files\mosquitto` and select **OK** in both windows.
4. Close every terminal, including VS Code, and open a new one. Open terminals keep the old PATH.

### 3. Check

Each command should print a version or a path:

```powershell
node --version
```

```powershell
python --version
```

```powershell
g++ --version
```

```powershell
where.exe mosquitto mosquitto_pub
```

If one is not recognised, add its folder to PATH in the same way as step 2:

| Command | Usual folder |
| --- | --- |
| `node` | `C:\Program Files\nodejs` |
| `python` | `%LOCALAPPDATA%\Programs\Python\Python313` |
| `mosquitto` | `C:\Program Files\mosquitto` |
| `g++` | The `mingw64\bin` folder inside the WinLibs folder, or `C:\msys64\ucrt64\bin` for MSYS2 |

### 4. Install the project

In the project folder, once:

```powershell
npm install
```

## Setup on macOS and Linux

macOS: `xcode-select --install`, then `brew install node python mosquitto`.

Ubuntu: `sudo apt install python3 g++ mosquitto mosquitto-clients`, then `sudo systemctl disable --now mosquitto` to free port 1883. Install Node.js 20 or newer from [nodejs.org](https://nodejs.org).

Then run `npm install` in the project folder.

## Run

Compile the simulator and start everything. Ctrl+C stops it.

```bash
npm run dev
```

To stop and restart one part during a demo, run each in its own terminal instead: `npm run mqtt`, `npm run backend`, `npm run flow`, and `npm run build` followed by `npm run sensor`.

### If something goes wrong

| Problem | Fix |
| --- | --- |
| `npm.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again |
| `'mosquitto'` or `'g++' is not recognized` | Repeat steps 2 and 3 of the setup in a new terminal |
| `python` opens the Microsoft Store | Turn off the `python.exe` alias under Settings > Apps > Advanced app settings > App execution aliases |
| The `mqtt` line says port 1883 is in use | Mosquitto is already running as a Windows service. Everything else works with it |
| Port 1880 or 8001 is in use | Close the other terminal that is still running the project |

## Open

- Dashboard: http://localhost:1880/monitor
- Node-RED editor: http://localhost:1880

## Demo scenarios

Add a scenario (`cycle`, `normal`, `high` or `empty`) and an interval in seconds (1 to 5, default 2) after `--`, for example `npm run dev -- high 1` or `npm run sensor -- high 1`. In PowerShell, quote the dashes: `npm run dev '--' high 1`.

| To show | Do this |
| --- | --- |
| Both alerts starting and clearing | Run `cycle` (default), which repeats every 30 readings. People leave Room B with everything on for 12 readings, which raises "Left on". The kettle boils in Room A for 8 readings, which raises "High usage". |
| Empty room without an alert | Run `cycle`. Room A empties for the last 8 readings, but everything is switched off. |
| Normal use | Run `normal` |
| Continuous high usage alert | Run `high` |
| Continuous left on alert | Run `empty` |
| Changing the alert threshold | Run `normal` and set Room A to 800 W on the dashboard. "High usage" starts within about 20 seconds. Set it back to 1500 W and the alert ends at the next reading. |
| Simulator outage | Stop the simulator. After 10 seconds both rooms show "No recent data". |
| Backend outage | Stop Python. The dashboard shows "Backend offline" and recovers after a restart. |
| Broker outage | Stop Mosquitto. The dashboard shows "MQTT offline". Node-RED and the simulator reconnect after a restart. |

## Calculations

- **Energy** uses the trapezoidal rule for each appliance: average power of two neighbouring readings × seconds between them, summed and divided by 3,600,000 to give kWh. Gaps over 15 seconds are treated as outages and add nothing.
- **Cost** is the energy between two readings × the rate at that time. Room A uses the TNB Time of Use tariff (RM 0.2852 per kWh from 2 pm to 10 pm on weekdays, otherwise RM 0.2443) and Room B the General tariff (RM 0.2703). These are the [TNB domestic](https://www.tnb.com.my/residential/pricing-tariffs) energy charges from July 2025 for up to 1,500 kWh a month. Capacity, network and retail charges are left out, and public holidays count as normal days.
- **High usage** alert: three consecutive readings of a room above its alert threshold, 1500 W by default. Change it with **Limit** in the room's card on the dashboard. The new limit applies from the next reading and is kept after a restart. The `ALERT_THRESHOLD` environment variable only sets the starting limit when the database is first created.
- **Left on** alert: three consecutive readings of an empty room above its `empty_watts` (100 W in Room A, 200 W in Room B, where the fridge always runs).
- Both alerts end at the next normal reading, or at the last reading before an outage.
- Each alert records the limit it went over, so changing a limit later does not rewrite old alerts.

## Interfaces

MQTT topic `rooms/<room>/readings`, with room `room-a` or `room-b`. A message must hold every device of the room. Appliances report watts, and motion sensors report 1 (occupied) or 0 (empty).

```json
{"room": "room-b", "readings": {"b-computers": 302, "b-fridge": 141, "b-lights": 60, "b-fan": 49, "b-motion": 1}}
```

| Endpoint | Served by | Purpose |
| --- | --- | --- |
| `GET /api/history?room=room-a&minutes=15` | Node-RED, port 1880 | Room total and occupancy at each reading, energy and cost per appliance, average, peak and alerts. `minutes` is 1 to 1440, default 15. |
| `POST /api/threshold` | Node-RED, port 1880 | Changes the high usage limit of one room, for example `{"room": "room-a", "watts": 800}`. `watts` is above 0 and up to 10000. |
| `GET /api/status` | Node-RED, port 1880 | MQTT and backend state, last save time and lost message count |
| `ws://localhost:1880/ws/readings` | Node-RED, port 1880 | One message per saved room message |
| `POST /readings`, `POST /threshold`, `GET /history` | Python, port 8001 | Used by Node-RED only |

Python timestamps readings in UTC when they arrive. Readings sent while Python is down are counted as lost and not replayed, because late timestamps would distort the energy estimate.

## Tests

```bash
npm test
```

`tests/smoke.py` runs the whole system end to end, including a backend outage, on macOS or Linux after `npm run build`. GitHub Actions runs both on every push, and checks `npm run dev` on Windows and Linux.
