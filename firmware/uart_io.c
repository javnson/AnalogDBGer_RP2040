#include "board_pins.h"
#include "hardware/irq.h"
#include "hardware/uart.h"
#include "pico/stdlib.h"
#include "tusb.h"
#include <string.h>
enum {TX_PIN=CDC_TX, RX_PIN=CDC_RX, RING_SIZE=16384};
static uint8_t ring[RING_SIZE];
static volatile uint32_t head,tail;
static bool active;
static void buffer_rx(uint8_t data) {
    if(head-tail<RING_SIZE) { ring[head%RING_SIZE]=data; __compiler_memory_barrier(); ++head; }
}
#if CDC_UART_INDEX < 0
#include "pio_uart.h"
#else
#define port uart_get_instance(CDC_UART_INDEX)
static void on_rx(void) { while(uart_is_readable(port)) buffer_rx(uart_get_hw(port)->dr); }
static bool tx_ready(void) { return uart_is_writable(port); }
static void tx_byte(uint8_t b) { uart_get_hw(port)->dr=b; }
#endif
void uart_io_release(void) {
    if(!active) return;
#if CDC_UART_INDEX < 0
    irq_set_enabled(PIO1_IRQ_0,false);
    pio_set_irq0_source_enabled(pio1,pis_sm0_rx_fifo_not_empty+rx_sm,false);
    pio_set_sm_mask_enabled(pio1,(1u<<tx_sm)|(1u<<rx_sm),false);
    pio_remove_program(pio1,&factory_rx_program,rx_offset);
    pio_remove_program(pio1,&factory_tx_program,tx_offset);
    pio_sm_unclaim(pio1,tx_sm); pio_sm_unclaim(pio1,rx_sm);
    irq_remove_handler(PIO1_IRQ_0,pio_rx_irq);
#else
    uart_set_irqs_enabled(port,false,false); irq_set_enabled(UART_IRQ_NUM(port),false);
    irq_remove_handler(UART_IRQ_NUM(port),on_rx); uart_deinit(port);
#endif
    gpio_init(TX_PIN); gpio_init(RX_PIN); gpio_disable_pulls(RX_PIN);
    active=false; head=tail=0;
}
int uart_io(unsigned op,const uint8_t *p,unsigned n,uint8_t *r) {
    if(op==1 && n==7) {
        cdc_line_coding_t c; memcpy(&c,p,7);
        if(c.bit_rate<250 || c.bit_rate>3000000 || (c.stop_bits!=0 && c.stop_bits!=2) ||
           c.parity>2 || c.data_bits<5 || c.data_bits>8) return -1;
#if CDC_UART_INDEX < 0
        if(!active) pio_uart_init();
        pio_uart_format(&c);
#else
        if(!active) {
            uart_init(port,c.bit_rate); gpio_set_function(TX_PIN,GPIO_FUNC_UART);
            gpio_set_function(RX_PIN,GPIO_FUNC_UART); gpio_pull_up(RX_PIN);
            irq_set_exclusive_handler(UART_IRQ_NUM(port),on_rx);
            irq_set_enabled(UART_IRQ_NUM(port),true); uart_set_irqs_enabled(port,true,false);
        }
        uart_set_baudrate(port,c.bit_rate);
        uart_set_format(port,c.data_bits,c.stop_bits==2?2:1,c.parity==1?UART_PARITY_ODD:c.parity==2?UART_PARITY_EVEN:UART_PARITY_NONE);
#endif
        active=true; return 0;
    }
    if(!active) return -3;
    if(op==2 && n && n<=255) {
        unsigned sent=0; while(sent<n && tx_ready()) tx_byte(p[sent++]);
        r[0]=sent; return 1;
    }
    if(op==3 && n==0) {
        unsigned count=0; while(tail!=head && count<1024) { r[count++]=ring[tail%RING_SIZE]; ++tail; }
        return count;
    }
    return -1;
}
