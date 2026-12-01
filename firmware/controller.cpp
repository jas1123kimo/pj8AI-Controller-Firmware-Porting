#include "controller.hpp"

namespace {
constexpr std::uint32_t kDmaLength = 0x10;
constexpr std::uint32_t kDmaControl = 0x14;
constexpr std::uint32_t kStartMask = 0x1;
constexpr std::uint32_t kLengthUnit = 1;
constexpr std::uint32_t kIrqStatus = 0x30;

// One parity bit illustrates the software path in this host-side example.
[[maybe_unused]] unsigned software_check(const std::uint8_t* data, std::size_t size) {
    unsigned parity = 0;
    for (std::size_t i = 0; i < size; ++i) {
        for (unsigned bits = data[i]; bits != 0; bits >>= 1) {
            parity ^= bits & 1U;
        }
    }
    return parity;
}
}  // namespace

bool start_dma(Bus& bus, std::uint32_t bytes) {
    if (bytes == 0 || bytes % kLengthUnit != 0) {
        return false;
    }
    bus.write(kDmaLength, bytes / kLengthUnit);
    bus.write(kDmaControl, kStartMask);
    return true;
}

unsigned check_page([[maybe_unused]] Bus& bus, const std::uint8_t* data, std::size_t size) {
    return software_check(data, size);
}

void ack_irq(Bus& bus) {
    (void)bus.read(kIrqStatus);
}
