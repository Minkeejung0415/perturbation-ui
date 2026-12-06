#pragma once
#include <stdexcept>

// GO must be acknowledged before BUSY can safely indicate completion.
// A short frame may finish before BUSY is observed high.
template<class Go, class Busy, class Expired>
void awaitSpiCompletion(Go go, Busy busy, Expired expired) {
    while (go()) {
        if (expired()) throw std::runtime_error("SPI GO acknowledgement timeout");
    }
    while (busy()) {
        if (expired()) throw std::runtime_error("SPI busy timeout");
    }
}
