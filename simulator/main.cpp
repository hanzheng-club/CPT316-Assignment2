// Simulated appliances and motion sensors for two rooms, published over MQTT.
// Usage: sensor [cycle|normal|high|empty] [interval seconds, 1-5]
//   cycle   the kettle boils in Room A, then people leave Room B with everything on (default)
//   normal  both rooms are occupied and stay below the alert threshold
//   high    the kettle in Room A never switches off
//   empty   nobody is in either room, but everything is left on
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <memory>
#include <random>
#include <string>
#include <utility>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#else
#include <thread>
#endif

// What is happening in a room at one reading.
struct Moment {
    int sample;
    bool occupied;
    bool left_on;  // People went out without switching things off.
    bool boiling;
};

class Device {
public:
    explicit Device(std::string id) : id_(std::move(id)) {}
    virtual ~Device() = default;
    virtual int read(const Moment& now) = 0;
    const std::string& id() const { return id_; }

protected:
    // Real loads are never perfectly steady, so vary them by up to 4%.
    static int vary(int watts) {
        static std::mt19937 random{std::random_device{}()};
        std::uniform_int_distribution<int> noise(-watts / 25, watts / 25);
        return watts + noise(random);
    }

private:
    std::string id_;
};

// Uses the same power whenever it is switched on, such as lights.
class SteadyAppliance : public Device {
public:
    SteadyAppliance(std::string id, int watts) : Device(std::move(id)), watts_(watts) {}
    int read(const Moment& now) override {
        return now.occupied || now.left_on ? vary(watts_) : 0;
    }

private:
    int watts_;
};

// Has a compressor that switches itself on and off, such as a fridge.
class CoolingAppliance : public Device {
public:
    CoolingAppliance(std::string id, int running_watts, int idle_watts, bool always_on)
        : Device(std::move(id)), running_watts_(running_watts), idle_watts_(idle_watts),
          always_on_(always_on) {}
    int read(const Moment& now) override {
        if (!always_on_ && !now.occupied && !now.left_on) return 0;
        return vary(now.sample % 14 < 8 ? running_watts_ : idle_watts_);
    }

private:
    int running_watts_;
    int idle_watts_;
    bool always_on_;
};

class Kettle : public Device {
public:
    using Device::Device;
    int read(const Moment& now) override { return now.boiling ? vary(1500) : 0; }
};

class MotionSensor : public Device {
public:
    using Device::Device;
    int read(const Moment& now) override { return now.occupied; }
};

class Room {
public:
    explicit Room(std::string id) : id_(std::move(id)) {}

    void add(std::unique_ptr<Device> device) { devices_.push_back(std::move(device)); }

    // Send every device's reading in one message, so the room total is complete.
    bool publish(const Moment& now) const {
        std::string readings;
        for (const auto& device : devices_) {
            if (!readings.empty()) readings += ",";
            readings += "\\\"" + device->id() + "\\\":" + std::to_string(device->read(now));
        }
        const std::string command = "mosquitto_pub -h 127.0.0.1 -t rooms/" + id_ +
            "/readings -m \"{\\\"room\\\":\\\"" + id_ + "\\\",\\\"readings\\\":{" + readings + "}}\"";
        return std::system(command.c_str()) == 0;
    }

private:
    std::string id_;
    std::vector<std::unique_ptr<Device>> devices_;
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
    if ((scenario != "cycle" && scenario != "normal" && scenario != "high" && scenario != "empty") ||
        interval < 1 || interval > 5) {
        std::cerr << "Usage: sensor [cycle|normal|high|empty] [interval seconds, 1-5]\n";
        return 1;
    }

    Room room_a("room-a");
    room_a.add(std::make_unique<CoolingAppliance>("a-aircon", 850, 60, false));
    room_a.add(std::make_unique<Kettle>("a-kettle"));
    room_a.add(std::make_unique<SteadyAppliance>("a-projector", 280));
    room_a.add(std::make_unique<SteadyAppliance>("a-lights", 120));
    room_a.add(std::make_unique<MotionSensor>("a-motion"));

    Room room_b("room-b");
    room_b.add(std::make_unique<SteadyAppliance>("b-computers", 300));
    room_b.add(std::make_unique<CoolingAppliance>("b-fridge", 140, 10, true));
    room_b.add(std::make_unique<SteadyAppliance>("b-lights", 60));
    room_b.add(std::make_unique<SteadyAppliance>("b-fan", 50));
    room_b.add(std::make_unique<MotionSensor>("b-motion"));

    const bool cycle = scenario == "cycle";
    const bool empty = scenario == "empty";
    bool connected = true;
    for (int sample = 0; ; ++sample) {
        // The cycle repeats every 30 readings. Room A switches off when it empties, Room B does not.
        const int step = sample % 30;
        const bool a_away = cycle && step >= 22;
        const bool b_away = cycle && step >= 8 && step < 20;
        const bool boiling = scenario == "high" || (cycle && step >= 10 && step < 18);

        const bool sent_a = room_a.publish({sample, !a_away && !empty, empty, boiling});
        const bool sent_b = room_b.publish({sample, !b_away && !empty, true, false});

        // Each publish opens a new connection, so the next sample retries by itself.
        const bool sent = sent_a && sent_b;
        if (sent != connected) {
            std::cerr << (sent ? "Broker connection restored" : "Broker unavailable, retrying") << '\n';
            connected = sent;
        }
        wait_seconds(interval);
    }
}
