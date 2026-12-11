/* Exercise the production SPI code against a bit-level W25Q32JV fixture. */
#include "pico/stdlib.h"
#include "board_pins.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
int flash_command(unsigned,const uint8_t *,unsigned,uint8_t *);
bool flash_active(void);
static uint8_t mem[8192],jedec[]={0xef,0x40,0x16};
static unsigned bits,op,index_,addr,rx,tx,erases,pages;
static bool selected,mosi,miso,wel,broken;
static uint32_t now;
uint32_t time_us_32(void) { return now++; }
absolute_time_t make_timeout_time_ms(unsigned t) { return now+t*1000; }
bool time_reached(absolute_time_t end) { return now>=end; }
void busy_wait_at_least_cycles(unsigned cycles) { (void)cycles; }
void busy_wait_us_32(unsigned delay) { now+=delay; }
void gpio_init(unsigned p) { (void)p; }
void gpio_set_dir(unsigned p,int d) { (void)p;(void)d; }
void gpio_pull_down(unsigned p) { (void)p; }
void gpio_disable_pulls(unsigned p) { (void)p; }
bool gpio_get(unsigned p) { assert(p==ICE_DONE); return miso; }
static void next_byte(unsigned v) {
    if(index_==0) { op=v; if(v==6) wel=true; }
    else if((op==2||op==3||op==0x20) && index_<=3) addr=(addr<<8)|v;
    else if(op==2 && index_>=4) {
        assert(wel && addr<sizeof(mem)); if(!broken) mem[addr]&=v; ++addr;
    }
    ++index_; tx=0;
    if(op==0x9f && index_<=3) tx=jedec[index_-1];
    if(op==5) tx=wel?2:0;
    if(op==3 && index_>=4 && addr<sizeof(mem)) tx=mem[addr++];
}
void gpio_put(unsigned p,bool level) {
    if(p==ICE_SI) { mosi=level; return; }
    if(p==ICE_SS) {
        if(level && selected) {
            if(op==0x20) { assert(wel && addr+4096<=sizeof(mem)); memset(mem+addr,255,4096); ++erases; wel=false; }
            if(op==2) { ++pages; wel=false; }
        }
        selected=!level; op=addr=index_=bits=rx=tx=0; return;
    }
    if(p==ICE_CLK && level && selected) {
        miso=(tx&(128u>>bits))!=0;
        rx=(rx<<1)|mosi;
        if(++bits==8) { next_byte(rx); bits=rx=0; }
    }
}
int main(void) {
    uint32_t length=4101;
    uint8_t reply[3], data[4101];
    for(unsigned i=0;i<sizeof(data);++i) data[i]=(uint8_t)(i+7);
    memset(mem,0x44,sizeof(mem));
    assert(flash_command(4,NULL,0,reply)==3 && memcmp(reply,jedec,3)==0);
    jedec[0]=0;
    assert(flash_command(5,(void*)&length,4,reply)==-5 && erases==0 && !flash_active());
    jedec[0]=0xef;
    for(unsigned pass=0;pass<2;++pass) {
        assert(flash_command(5,(void*)&length,4,reply)==0);
        assert(flash_command(6,data,4096,reply)==0);
        assert(flash_command(6,data+4096,5,reply)==0);
        assert(flash_command(7,NULL,0,reply)==0 && !flash_active());
        assert(!memcmp(mem,data,sizeof(data)) && erases==2 && pages==32);
        for(unsigned i=sizeof(data);i<sizeof(mem);++i) assert(mem[i]==0x44);
    }
    broken=true; data[0]^=0xff;
    assert(flash_command(5,(void*)&length,4,reply)==0);
    assert(flash_command(6,data,4096,reply)==-7 && !flash_active());
    puts("PASS JEDEC gate, two sectors, preserved tail, unchanged image, readback mismatch");
    return 0;
}
