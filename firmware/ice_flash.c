// Direct programming fixture for the 3.3 V W25Q32JV (JEDEC EF 40 16).
// HOLD the FPGA in reset and wire ICE_DONE to flash DO instead of FPGA CDONE.
#include "board_pins.h"
#include "modules.h"
#include "pico/stdlib.h"
#include <string.h>

static uint8_t sector[4096];
static unsigned address,total;
static bool active;
static uint32_t touched;

static void drive(unsigned p,bool v) { gpio_init(p); gpio_put(p,v); gpio_set_dir(p,GPIO_OUT); }
static void select_flash(bool active_cs) { gpio_put(ICE_SS,!active_cs); busy_wait_at_least_cycles(32); }
static uint8_t byte(uint8_t v) {
    uint8_t data=0;
    for(unsigned i=0;i<8;++i,v<<=1) {
        gpio_put(ICE_SI,v>>7); busy_wait_at_least_cycles(32);
        gpio_put(ICE_CLK,1); busy_wait_at_least_cycles(32);
        data=(data<<1)|gpio_get(ICE_DONE); gpio_put(ICE_CLK,0);
    }
    return data;
}
static void start(void) {
    drive(ICE_RESET,0); busy_wait_us_32(5); drive(ICE_SS,1); drive(ICE_CLK,0); drive(ICE_SI,0);
    gpio_init(ICE_DONE); gpio_pull_down(ICE_DONE);
}
void flash_release(void) {
    if(active) {
        select_flash(false);
        gpio_init(ICE_CLK); gpio_init(ICE_SI); gpio_init(ICE_SS);
        gpio_init(ICE_DONE); gpio_disable_pulls(ICE_DONE); gpio_init(ICE_RESET);
    }
    active=false; address=total=0;
}
void flash_tick(void) { if(active && time_us_32()-touched>5000000u) flash_release(); }
bool flash_active(void) { return active; }
static uint8_t status(void) {
    select_flash(true); byte(5); uint8_t value=byte(0); select_flash(false); return value;
}
static bool ready(unsigned timeout_ms) {
    absolute_time_t end=make_timeout_time_ms(timeout_ms);
    do { if(!(status()&1)) return true; busy_wait_us_32(50); } while(!time_reached(end));
    return false;
}
static bool write_enable(void) {
    select_flash(true); byte(6); select_flash(false); return (status()&2)!=0;
}
static void command_at(unsigned op,unsigned addr) {
    select_flash(true); byte(op); byte(addr>>16); byte(addr>>8); byte(addr);
}
static int program_sector(const uint8_t *p,unsigned n) {
    if(!n || n>sizeof(sector) || n!=MIN(sizeof(sector),total-address)) return BAD;
    command_at(3,address);
    bool same=true;
    for(unsigned i=0;i<sizeof(sector);++i) {
        uint8_t existing=byte(0);
        sector[i]=i<n?p[i]:existing;
        if(sector[i]!=existing) same=false;
    }
    select_flash(false);
    if(!same) {
        if(!write_enable()) return -6;
        command_at(0x20,address); select_flash(false);
        if(!ready(800)) return -6;
        for(unsigned offset=0;offset<sizeof(sector);offset+=256) {
            if(!write_enable()) return -6;
            command_at(2,address+offset);
            for(unsigned i=0;i<256;++i) byte(sector[offset+i]);
            select_flash(false);
            if(!ready(12)) return -6;
        }
        command_at(3,address); bool equal=true;
        for(unsigned i=0;i<sizeof(sector);++i) if(byte(0)!=sector[i]) equal=false;
        select_flash(false); if(!equal) return -7;
    }
    address+=n; return 0;
}
int flash_command(unsigned op,const uint8_t *p,unsigned n,uint8_t *r) {
    touched=time_us_32();
    if((op==4 || op==5) && !active) {
        if((op==4 && n) || (op==5 && n!=4)) return BAD;
        if(op==5) { memcpy(&total,p,4); if(!total || total>128*1024u) return BAD; }
        active=true; address=0; start();
        select_flash(true); byte(0x9f);
        for(unsigned i=0;i<3;++i) r[i]=byte(0);
        select_flash(false);
        if(op==4) { flash_release(); return 3; }
        if(memcmp(r,"\xef\x40\x16",3)!=0) { flash_release(); return -5; }
        if(!ready(800)) { flash_release(); return -6; }
        return 0;
    }
    if(!active) return WRONG_STATE;
    if(op==6) {
        int result=program_sector(p,n);
        if(result<0) flash_release();
        return result;
    }
    if(op==7 && !n && address==total) { flash_release(); return 0; }
    return BAD;
}
