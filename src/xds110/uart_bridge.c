#include "uart_bridge.h"
#include "board_pins.h"
#include "activity.h"
#include "hardware/irq.h"
#include "hardware/uart.h"
#include "pico/stdlib.h"

enum { TX_PIN = CDC_TX, RX_PIN = CDC_RX, USB_CHUNK = 64, RX_SIZE = 16384 };
static uint8_t rx_data[RX_SIZE], tx_data[USB_CHUNK];
static volatile uint32_t rx_head, rx_tail;
static unsigned tx_pos, tx_len;
static absolute_time_t break_end;
static bool timed_break;

// Single producer in the UART interrupt, single consumer on the same core.
// Keep draining the hardware FIFO while a JTAG transaction occupies the main loop.
static void buffer_rx(uint8_t value) {
    uint32_t head = rx_head;
    if (head - rx_tail < RX_SIZE) {
        rx_data[head % RX_SIZE] = value;
        __compiler_memory_barrier();
        rx_head = head + 1;
    }
}

#if CDC_UART_INDEX < 0
#include "pio_uart.h"
#else
#define bridge_uart uart_get_instance(CDC_UART_INDEX)
static void on_rx(void) {
    while (uart_is_readable(bridge_uart)) buffer_rx(uart_get_hw(bridge_uart)->dr);
}
static bool tx_ready(void) { return uart_is_writable(bridge_uart); }
static void tx_byte(uint8_t value) { uart_get_hw(bridge_uart)->dr = value; }
static void serial_break(bool active) { uart_set_break(bridge_uart, active); }
#endif

void uart_bridge_init(void) {
#if CDC_UART_INDEX < 0
    pio_uart_init();
#else
    uart_init(bridge_uart, 115200);
    gpio_pull_up(RX_PIN);
    gpio_set_function(TX_PIN, GPIO_FUNC_UART);
    gpio_set_function(RX_PIN, GPIO_FUNC_UART);
    uint irq = UART_IRQ_NUM(bridge_uart);
    irq_set_exclusive_handler(irq, on_rx);
    irq_set_enabled(irq, true);
    uart_set_irqs_enabled(bridge_uart, true, false);
#endif
}

void uart_bridge_configure(const cdc_line_coding_t *coding) {
    if (!coding->bit_rate || coding->data_bits < 5 || coding->data_bits > 8 ||
        coding->parity > CDC_LINE_CODING_PARITY_EVEN ||
        (coding->stop_bits != CDC_LINE_CODING_STOP_BITS_1 &&
         coding->stop_bits != CDC_LINE_CODING_STOP_BITS_2))
        return;
#if CDC_UART_INDEX < 0
    pio_uart_format(coding);
#else
    uart_parity_t parity = UART_PARITY_NONE;
    if (coding->parity == CDC_LINE_CODING_PARITY_ODD) parity = UART_PARITY_ODD;
    if (coding->parity == CDC_LINE_CODING_PARITY_EVEN) parity = UART_PARITY_EVEN;
    uart_set_baudrate(bridge_uart, coding->bit_rate);
    uart_set_format(bridge_uart, coding->data_bits, coding->stop_bits == CDC_LINE_CODING_STOP_BITS_2 ? 2 : 1, parity);
#endif
}

void tud_cdc_send_break_cb(uint8_t itf, uint16_t duration_ms) {
    if (itf != UART_BRIDGE_CDC) return;
    timed_break = duration_ms != 0 && duration_ms != UINT16_MAX;
    if (timed_break) break_end = make_timeout_time_ms(duration_ms);
    serial_break(duration_ms != 0);
}

void uart_bridge_reset(void) {
    rx_tail = rx_head;
    tx_pos = tx_len = 0;
    timed_break = false;
    serial_break(false);
}

void uart_bridge_task(void) {
    if (timed_break && time_reached(break_end)) {
        serial_break(false);
        timed_break = false;
    }
#ifdef FACTORY_BUILD
    static uint32_t last_head;
    uint32_t head = rx_head;
    if (last_head != head) {
        ACTIVITY(UART_RX);
        last_head = head;
    }
#endif
    if (!tud_cdc_n_ready(UART_BRIDGE_CDC)) {
        rx_tail = rx_head;
        return;
    }
    if (tx_pos == tx_len) {
        tx_len = tud_cdc_n_read(UART_BRIDGE_CDC, tx_data, sizeof(tx_data));
        tx_pos = 0;
    }
    if (tx_pos < tx_len && tx_ready()) {
        ACTIVITY(UART_TX);
        do {
            tx_byte(tx_data[tx_pos++]);
        } while (tx_pos < tx_len && tx_ready());
    }

    uint32_t tail = rx_tail;
    uint32_t count = rx_head - tail;
    if (count) {
        __compiler_memory_barrier();
        uint32_t index = tail % RX_SIZE;
        count = MIN(count, RX_SIZE - index);
        count = MIN(count, tud_cdc_n_write_available(UART_BRIDGE_CDC));
        if (count) {
            uint32_t written = tud_cdc_n_write(UART_BRIDGE_CDC, rx_data + index, count);
            __compiler_memory_barrier();
            rx_tail = tail + written;
            tud_cdc_n_write_flush(UART_BRIDGE_CDC);
        }
    }
}
