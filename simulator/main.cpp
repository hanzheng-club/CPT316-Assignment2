#include <chrono>
#include <cstdlib>
#include <iostream>
#include <string>
#ifdef _WIN32
#include <windows.h>
#else
#include <thread>
#endif

double temperature(int sample, bool heated_room) {
    if (heated_room && sample % 12 >= 3 && sample % 12 <= 7) {
        return 34.0;
    }
    return 23.0 + (sample % 4) * 0.5;
}

bool publish(const std::string& room, double celsius) {
    const std::string payload = "{\\\"room\\\":\\\"" + room +
        "\\\",\\\"celsius\\\":" + std::to_string(celsius) + "}";
    const std::string command = "mosquitto_pub -h 127.0.0.1 -t rooms/" + room +
        "/temperature -m \"" + payload + "\"";
    return std::system(command.c_str()) == 0;
}

int main() {
    for (int sample = 0; ; sample = (sample + 1) % 12) {
        for (const std::string room : {"room-a", "room-b"}) {
            const double celsius = temperature(sample, room == "room-a");
            if (!publish(room, celsius)) {
                std::cerr << "Could not publish " << room << '\n';
            }
        }
#ifdef _WIN32
        Sleep(2000);
#else
        std::this_thread::sleep_for(std::chrono::seconds(2));
#endif
    }
}
