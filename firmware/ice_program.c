#include "board_pins.h"
#include "modules.h"
#include "ice_spi.pio.h"
#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "pico/stdlib.h"
#include <string.h>

// Stage the complete UP5K image so a slow USB host cannot interrupt its clocks.
void flash_release(void);
void flash_tick(void);
bool flash_active(void);
int flash_command(unsigned,const uint8_t *,unsigned,uint8_t *);
static uint8_t image[128*1024];
static unsigned count;
static bool receiving;
static uint32_t last_data;

static void input_pin(unsigned pin) { gpio_init(pin); gpio_disable_pulls(pin); }
static void drive(unsigned pin,bool level) {
    gpio_init(pin); gpio_put(pin,level); gpio_set_dir(pin,GPIO_OUT);
}
void ice_release(void) {
    flash_release();
    input_pin(ICE_SS); input_pin(ICE_SI); input_pin(ICE_CLK);
    input_pin(ICE_RESET); input_pin(ICE_DONE); receiving=false; count=0;
}
void ice_tick(void) {
    flash_tick();
    if(receiving && time_us_32()-last_data>5000000u) ice_release();
}
static void dummy(unsigned cycles) {
    for(unsigned i=0;i<cycles;++i) {
        gpio_put(ICE_CLK,0); busy_wait_at_least_cycles(32);
        gpio_put(ICE_CLK,1); busy_wait_at_least_cycles(32);
    }
    gpio_put(ICE_CLK,0);
}
static int program(void) {
    PIO pio=pio1;
    int sm=pio_claim_unused_sm(pio,false);
    if(sm<0) return WRONG_STATE;
    int dma=dma_claim_unused_channel(false);
    if(dma<0 || !pio_can_add_program(pio,&ice_spi_program)) {
        if(dma>=0) dma_channel_unclaim(dma);
        pio_sm_unclaim(pio,sm); return WRONG_STATE;
    }
    unsigned offset=pio_add_program(pio,&ice_spi_program);
    int result=NO_CDONE;
    drive(ICE_SS,0); drive(ICE_CLK,0); drive(ICE_SI,0);
    drive(ICE_RESET,0); gpio_init(ICE_DONE); gpio_pull_down(ICE_DONE);
    busy_wait_us_32(5);
    if(!gpio_get(ICE_DONE)) {
        gpio_put(ICE_CLK,1);
        input_pin(ICE_RESET);
        busy_wait_us_32(2000);
        gpio_put(ICE_SS,1); dummy(8); gpio_put(ICE_SS,0);
        pio_sm_config cfg=ice_spi_program_get_default_config(offset);
        sm_config_set_out_pins(&cfg,ICE_SI,1); sm_config_set_sideset_pins(&cfg,ICE_CLK);
        sm_config_set_out_shift(&cfg,false,true,8); sm_config_set_fifo_join(&cfg,PIO_FIFO_JOIN_TX);
        sm_config_set_clkdiv(&cfg,(float)clock_get_hz(clk_sys)/4000000.0f);
        pio_sm_init(pio,sm,offset,&cfg);
        pio_sm_set_pins_with_mask(pio,sm,0,(1u<<ICE_SI)|(1u<<ICE_CLK));
        pio_sm_set_consecutive_pindirs(pio,sm,ICE_SI,1,true);
        pio_sm_set_consecutive_pindirs(pio,sm,ICE_CLK,1,true);
        pio_gpio_init(pio,ICE_CLK); pio_gpio_init(pio,ICE_SI);
        dma_channel_config c=dma_channel_get_default_config(dma);
        channel_config_set_transfer_data_size(&c,DMA_SIZE_8);
        channel_config_set_read_increment(&c,true); channel_config_set_write_increment(&c,false);
        channel_config_set_dreq(&c,pio_get_dreq(pio,sm,true));
        dma_channel_configure(dma,&c,&pio->txf[sm],image,count,true);
        pio_sm_set_enabled(pio,sm,true);
        dma_channel_wait_for_finish_blocking(dma);
        while(!pio_sm_is_tx_fifo_empty(pio,sm)) tight_loop_contents();
        busy_wait_us_32(8);
        pio_sm_set_enabled(pio,sm,false);
        gpio_set_function(ICE_CLK,GPIO_FUNC_SIO); gpio_set_function(ICE_SI,GPIO_FUNC_SIO);
        gpio_put(ICE_SS,1); dummy(100);
        if(gpio_get(ICE_DONE)) { dummy(56); result=0; }
    }
    dma_channel_unclaim(dma); pio_remove_program(pio,&ice_spi_program,offset); pio_sm_unclaim(pio,sm);
    return result;
}
int ice_command(unsigned op,const uint8_t *p,unsigned n,uint8_t *r) {
    if(op>=4) return receiving?WRONG_STATE:flash_command(op,p,n,r);
    if(flash_active()) return WRONG_STATE;
    last_data=time_us_32();
    if(op==1 && !n && !receiving) { count=0; receiving=true; return 0; }
    if(!receiving) return WRONG_STATE;
    if(op==2 && n) {
        if(n>sizeof(image)-count) { ice_release(); return BAD; }
        memcpy(image+count,p,n); count+=n; return 0;
    }
    if(op==3 && !n) {
        int result=count?program():BAD;
        ice_release(); return result;
    }
    return BAD;
}
