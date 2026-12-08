-e fixture_entry
MEMORY {
    ENTRY : origin = 0x080000, length = 2
    CODE  : origin = 0x080008, length = 0x100
    SIGN  : origin = 0x080110, length = 8
}
SECTIONS {
    codestart  : > ENTRY
    .text      : > CODE
    .signature : > SIGN
}
