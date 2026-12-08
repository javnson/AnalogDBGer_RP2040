    .sect "codestart"
    .retain
    .global fixture_entry
    LB fixture_entry
    .text
fixture_entry:
    SETC INTM
    MOV SP,#0x0420
    EALLOW
    MOVL XAR0,#0x7029
    MOV *XAR0,#0x0068
    EDIS
    MOVL XAR4,#0x0420
    .global fixture_loop
fixture_loop:
    MOV AL,#0x1357
    MOV *XAR4,AL
    NOP
    MOV AL,#0x2468
    MOV *XAR4,AL
    SB fixture_loop,UNC
    .sect ".signature"
    .retain
    .if $isdefed("ERASE_PROOF")
    .word 0xA7BB
    .else
    .word 0x5844
    .endif
    .word 0x5331,0x3130,0x2800,0x39C0,0xA55A
