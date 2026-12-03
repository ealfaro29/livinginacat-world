// SPDX-License-Identifier: GPL-3.0-or-later
#include "../Grbl.h"
#if defined(ENTITY_TS24_DOUBLE_TAP) && defined(MACHINE_TYPE_COREXY)
#include "../Spindles/PWMSpindle.h"
#include "double_tap.h"
#include <driver/timer.h>
#include <soc/timer_group_struct.h>

static_assert(SPINDLE_OUTPUT_PIN == GPIO_NUM_32, "Entity TS24 coil wiring");
static_assert(STEP_TIMER_GROUP != TIMER_GROUP_0 || STEP_TIMER_INDEX != TIMER_1, "stepper timer conflict");
namespace Spindles { extern PWM pwm; }
namespace {
using entity_tap::Phase;
entity_tap::Sequence sequence;
portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
uint32_t last_poll;
constexpr uint32_t max_poll_gap_us = 15000;
auto& timer_regs = TIMERG0.hw_timer[TIMER_1];

inline __attribute__((always_inline)) uint32_t counter_us() {
    timer_regs.update = 1;
    return timer_regs.cnt_low;
}
inline __attribute__((always_inline)) bool allowed() {
    ExecState events;
    events.value = sys_rt_exec_state.value;
    events.bit.statusReport = false;
    return sys.state == State::Idle && !sys.abort && !sys.soft_limit && !sys.suspend.value &&
           !sys.step_control.executeHold && !sys.step_control.executeSysMotion &&
           !cycle_stop && !events.value && sys_rt_exec_alarm == ExecAlarm::None &&
           !sys.spindle_stop_ovr.value && !sys_rt_exec_accessory_override.bit.spindleOvrStop &&
           sys.spindle_speed_ovr == 100 && sys_rt_s_override == 100 &&
           gc_state.modal.spindle == SpindleState::Disable && !sys.spindle_speed;
}
inline __attribute__((always_inline)) void arm_alarm() {
    timer_regs.alarm_high = 0;
    timer_regs.alarm_low = sequence.deadline;
    timer_regs.config.alarm_en = TIMER_ALARM_EN;
}
inline __attribute__((always_inline)) void finish() {
    Spindles::pwm.entity_coil(false);
    timer_regs.config.enable = TIMER_PAUSE;
    timer_regs.config.alarm_en = TIMER_ALARM_DIS;
    TIMERG0.int_clr_timers.val = 1u << TIMER_1;
}

void IRAM_ATTR transition(void*) {
    portENTER_CRITICAL_ISR(&lock);
    const bool pending = TIMERG0.int_st_timers.t1;
    TIMERG0.int_clr_timers.val = 1u << TIMER_1;
    if (pending && sequence.running()) {
        const uint32_t now = counter_us();
        // The parser is exclusively occupied by this command. Require its fresh
        // planner/USB checks before energizing the second strike.
        sequence.advance(now, allowed() && now - last_poll <= max_poll_gap_us);
        if (sequence.running()) {
            arm_alarm(); // schedule cutoff before writing duty
            Spindles::pwm.entity_coil(sequence.powered());
        } else {
            finish();
        }
    }
    portEXIT_CRITICAL_ISR(&lock);
}

bool init_timer() {
    timer_config_t config = {};
    config.divider = TIMER_BASE_CLK / 1000000;
    config.counter_dir = TIMER_COUNT_UP;
    config.counter_en = TIMER_PAUSE;
    config.alarm_en = TIMER_ALARM_DIS;
    config.intr_type = TIMER_INTR_LEVEL;
    config.auto_reload = false;
    // Makerbase drives XY with group 0, timer 0. Timer 1 is reserved here
    // for the coil, independent of delays in the serial task.
    return timer_init(TIMER_GROUP_0, TIMER_1, &config) == ESP_OK &&
           timer_set_counter_value(TIMER_GROUP_0, TIMER_1, 0) == ESP_OK &&
           timer_isr_register(TIMER_GROUP_0, TIMER_1, transition, nullptr,
                              ESP_INTR_FLAG_IRAM | ESP_INTR_FLAG_LEVEL2, nullptr) == ESP_OK &&
           timer_enable_intr(TIMER_GROUP_0, TIMER_1) == ESP_OK;
}
bool stationary() {
    return allowed() && !plan_get_current_block() && !sys_pl_data_inflight &&
           sys_probe_state == Probe::Off;
}
}

Error entity_double_tap() {
    if (!stationary() || gc_state.modal.spindle != SpindleState::Disable ||
        spindle->get_state() != SpindleState::Disable)
        return Error::IdleError;
    if (spindle != &Spindles::pwm || laser_mode->get() || !Spindles::pwm.entity_coil_ready())
        return Error::SettingDisabled;
    static const bool initialized = init_timer();
    if (!initialized) return Error::SettingDisabled;
    portENTER_CRITICAL(&lock);
    if (!stationary() || sequence.running()) {
        portEXIT_CRITICAL(&lock);
        return Error::IdleError;
    }
    timer_regs.load_high = 0;
    timer_regs.load_low = 0;
    timer_regs.reload = 1;
    TIMERG0.int_clr_timers.val = 1u << TIMER_1;
    last_poll = 0;
    sequence.start();
    arm_alarm();
    timer_regs.config.enable = TIMER_START;
    Spindles::pwm.entity_coil(true);
    portEXIT_CRITICAL(&lock);

    // Independent time base: fail off within one parser tick of a missed
    // deadline even if group 0 timer 1 stopped counting or lost its IRQ.
    Phase watched = Phase::first;
    int64_t phase_start = esp_timer_get_time();
    for (;;) {
        portENTER_CRITICAL(&lock);
        const int64_t now = esp_timer_get_time();
        if (sequence.phase != watched) {
            watched = sequence.phase;
            phase_start = now;
        }
        const uint32_t duration = sequence.powered() ? entity_tap::Sequence::strike_us :
            (watched == Phase::gap ? entity_tap::Sequence::gap_us : entity_tap::Sequence::release_us);
        if (sequence.running() && (!stationary() || now - phase_start > duration + entity_tap::Sequence::max_late_us)) {
            sequence.phase = Phase::aborted;
            finish();
        }
        last_poll = counter_us();
        const Phase phase = sequence.phase;
        portEXIT_CRITICAL(&lock);
        if (phase == Phase::done) return Error::Ok;
        if (phase == Phase::aborted) return Error::IdleError;
        vTaskDelay(1);
    }
}
#endif
