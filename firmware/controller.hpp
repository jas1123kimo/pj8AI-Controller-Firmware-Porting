#pragma once

#include <cstddef>
#include <cstdint>

struct Bus {
    virtual ~Bus() = default;
    virtual void write(std::uint32_t address, std::uint32_t value) = 0;
    virtual std::uint32_t read(std::uint32_t address) = 0;
    virtual unsigned hardware_check(const std::uint8_t* data, std::size_t size) = 0;
};

bool start_dma(Bus& bus, std::uint32_t bytes);
unsigned check_page(Bus& bus, const std::uint8_t* data, std::size_t size);
void ack_irq(Bus& bus);
