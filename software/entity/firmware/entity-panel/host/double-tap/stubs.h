// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <cstdint>
#include <utility>
#include <vector>

#define IRAM_ATTR
#define ENTITY_TS24_DOUBLE_TAP
#define MACHINE_TYPE_COREXY
#define portENTER_CRITICAL(x) (void)(x)
#define portEXIT_CRITICAL(x) (void)(x)
#define portENTER_CRITICAL_ISR(x) (void)(x)
#define portEXIT_CRITICAL_ISR(x) (void)(x)

using portMUX_TYPE = int;
enum { GPIO_NUM_32 = 32, SPINDLE_OUTPUT_PIN = GPIO_NUM_32, TIMER_GROUP_0 = 0,
       STEP_TIMER_GROUP = 0, STEP_TIMER_INDEX = 0, TIMER_1 = 1, TIMER_PAUSE = 0,
       TIMER_START = 1, TIMER_ALARM_DIS = 0, TIMER_ALARM_EN = 1, TIMER_COUNT_UP = 1,
       TIMER_INTR_LEVEL = 1, TIMER_BASE_CLK = 80000000, ESP_INTR_FLAG_IRAM = 1,
       ESP_INTR_FLAG_LEVEL2 = 2, ESP_OK = 0, portMUX_INITIALIZER_UNLOCKED = 0 };
enum class Error { Ok, IdleError, SettingDisabled };
enum class State { Idle, Cycle, Alarm, Hold, Jog };
enum class SpindleState { Disable, Cw };
enum class ExecAlarm { None, HardLimit };
enum class Probe { Off, Active };
struct StateVars {
    State state = State::Idle;
    bool abort = false, soft_limit = false;
    struct { uint8_t value; } suspend{}, spindle_stop_ovr{};
    struct { bool executeHold, executeSysMotion; } step_control{};
    int spindle_speed_ovr = 100, spindle_speed = 0;
} sys;
union ExecState { uint8_t value; struct { uint8_t statusReport : 1, rest : 7; } bit; };
ExecState sys_rt_exec_state{};
ExecAlarm sys_rt_exec_alarm = ExecAlarm::None;
struct { struct { bool spindleOvrStop; } bit; } sys_rt_exec_accessory_override{};
int sys_rt_s_override = 100;
bool cycle_stop = false, planned = false, sys_pl_data_inflight = false;
bool plan_get_current_block() { return planned; }
struct { struct { SpindleState spindle; } modal; } gc_state{};
Probe sys_probe_state = Probe::Off;
struct LaserMode { bool value = false; bool get() const { return value; } } mode;
auto* laser_mode = &mode;

using Edge = std::pair<uint32_t, bool>;
std::vector<Edge> edges;
uint32_t wall_us;
namespace Spindles {
struct PWM {
    bool powered = false, wired = true;
    bool entity_coil_ready() const { return wired && !powered; }
    SpindleState get_state() const { return powered ? SpindleState::Cw : SpindleState::Disable; }
    void entity_coil(bool on) {
        if (on != powered) edges.emplace_back(wall_us, on);
        powered = on;
    }
} pwm, other;
}
auto* spindle = &Spindles::pwm;
struct timer_config_t { int divider, counter_dir, counter_en, alarm_en, intr_type; bool auto_reload; };
struct Timer {
    struct { bool enable, alarm_en; } config;
    uint32_t cnt_low, update, alarm_high, alarm_low, load_high, load_low, reload;
};
struct { Timer hw_timer[2]; struct { bool t1; } int_st_timers; struct { unsigned val; } int_clr_timers; } TIMERG0{};
bool fail_timer = false;
void (*alarm_isr)(void*) = nullptr;
int timer_init(int, int, timer_config_t*) { return fail_timer; }
int timer_set_counter_value(int, int, uint64_t) { return 0; }
int timer_isr_register(int, int, void (*cb)(void*), void*, int, void*) { alarm_isr = cb; return 0; }
int timer_enable_intr(int, int) { return 0; }
int64_t esp_timer_get_time() { return wall_us; }
void vTaskDelay(int);
