# CPT316 IoT monitoring

## Official project scope

We selected **Option 1 — Clean energy generation or energy usage monitoring** from the CPT316 Assignment 2 brief for Semester 1 2026/2027. Our project is an **IoT energy usage monitor** for two simulated rooms.

The C++ simulator will publish power readings in watts over MQTT. Node-RED will validate and route the readings in JavaScript. Python will store and analyze them in SQLite. The dashboard will show current power (W), power history, estimated energy usage (kWh) over a selected period, and sustained high usage alerts. Calculate energy from power and elapsed time between timestamped readings.

The current scaffold uses temperature readings. Its MQTT topics, API payloads, alert thresholds, dashboard labels and tests describe that prototype until the energy usage implementation is complete.

The three assignment languages are C++, JavaScript in Node-RED, and Python. SQLite stores readings.

| Owner | Area | Starter provided | Work to finish |
| --- | --- | --- | --- |
| Kzyer | C++ simulator and MQTT | Two rooms, periodic readings and a sustained heat scenario | Add adjustable publish interval and scenarios, handle broker disconnects, document how to demo each scenario |
| Chin Qian | Node-RED integration | MQTT subscription, JavaScript validation and routing, HTTP bridge to Python | Add clear connection and service status, handle recovery, inspect the flow during the demo |
| Elson | Python analysis and storage | SQLite persistence, history endpoint and three-reading alert rule | Add time range filtering, configurable thresholds and alert recovery coverage |
| Angela | Dashboard and integration demo | Node-RED served dashboard with room selection, recent readings and status | Add a temperature chart, polish dashboard states and prepare the end to end demo |

## Integration contract

- MQTT topic is `rooms/<room>/temperature`. Rooms are `room-a` and `room-b`.
- Messages are JSON objects with `room` and numeric `celsius`. Node-RED checks that the topic and room agree.
- Node-RED sends accepted readings to Python at `POST /readings`. Python assigns a UTC timestamp.
- The dashboard reads `GET /api/history?room=room-a` from Node-RED. Python returns recent readings oldest first and the current alert state.
- Keep the contract synchronized across modules and README when changing it. Keep local databases, executables and credentials out of Git.
- During review each owner demonstrates their component using the same room IDs and payload format.

## Dashboard progress tracker

Angela owns dashboard/index.html, dashboard/style.css, dashboard/app.js and the integration demo. Chin Qian owns node-red/flows.json and its routes for serving these files. Chin Qian owns Node-RED routes, Elson owns Python endpoints and analysis, and Kzyer owns simulator data. Checked items are already present in the scaffold.

### Data flow and existing endpoints

- [C++ simulator](simulator/main.cpp) publishes JSON such as `{"room":"room-a","celsius":34.0}` to `rooms/room-a/temperature`. Both rooms normally cycle from 23 to 24.5 °C. Room A periodically sends five readings at 34 °C. Each room publishes roughly every two seconds, and the simulator does not send timestamps.
- [Node-RED](node-red/flows.json) subscribes to `rooms/+/temperature`, validates the payload and topic, then sends it to Python with `POST /readings`.
- [Python](backend/server.py) timestamps each reading in UTC and stores it in SQLite. The **history API** below means browser `GET /api/history?room=<room>` on Node-RED, forwarded to Python `GET /history?room=<room>`. It returns `room`, up to 60 `readings` ordered oldest first (each with `celsius` and `recorded_at`), and `alert`. Python sets `alert` when the latest three readings all exceed 30 °C.

### Core dashboard

| Done | Display | Endpoint | Analysis and simulator data |
| --- | --- | --- | --- |
| [x] | Room selector | History API for the selected room | Query `room-a` or `room-b`, the two IDs published by C++. |
| [x] | Current temperature | History API | Show the latest `celsius` value for the selected room. |
| [x] | Current alert status | History API | Display Python's `alert` flag. Room A's five hot samples trigger the three-reading rule. |
| [ ] | Temperature trend chart | History API | Plot `recorded_at` against `celsius`. Draw a line at 30 °C to show where Room A's hot cycle crosses it. |
| [ ] | Hot-reading markers | History API | Mark each sample above 30 °C. The first and second hot samples can be marked before a sustained alert starts. |
| [ ] | Last updated and stale data | History API | Show the last `recorded_at`. After 10 seconds without a new reading, show “No recent data” beside the last value. Stop the simulator to exercise this state. |
| [x] | Recent readings list | History API | Show the newest 10 simulator readings with timestamps, newest first. |
| [x] | Empty and error states | History API | A fresh database before C++ publishes returns an empty array. A failed API request shows a history error. |

### Useful analytics and demo

| Done | Display | Endpoint | Analysis and simulator data |
| --- | --- | --- | --- |
| [ ] | Minimum, maximum, average and sample count | History API | Calculate these from the returned temperature values in the browser. Label the window by its actual sample count, up to 60 readings. |
| [ ] | Hot-reading count | History API | Count returned samples above 30 °C. One Room A heat cycle can contribute five hot samples during one alert. |
| [ ] | Room comparison cards | History API, once per room | Compare latest temperature, alert status and freshness. Room B stays normal during Room A's heat cycle. |
| [ ] | Alert demo | History API, once per room | Show Room A heating up, entering alert after its third hot sample and clearing on the next normal sample. Confirm Room B stays normal. |

### Stretch features

| Done | Display | Endpoint | Analysis and simulator data |
| --- | --- | --- | --- |
| [ ] | Two-room trend overlay | History API, once per room | Plot both simulated series on a shared time axis using their own timestamps. |
| [ ] | Rolling average | History API | Average the last five samples at each point to show a smoother trend through Room A's heat cycle. |
| [ ] | Alert timeline | History API for a preview. Proposed `GET /api/alerts?room=<room>` → Python `GET /alerts?room=<room>` for durable history. | Replay the three-reading rule over the visible samples for a preview. Python would persist alert transitions for a complete timeline across windows and restarts. |
| [ ] | Time range filter | Proposed `GET /api/history?room=<room>&minutes=15` → Python `GET /history?room=<room>&minutes=15` | Query SQLite by `recorded_at`. The current 60-sample limit covers about two minutes per room at the simulator's usual interval. |
| [ ] | Temperature histogram | History API | Count readings in temperature bins. Expect clusters around normal temperatures and 34 °C for Room A. |
| [ ] | Temperature heatmap | History API for both rooms for a short view. Proposed time range filter for longer views. | Average samples per room and time bucket. Give empty buckets their own style so gaps remain visible. |

The current history API covers the core tracker and useful analytics. The durable alert timeline and longer history filter need backend work before they can be marked complete.
