// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <stdint.h>

namespace entity_tap {
enum class Phase : uint8_t { idle, first, gap, second, release, done, aborted };

struct Sequence {
    Phase phase = Phase::idle;
    uint32_t deadline = 0;
    static constexpr uint32_t strike_us = 80000, gap_us = 100000, release_us = 200000;
    static constexpr uint32_t max_late_us = 5000;

    // Inlined in the IRAM timer ISR. Time starts at zero for each command.
    __attribute__((always_inline)) inline bool running() const {
        return phase == Phase::first || phase == Phase::gap ||
               phase == Phase::second || phase == Phase::release;
    }
    __attribute__((always_inline)) inline bool powered() const {
        return phase == Phase::first || phase == Phase::second;
    }
    void start() { phase = Phase::first; deadline = strike_us; }

    __attribute__((always_inline)) inline void advance(uint32_t now, bool safe) {
        if (!safe || now < deadline || now - deadline > max_late_us) {
            phase = Phase::aborted;
        } else if (phase == Phase::first) {
            phase = Phase::gap; deadline = now + gap_us;
        } else if (phase == Phase::gap) {
            phase = Phase::second; deadline = now + strike_us;
        } else if (phase == Phase::second) {
            phase = Phase::release; deadline = now + release_us;
        } else if (phase == Phase::release) {
            phase = Phase::done;
        } else {
            phase = Phase::aborted;
        }
    }
};
}
