# CPT316 IoT monitoring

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
