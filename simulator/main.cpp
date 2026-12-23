// Simulated power meters for two rooms, published over MQTT.
// Usage: sensor [cycle|normal|high] [interval seconds, 1-5]
//   cycle   Room A switches a heavy load on and off (default)
//   normal  both rooms stay below the alert threshold
//   high    Room A keeps the heavy load on
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <random>
#include <string>
#ifdef _WIN32
#include <windows.h>
#else
#include <thread>
#endif

class PowerMeter {
public:
    PowerMeter(std::string room, int base_watts) : room_(room), base_watts_(base_watts) {}

    // Base load with small fluctuations, plus 1300 W while the heavy load is on.
    int read(bool heavy_load) {
        std::uniform_int_distribution<int> noise(-40, 40);
        return base_watts_ + noise(random_) + (heavy_load ? 1300 : 0);
    }

    bool publish(int watts) const {
        const std::string payload = "{\\\"room\\\":\\\"" + room_ +
            "\\\",\\\"watts\\\":" + std::to_string(watts) + "}";
        const std::string command = "mosquitto_pub -h 127.0.0.1 -t rooms/" + room_ +
            "/power -m \"" + payload + "\"";
        return std::system(command.c_str()) == 0;
    }

private:
    std::string room_;
    int base_watts_;
    std::mt19937 random_{std::random_device{}()};
};

void wait_seconds(int seconds) {
#ifdef _WIN32
    Sleep(seconds * 1000);
#else
    std::this_thread::sleep_for(std::chrono::seconds(seconds));
#endif
}

int main(int argc, char* argv[]) {
    const std::string scenario = argc > 1 ? argv[1] : "cycle";
    const int interval = argc > 2 ? std::atoi(argv[2]) : 2;
    if ((scenario != "cycle" && scenario != "normal" && scenario != "high") ||
        interval < 1 || interval > 5) {
        std::cerr << "Usage: sensor [cycle|normal|high] [interval seconds, 1-5]\n";
        return 1;
    }

    PowerMeter room_a("room-a", 700);
    PowerMeter room_b("room-b", 350);
    bool connected = true;
    for (int sample = 0; ; sample = (sample + 1) % 30) {
        const bool heavy_load = scenario == "high" ||
            (scenario == "cycle" && sample >= 10 && sample < 18);
        const bool sent_a = room_a.publish(room_a.read(heavy_load));
        const bool sent_b = room_b.publish(room_b.read(false));

        // Each publish opens a new connection, so the next sample retries by itself.
        const bool sent = sent_a && sent_b;
        if (sent != connected) {
            std::cerr << (sent ? "Broker connection restored" : "Broker unavailable, retrying") << '\n';
            connected = sent;
        }
        wait_seconds(interval);
    }
}
