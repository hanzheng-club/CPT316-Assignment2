# CPT316 IoT monitoring

## Official project scope

We selected **Option 1 — Clean energy generation or energy usage monitoring** from the CPT316 Assignment 2 brief for Semester 1 2026/2027. Our project is an **IoT energy usage monitor** for two simulated rooms.

The three assignment languages are C++, JavaScript in Node-RED, and Python. SQLite stores readings. See [README.md](README.md) for the architecture, interfaces, calculations and how to run it.

| Owner | Area | Files |
| --- | --- | --- |
| Kzyer | C++ simulator and MQTT | `simulator/main.cpp` |
| Chin Qian | Node-RED integration | `node-red/flows.json` |
| Elson | Python analysis and storage | `backend/server.py`, `tests/test_backend.py` |
| Angela | Dashboard and integration demo | `dashboard/`, demo scenarios in the README |

## Integration contract

- MQTT topic is `rooms/<room>/readings`. Rooms are `room-a` and `room-b`.
- Messages are JSON objects with `room` and `readings`, which maps every device ID of that room to a number: watts from 0 to 10000 for an appliance, 0 or 1 for a motion sensor. Node-RED checks the format and that the topic and room agree. Python checks the device IDs.
- Device IDs in `simulator/main.cpp` and `DEVICES` in `backend/server.py` must match.
- Node-RED sends accepted readings to Python at `POST /readings`. Python assigns a UTC timestamp.
- The dashboard reads `GET /api/history` and `GET /api/status` from Node-RED, and refreshes on each `/ws/readings` message.
- `MAX_GAP_SECONDS` in `backend/server.py` and `GAP_MS` in `dashboard/app.js` must match.
- Keep the contract synchronized across modules and README when changing it. Keep local databases, executables and credentials out of Git.
- During review each owner demonstrates their component using the same room IDs and payload format.

## Dashboard

- Keep it plain: labels and values only, no text explaining what the page does.
- Room A is blue and Room B is orange everywhere. Red means a problem. Grey in the occupancy strip means empty.

## Not built

Rolling average, power histogram, heatmap and periods over one hour are out of scope. The API accepts up to one day, but returns every reading, so longer dashboard periods need averaging in Python first.
