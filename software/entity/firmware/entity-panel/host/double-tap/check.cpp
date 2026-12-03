// SPDX-License-Identifier: GPL-3.0-or-later
#include "src/entity/double_tap.cpp"
#include <cassert>
#include <cstring>

enum class Fault { none, hold, reset, alarm, planner, slow_parser, lost_irq };
Fault fault = Fault::none;
uint32_t inject_us;
void tick() {
    wall_us += 1000;
    auto& regs = TIMERG0.hw_timer[TIMER_1];
    if (regs.config.enable) regs.cnt_low += 1000;
    if (regs.config.enable && regs.config.alarm_en && regs.cnt_low >= regs.alarm_low && fault != Fault::lost_irq) {
        TIMERG0.int_st_timers.t1 = true;
        regs.config.alarm_en = false;
        alarm_isr(nullptr);
        TIMERG0.int_st_timers.t1 = false;
    }
}
void vTaskDelay(int) {
    tick();
    if (wall_us == inject_us) {
        switch (fault) {
            case Fault::reset: sys.abort = true; break;
            case Fault::hold: sys_rt_exec_state.value = 8; break;
            case Fault::alarm: sys_rt_exec_alarm = ExecAlarm::HardLimit; break;
            case Fault::planner: planned = true; break;
            case Fault::slow_parser: for (int i = 0; i < 110; i++) tick(); break;
            default: break;
        }
    }
}

void fresh() {
    fault = Fault::none; edges.clear(); wall_us = 0; inject_us = 0;
    TIMERG0.hw_timer[1].cnt_low = 0; sys = {}; sys_rt_exec_state.value = 0;
    planned = false; sys_rt_exec_alarm = ExecAlarm::None;
}
int main(int argc, char**) {
    if (argc > 1) {
        fail_timer = true;
        assert(entity_double_tap() == Error::SettingDisabled && edges.empty());
        return 0;
    }
    for (auto state : {State::Cycle, State::Alarm, State::Hold, State::Jog}) {
        sys.state = state; assert(entity_double_tap() == Error::IdleError);
    }
    fresh();
    planned = true; assert(entity_double_tap() == Error::IdleError); planned = false;
    sys_pl_data_inflight = true; assert(entity_double_tap() == Error::IdleError); sys_pl_data_inflight = false;
    gc_state.modal.spindle = SpindleState::Cw;
    assert(entity_double_tap() == Error::IdleError);
    gc_state.modal.spindle = SpindleState::Disable;
    Spindles::pwm.powered = true; assert(entity_double_tap() == Error::IdleError);
    assert(Spindles::pwm.powered); Spindles::pwm.powered = false;
    mode.value = true; assert(entity_double_tap() == Error::SettingDisabled); mode.value = false;
    spindle = &Spindles::other; assert(entity_double_tap() == Error::SettingDisabled); spindle = &Spindles::pwm;
    for (int flag = 2; flag <= 128; flag <<= 1) {
        sys_rt_exec_state.value = flag; assert(entity_double_tap() == Error::IdleError);
    }
    assert(edges.empty());
    fresh(); sys_rt_exec_state.value = 1; // passive status is permitted
    assert(entity_double_tap() == Error::Ok && wall_us == 460000);
    const std::vector<Edge> desired{{0,true},{80000,false},{180000,true},{260000,false}};
    assert(edges == desired && !Spindles::pwm.powered);
    for (auto error : {Fault::hold, Fault::reset, Fault::alarm, Fault::planner}) {
        for (uint32_t stamp : {10000u, 130000u, 210000u, 330000u}) {
            fresh(); fault = error; inject_us = stamp;
            assert(entity_double_tap() == Error::IdleError && wall_us == stamp && !Spindles::pwm.powered);
            assert(edges.size() == (stamp < 180000 ? 2 : 4));
        }
    }
    fresh(); fault = Fault::lost_irq;
    assert(entity_double_tap() == Error::IdleError && edges.size() == 2);
    assert(edges.back() == Edge(86000,false));
    fresh(); fault = Fault::slow_parser; inject_us = 30000;
    assert(entity_double_tap() == Error::IdleError && edges.size() == 2);
    assert(edges.back() == Edge(80000,false)); // IRQ switched off while parser was stopped.
    fresh(); assert(entity_double_tap() == Error::Ok && edges == desired);
}
