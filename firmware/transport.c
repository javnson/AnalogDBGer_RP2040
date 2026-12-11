#include "modules.h"
#include "engine.h"
#include "pico/stdlib.h"
#include "pico/unique_id.h"
#include "pico/bootrom.h"
#include "tusb.h"
#include <string.h>

static const tusb_desc_device_t device={.bLength=18,.bDescriptorType=1,.bcdUSB=0x0200,
 .bDeviceClass=2,.bMaxPacketSize0=64,.idVendor=PROBE_VID,.idProduct=PROBE_PID,.bcdDevice=0x0200,
 .iManufacturer=1,.iProduct=2,.iSerialNumber=3,.bNumConfigurations=1};
static const uint8_t config[]={
 TUD_CONFIG_DESCRIPTOR(1,2,0,TUD_CONFIG_DESC_LEN+TUD_CDC_DESC_LEN,0,100),
 TUD_CDC_DESCRIPTOR(0,0,0x81,8,0x02,0x82,64)};
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&device; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t n) { return n?NULL:config; }
const uint16_t *tud_descriptor_string_cb(uint8_t n,uint16_t lang) {
    (void)lang; static uint16_t b[40]; static char serial[17];
    pico_get_unique_board_id_string(serial,sizeof(serial));
    const char *s[]={"","AnalogDBGer","Pico Probe Transport",serial};
    if(n>=4) return NULL;
    unsigned len=n?strlen(s[n]):1; b[0]=0x300+2+2*len;
    if(n) for(unsigned i=0;i<len;++i) b[i+1]=s[n][i]; else b[1]=0x409;
    return b;
}
// Header: "PB", channel, operation (response: signed status), uint16 LE payload size.
static uint8_t req[XDS_MAX+6],res[XDS_MAX+6];
static unsigned used,tx_size,tx_pos;
static bool boot;
static void clear(void) { used=tx_size=tx_pos=0; boot=false; set_mask(0); }
void tud_umount_cb(void) { clear(); }
void tud_cdc_line_state_cb(uint8_t itf,bool dtr,bool rts) {
    (void)itf;(void)rts;
    if(!dtr) { clear(); tud_cdc_read_flush(); tud_cdc_write_clear(); }
}
int main(void) {
    modules_init(); tusb_init();
    for(;;) {
        tud_task(); modules_tick();
        if(!tud_cdc_connected()) continue;
        if(tx_pos<tx_size) {
            tx_pos+=tud_cdc_write(res+tx_pos,tx_size-tx_pos);
            tud_cdc_write_flush(); continue;
        }
        if(boot) { tud_disconnect(); sleep_ms(220); reset_usb_boot(0,0); }
        unsigned want=used<6?6:6+req[4]+256u*req[5];
        if(used<want) used+=tud_cdc_read(req+used,want-used);
        if(used<6) continue;
        if(req[0]!='P'||req[1]!='B'||(unsigned)(req[4]+256u*req[5])>XDS_MAX) {
            memmove(req,req+1,--used); continue;
        }
        unsigned n=req[4]+256u*req[5];
        if(used<6+n) continue;
        boot=req[2]==0 && req[3]==3 && !n;
        int ret=boot?0:execute(req[2],req[3],req+6,n,res+6);
        res[0]='P'; res[1]='B'; res[2]=req[2]; res[3]=ret<0?(uint8_t)ret:0;
        unsigned size=ret<0?0:ret; res[4]=size; res[5]=size>>8;
        tx_size=6+size; tx_pos=0; used=0;
    }
}
