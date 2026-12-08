// Private implementation included only for GPIO pairs without a common UART mux.
#include "factory_uart.pio.h"
#include "hardware/clocks.h"

static uint tx_sm, rx_sm, tx_offset, rx_offset, rx_width;
static uint data_mask, stop_field, parity_shift;
static uint8_t parity_mode;

static void pio_rx_irq(void) {
    while (!pio_sm_is_rx_fifo_empty(pio1, rx_sm)) {
        uint32_t frame = pio_sm_get(pio1, rx_sm) >> (32 - rx_width);
        buffer_rx(frame & data_mask);
    }
}
static bool tx_ready(void) { return !pio_sm_is_tx_fifo_full(pio1, tx_sm); }
static void tx_byte(uint8_t value) {
    uint frame = (value & data_mask) | stop_field;
    if (parity_mode) {
        uint parity = __builtin_parity(value & data_mask) ^ (parity_mode == CDC_LINE_CODING_PARITY_ODD);
        frame |= parity << parity_shift;
    }
    uint bits = 32 - __builtin_clz(stop_field);
    pio_sm_put(pio1, tx_sm, (frame << 4) | (bits - 1));
}
static void serial_break(bool active) {
    gpio_set_outover(TX_PIN, active ? GPIO_OVERRIDE_LOW : GPIO_OVERRIDE_NORMAL);
}
static void pio_uart_format(const cdc_line_coding_t *coding) {
    float divider = (float)clock_get_hz(clk_sys) / (8.0f * coding->bit_rate);
    if (divider < 1 || divider > 65535) return;
    irq_set_enabled(PIO1_IRQ_0, false);
    pio_set_sm_mask_enabled(pio1, (1u << rx_sm) | (1u << tx_sm), false);
    parity_shift = coding->data_bits;
    parity_mode = coding->parity;
    data_mask = (1u << parity_shift) - 1;
    uint payload_bits = parity_shift + (parity_mode != 0);
    stop_field = (coding->stop_bits == CDC_LINE_CODING_STOP_BITS_2 ? 3u : 1u) << payload_bits;
    rx_width = payload_bits;  // wait for idle at the centre of the first stop bit
    pio_sm_config tx = factory_tx_program_get_default_config(tx_offset);
    sm_config_set_set_pins(&tx, TX_PIN, 1);
    sm_config_set_out_pins(&tx, TX_PIN, 1);
    sm_config_set_out_shift(&tx, true, false, 32);
    sm_config_set_fifo_join(&tx, PIO_FIFO_JOIN_TX);
    sm_config_set_clkdiv(&tx, divider);
    pio_sm_init(pio1, tx_sm, tx_offset, &tx);
    pio_sm_set_pins_with_mask(pio1, tx_sm, 1u << TX_PIN, 1u << TX_PIN);
    pio_sm_set_consecutive_pindirs(pio1, tx_sm, TX_PIN, 1, true);
    pio_sm_config rx = factory_rx_program_get_default_config(rx_offset);
    sm_config_set_in_pins(&rx, RX_PIN);
    sm_config_set_in_shift(&rx, true, false, 32);
    sm_config_set_fifo_join(&rx, PIO_FIFO_JOIN_RX);
    sm_config_set_clkdiv(&rx, divider);
    pio_sm_init(pio1, rx_sm, rx_offset, &rx);
    pio_sm_exec(pio1, rx_sm, pio_encode_set(pio_y, rx_width - 1));
    pio_set_sm_mask_enabled(pio1, (1u << rx_sm) | (1u << tx_sm), true);
    irq_set_enabled(PIO1_IRQ_0, true);
}
static void pio_uart_init(void) {
    tx_sm = pio_claim_unused_sm(pio1, true);
    rx_sm = pio_claim_unused_sm(pio1, true);
    tx_offset = pio_add_program(pio1, &factory_tx_program);
    rx_offset = pio_add_program(pio1, &factory_rx_program);
    gpio_pull_up(RX_PIN);
    pio_gpio_init(pio1, RX_PIN);
    irq_set_exclusive_handler(PIO1_IRQ_0, pio_rx_irq);
    pio_set_irq0_source_enabled(pio1, pis_sm0_rx_fifo_not_empty + rx_sm, true);
    cdc_line_coding_t initial = {.bit_rate = 115200, .data_bits = 8};
    pio_uart_format(&initial);
    pio_gpio_init(pio1, TX_PIN);
}
