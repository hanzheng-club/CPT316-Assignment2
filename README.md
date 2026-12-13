# CPT316 Room Temperature Monitor

The C++ simulator publishes two rooms' temperatures to a local MQTT broker. Node-RED validates the messages in JavaScript and forwards valid readings to Python over HTTP. Python stores the readings in SQLite and evaluates the alert rule. Node-RED serves the dashboard and proxies its history queries to Python.

## Run locally

The scaffold expects Mosquitto and its `mosquitto_pub` client, Node-RED, Python 3 and a C++ compiler. Start the following in separate terminals from this folder.

1. Start a local MQTT broker listening on port 1883, for example `mosquitto -p 1883`.
2. Run `python backend/server.py`. The Python service creates its SQLite database on first launch.
3. Run `node-red --userDir ./node-red flows.json`. If using an existing editor instead, import `node-red/flows.json` and deploy it.
4. With GCC on Windows, run `g++ -std=c++17 simulator/main.cpp -o simulator/sensor.exe` and then `./simulator/sensor.exe`. On Linux or macOS use `-o simulator/sensor` and run `./simulator/sensor`.
5. Open [the monitor](http://localhost:1880/monitor). Select Room A to see a high temperature alert after three consecutive readings above 30 °C. Room B stays at a normal temperature.

The dashboard polls for recent readings and shows a list. It is served by Node-RED using its built-in HTTP nodes. See [AGENTS.md](AGENTS.md) for the remaining work and ownership.
