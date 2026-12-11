#include "modules.h"
#include "engine.h"
#include "board_pins.h"
#include "pico/stdlib.h"
#include "hardware/uart.h"
#include <string.h>
#include <stdio.h>

void uart_io_release(void);
int uart_io(unsigned,const uint8_t *,unsigned,uint8_t *);
static const int leds[]={AL_BUSY,DAP_BUSY,XDS_BUSY,UART_TX_LED,UART_RX_LED};
static uint32_t led_until[5];
static unsigned mask, al_delay, half_us=1;
static bool xvc_active;
void ice_release(void);
void ice_tick(void);
int ice_command(unsigned,const uint8_t *,unsigned,uint8_t *);
unsigned dap_execute(const uint8_t *, unsigned, uint8_t *);
void dap_reset(void);

static void activity(unsigned i) {
    if(leds[i]<0) return;
    gpio_put(leds[i],1);
    led_until[i]=time_us_32()+30000;
}
static void input(unsigned p) { gpio_init(p); gpio_disable_pulls(p); }
static void output(unsigned p, bool level) {
    input(p); gpio_put(p,level); gpio_set_dir(p,GPIO_OUT);
}
static void release_xvc(void) {
    input(XL_CLK); input(XL_MS); input(XL_DI); input(XL_DO); xvc_active=false;
}
static void release(unsigned channel) {
    switch(channel) {
    case ICE: ice_release(); break;
    case XVC: release_xvc(); break;
    case XDS: xds_release(); break;
    case DAP: dap_reset(); break;
    case AL: input(AL_TMS); input(AL_TCK); input(AL_TDI); input(AL_TDO); al_delay=0; break;
    case UART: uart_io_release(); break;
    }
}
void set_mask(unsigned bits) {
    for(unsigned i=1;i<=XVC;++i) if((mask & ~bits) & (1u<<(i-1))) release(i);
    mask=bits;
}
void modules_init(void) {
    xds_init(); xds_release(); dap_reset();
    input(DAP_SWCLK); input(DAP_SWDIO); input(CDC_TX); input(CDC_RX);
    release(AL); release_xvc(); ice_release();
    for(unsigned i=0;i<5;++i) if(leds[i]>=0) output(leds[i],false);
}
void modules_tick(void) {
    uint32_t now=time_us_32();
    for(unsigned i=0;i<5;++i) if(leds[i]>=0 && gpio_get_out_level(leds[i]) && (int32_t)(now-led_until[i])>=0)
        gpio_put(leds[i],0);
    ice_tick();
}
static uint8_t al_frame(unsigned v) {
    gpio_put(AL_TMS,v&1); gpio_put(AL_TDI,(v>>1)&1); gpio_put(AL_TCK,(v>>2)&1);
    busy_wait_us_32(al_delay); return gpio_get(AL_TDO);
}
static int xilinx(unsigned op,const uint8_t *p,unsigned n,uint8_t *r) {
    uint32_t v;
    if(n<4) return BAD;
    memcpy(&v,p,4);
    if(op==1 && n==4) {
        half_us = v>100000 ? 50 : (v+1999)/2000;
        if(!half_us) half_us=1;
        v=2000*half_us; memcpy(r,&v,4); return 4;
    }
    if(op!=2 || v==0 || v>2048) return BAD;
    unsigned bytes=(v+7)/8;
    if(n!=4+2*bytes) return BAD;
    if(!xvc_active) {
        output(XL_CLK,0); output(XL_MS,1); output(XL_DI,0); input(XL_DO); xvc_active=true;
    }
    memset(r,0,bytes);
    for(unsigned i=0;i<v;++i) {
        unsigned idx=i/8, bit=i%8;
        gpio_put(XL_MS,(p[4+idx]>>bit)&1); gpio_put(XL_DI,(p[4+bytes+idx]>>bit)&1);
        busy_wait_us_32(half_us); r[idx]|=(uint8_t)gpio_get(XL_DO)<<bit;
        gpio_put(XL_CLK,1); busy_wait_us_32(half_us); gpio_put(XL_CLK,0);
    }
    return bytes;
}
int execute(unsigned c,unsigned op,const uint8_t *p,unsigned n,uint8_t *r) {
    if(c==CONTROL) {
        if(op==1 && !n) {
            const char *info="ADB2 2.0 63"; memcpy(r,info,strlen(info)); return strlen(info);
        }
        if(op==4 && !n) {
            static const int8_t pins[]={AL_TDI,AL_TDO,AL_TCK,AL_TMS,DAP_SWCLK,DAP_SWDIO,
                XDS_TCK,XDS_TMS,XDS_TDI,XDS_TDO,CDC_TX,CDC_RX,ICE_CLK,ICE_SI,ICE_SS,ICE_RESET,ICE_DONE,
                XL_CLK,XL_MS,XL_DI,XL_DO,AL_BUSY,DAP_BUSY,XDS_BUSY,UART_TX_LED,UART_RX_LED};
            memcpy(r,pins,sizeof(pins)); return sizeof(pins);
        }
        if(op==2 && n==1 && p[0]<64) { set_mask(p[0]); return 0; }
        return BAD;
    }
    if(c>XVC || !(mask & (1u<<(c-1)))) return DISABLED;
    if(op==0 && !n) { release(c); return 0; }
    if(c==ICE) return ice_command(op,p,n,r);
    if(c==XVC) return xilinx(op,p,n,r);
    if(c==DAP && op==1 && n && n<=64) { activity(1); return dap_execute(p,n,r); }
    if(c==XDS && op==1 && n && n<=XDS_MAX) { activity(2); return xds_execute(p,n,r); }
    if(c==AL) {
        if(op==1) {
            release(AL);
            if(n==2 && p[0]==1) {
                output(AL_TCK,0); output(AL_TMS,1); output(AL_TDI,0); al_delay=1+p[1]/96;
            }
            return 0;
        }
        if(op==2) {
            activity(0);
            for(unsigned i=0;i<n;++i) {
                unsigned lo=al_delay?al_frame(p[i]):0;
                unsigned hi=al_delay?al_frame(p[i]>>4):0;
                r[i]=lo|(hi<<4);
            }
            return n;
        }
    }
    if(c==UART) {
        int count=uart_io(op,p,n,r);
        if(op==2 && count>0 && r[0]) activity(3);
        if(op==3 && count>0) activity(4);
        return count;
    }
    return BAD;
}
