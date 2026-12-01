#include "controller.hpp"

#include <array>
#include <iostream>
#include <string_view>
#include <utility>
#include <vector>

// This register model starts with two IRQs pending. Acknowledge only bit 0 on V2.
class SimBus final : public Bus {
public:
    explicit SimBus(bool read_clears) : read_clears_(read_clears) {}
    std::vector<std::pair<std::uint32_t, std::uint32_t>> writes;
    unsigned hardware_calls = 0;
    std::uint32_t pending = 3;

    void write(std::uint32_t address, std::uint32_t value) override {
        writes.emplace_back(address, value);
        if (address == 0x30 && !read_clears_) {
            pending &= ~value;
        }
    }

    std::uint32_t read(std::uint32_t address) override {
        if (address != 0x30) {
            return 0;
        }
        auto prior = pending;
        if (read_clears_) {
            pending = 0;
        }
        return prior;
    }

    unsigned hardware_check(const std::uint8_t* data, std::size_t size) override {
        ++hardware_calls;
        unsigned parity = 0;
        for (std::size_t i = 0; i < size; ++i) {
            for (unsigned bit = 0; bit < 8; ++bit) {
                parity ^= (data[i] >> bit) & 1U;
            }
        }
        return parity;
    }
private:
    bool read_clears_;
};

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    SimBus bus(std::string_view(argv[1]) == "read-to-clear");
    for (std::uint32_t bytes : {16U, 3U, 0U}) {
        bus.writes.clear();
        bool accepted = start_dma(bus, bytes);
        std::cout << "dma " << bytes << ' ' << accepted;
        for (const auto& [address, value] : bus.writes) {
            std::cout << ' ' << address << ' ' << value;
        }
        std::cout << '\n';
    }
    for (auto page : {std::array<std::uint8_t, 2>{0xf0, 1}, {0xaa, 0x55}}) {
        unsigned parity = check_page(bus, page.data(), page.size());
        std::cout << "ecc " << parity << ' ' << bus.hardware_calls << '\n';
    }
    ack_irq(bus);
    std::cout << "irq " << bus.pending << '\n';
}
