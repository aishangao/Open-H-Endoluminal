// ESP-IDF 4.4 low-level MCPWM helpers require C. Caller serializes all access.
#include <hal/mcpwm_ll.h>

void forceLow(void) {
    for (int i = 0; i < 2; ++i)
        mcpwm_ll_gen_set_continue_force_level(&MCPWM0, 0, i, 0);
}

bool configureComparators(void) {
    if (mcpwm_ll_timer_get_peak(&MCPWM0, 0, false) != 20000) return false;
    for (int i = 0; i < 2; ++i) {
        mcpwm_ll_operator_update_compare_at_once(&MCPWM0, 0, i);
        mcpwm_ll_operator_enable_update_compare_on_tez(&MCPWM0, 0, i, true);
    }
    return true;
}

bool stagePair(const uint16_t *values, bool arm) {
    uint32_t tick = mcpwm_ll_timer_get_count_value(&MCPWM0, 0);
    if (tick < 3000 || tick > 17000) return false;
    for (int i = 0; i < 2; ++i)
        mcpwm_ll_operator_set_compare_value(&MCPWM0, 0, i, values[i]);
    if (arm)
        for (int i = 0; i < 2; ++i)
            mcpwm_ll_gen_disable_continue_force_action(&MCPWM0, 0, i);
    return true;
}
